"""
Layanan perbandingan model ekstraksi (Gemini vs LLM kampus) tanpa menulis ke basis data.

Dipisahkan dari view agar logika bisnis (sampling, deduplikasi model, rate-limit, sanitasi galat,
agregasi hasil) dapat diuji langsung di service layer.
"""
import logging
import random
import re
import time

from django.core.cache import cache

from extraction.services import registry
from extraction.services.gemini import VerifikasiGagal
from extraction.services.llm import (
    LLMConfigError,
    LLMError,
    LLMRateLimitError,
    LLMResponseError,
    LLMTimeoutError,
)

logger = logging.getLogger('extraction.pipeline')

MODEL_BANDING = ('gemini', 'kampus')
BATAS_SAMPEL_BANDING = 8  # jaga total waktu di bawah batas proxy (Cloudflare ~100 dtk) dan gunicorn (120 dtk)
BATAS_PER_MENIT_BANDING = 10
_RE_HOST_URL = re.compile(r'https?://\S+|\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b')


def parse_parameter_banding(post_data, *, maks_sampel=BATAS_SAMPEL_BANDING, model_tersedia=MODEL_BANDING):
    """Parse parameter form secara terpisah agar satu field rusak tidak mereset field lain; deduplikasi model."""
    try:
        jumlah = max(1, min(int(post_data.get('jumlah', 5)), maks_sampel))
    except (TypeError, ValueError):
        jumlah = 5

    raw_seed = post_data.get('seed')
    try:
        seed = 42 if raw_seed in (None, '') else int(raw_seed)
    except (TypeError, ValueError):
        seed = 42

    # Deduplikasi mempertahankan urutan: cegah amplifikasi DoS lewat parameter model berulang.
    if hasattr(post_data, 'getlist'):
        raw_model = post_data.getlist('model')
    else:
        val_model = post_data.get('model')
        raw_model = [val_model] if isinstance(val_model, str) else list(val_model or [])
    pilihan = list(dict.fromkeys(m for m in raw_model if m in model_tersedia)) or list(model_tersedia)
    aplikasi = (post_data.get('aplikasi') or '').strip()
    return jumlah, seed, pilihan, aplikasi


def cek_batas_laju_banding(user_id, *, batas_per_menit=BATAS_PER_MENIT_BANDING, jendela_detik=60):
    """Kembalikan True bila pengguna masih dalam kuota permintaan perbandingan per menit."""
    if not user_id or batas_per_menit <= 0:
        return True
    kunci = f'extraction:bandingkan_rl:{user_id}:{int(time.time() // jendela_detik)}'
    if cache.add(kunci, 1, timeout=jendela_detik + 5):
        return True
    try:
        hitungan = cache.incr(kunci)
    except ValueError:
        cache.set(kunci, 1, timeout=jendela_detik + 5)
        return True
    return hitungan <= batas_per_menit


def pesan_galat_aman(exc):
    """
    Terjemahkan exception ke pesan aman untuk UI tanpa membocorkan nama kelas Python,
    body mentah HTTP upstream, atau IP/URL internal server.
    """
    if isinstance(exc, LLMConfigError):
        teks = str(exc)
        if 'HTTP ' in teks or '(404)' in teks or _RE_HOST_URL.search(teks):
            return 'Konfigurasi atau endpoint penyedia LLM belum tepat. Periksa pengaturan model/kunci.'
        return teks[:200]
    if isinstance(exc, LLMRateLimitError):
        return 'Kuota atau batas laju penyedia LLM sedang penuh. Coba lagi beberapa saat.'
    if isinstance(exc, LLMTimeoutError):
        return 'Permintaan ke penyedia LLM melewati batas waktu.'
    if isinstance(exc, LLMResponseError):
        return 'Respons dari penyedia LLM kosong atau tidak valid.'
    if isinstance(exc, VerifikasiGagal):
        return 'Hasil ekstraksi model tidak lolos verifikasi kualitas.'
    if isinstance(exc, LLMError):
        return 'Penyedia LLM mengalami gangguan saat memproses permintaan.'
    if isinstance(exc, ValueError):
        return 'Konfigurasi ekstraktor tidak valid.'
    return 'Terjadi galat internal saat menjalankan model.'


def _hasil_galat(nama, exc, *, detik=0, model=''):
    return {
        'nama': nama,
        'galat': pesan_galat_aman(exc),
        'baris': None,
        'detik': detik,
        'model': model,
        'jumlah': None,
        'why': None,
    }


def jalankan_model(nama, teks_list, *, get_ekstraktor_fn=None):
    """Jalankan satu ekstraktor atas daftar teks. Mengembalikan dict hasil/galat konsisten; tidak menulis ke DB."""
    ambil = get_ekstraktor_fn or registry.get_ekstraktor
    try:
        ekstraktor = ambil(nama)
    except (LLMError, ValueError) as exc:
        logger.warning('bandingkan_model gagal inisialisasi (%s): %s: %s', nama, type(exc).__name__, exc)
        return _hasil_galat(nama, exc)
    t0 = time.monotonic()
    try:
        hasil = ekstraktor.ekstrak_batch(teks_list)
    except Exception as exc:  # noqa: BLE001
        logger.exception('bandingkan_model gagal eksekusi (%s)', nama)
        return _hasil_galat(nama, exc, detik=round(time.monotonic() - t0, 1), model=getattr(ekstraktor, 'model', ''))

    baris = []
    for h in hasil:
        if isinstance(h, Exception):
            logger.warning('bandingkan_model galat item (%s): %s: %s', nama, type(h).__name__, h)
            baris.append({'galat': pesan_galat_aman(h)})
        else:
            baris.append({'objek': list(h)})
    return {
        'nama': nama,
        'galat': '',
        'baris': baris,
        'detik': round(time.monotonic() - t0, 1),
        'model': getattr(ekstraktor, 'model', ''),
        'jumlah': sum(len(b.get('objek', [])) for b in baris),
        'why': sum(1 for b in baris for o in b.get('objek', []) if o.why),
    }


def bandingkan_model_ulasan(qs_ulasan, *, jumlah, seed, pilihan, get_ekstraktor_fn=None):
    """Ambil sampel deterministik dari `qs_ulasan`, jalankan model terpilih, dan kembalikan ringkasan tampilan."""
    ids = sorted(qs_ulasan.values_list('id', flat=True))
    if not ids:
        return None
    terpilih = random.Random(seed).sample(ids, min(jumlah, len(ids)))
    ulasan = list(qs_ulasan.filter(id__in=terpilih).order_by('id'))
    if not ulasan:
        return None
    teks = [u.isi_ulasan for u in ulasan]
    per_model = [jalankan_model(m, teks, get_ekstraktor_fn=get_ekstraktor_fn) for m in pilihan]
    baris = []
    for i, u in enumerate(ulasan):
        baris.append({
            'ulasan': u,
            'per_model': [
                {
                    'nama': r['nama'],
                    'galat': r['galat'],
                    'item': (r['baris'][i] if r['baris'] and i < len(r['baris']) else None),
                }
                for r in per_model
            ],
        })
    return {'ringkas': per_model, 'baris': baris, 'seed': seed, 'n': len(ulasan)}
