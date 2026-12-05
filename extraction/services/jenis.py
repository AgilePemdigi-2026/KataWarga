"""
Klasifikasi jenis kebutuhan (Sprint 3): tiap hasil ekstraksi diberi label BUG (pelaporan bug), FITUR
(request fitur), atau LAINNYA (pujian / permintaan terlalu umum) oleh LLM. Langkah terpisah dari ekstraksi, sehingga prompt ekstraksi (v5) tidak berubah.

Idempoten: hanya baris dengan jenis kosong yang diproses (kecuali ulang=True). Gagal pada satu kelompok
tidak menghentikan kelompok lain; barisnya tetap kosong dan dicoba lagi pada pemanggilan berikutnya.
"""
import logging
from dataclasses import dataclass

from extraction.models import HasilEkstraksi
from extraction.services.llm import LLMRateLimitError, get_llm_client
from extraction.services.llm.pii import samarkan_pii

logger = logging.getLogger('extraction.pipeline')

VERSI_PROMPT_JENIS = 'j2'

SYSTEM_INSTRUCTION = """\
Kamu adalah analis kebutuhan perangkat lunak. Untuk tiap kebutuhan pengguna (hasil ekstraksi dari ulasan \
aplikasi layanan publik), tentukan JENIS-nya, tepat satu dari:

- "bug": pelaporan bug atau gangguan. Sesuatu yang SEHARUSNYA sudah ada dan bekerja, tetapi gagal, error, \
macet, lambat, keluar sendiri, atau memberi hasil salah. Contoh: login error, OTP tidak terkirim, aplikasi \
tidak bisa dibuka, verifikasi gagal padahal data benar, data langkah hilang, kamera tidak bisa dibuka, \
logout sendiri.
- "fitur": request fitur atau perubahan. Sesuatu yang BELUM ADA, atau perubahan alur, aturan, atau desain yang \
diminta. Contoh: tombol lupa PIN tidak ada, login tanpa dialihkan ke browser, pendaftaran tanpa harus datang \
ke kantor, tambah dokumen buku nikah, bisa menyimpan KTP ke galeri, dukungan HP lama, penjelasan fitur.
- "lainnya": BUKAN kebutuhan yang spesifik. Pujian, ucapan terima kasih, harapan umum, atau permintaan yang \
terlalu umum sehingga tidak menyebut masalah atau kemampuan tertentu. Contoh: "bagus semoga bermanfaat", \
"bisa membantu, terima kasih", "tolong diperbaiki secepatnya", "diperbaiki lagi aplikasinya", \
"mempermudah mengetahui identitas".

Pedoman: tentukan dari kebutuhan (what) dan kutipan ulasan, bukan dari nada ulasan. Ada gejala kegagalan \
teknis -> "bug". Meminta kemampuan atau proses baru, atau menyebut sesuatu tidak tersedia -> "fitur". \
Keluhan "susah" atau "ribet" tanpa kegagalan teknis yang disebut -> "fitur" (perubahan alur). \
Bila kebutuhan hanya berisi pujian atau permintaan perbaikan tanpa menyebut apa yang bermasalah atau \
diinginkan -> "lainnya". Jangan memakai "lainnya" bila ada gejala atau permintaan yang jelas, walau singkat \
(mis. "error terus saat login" tetap "bug"). Selalu pilih salah satu; jangan menebak lebih jauh dari isi.
Kembalikan satu objek per id yang diberikan, dengan id persis seperti input."""

SKEMA_JSON = {
    'type': 'object',
    'properties': {
        'hasil': {
            'type': 'array',
            'items': {
                'type': 'object',
                'properties': {'id': {'type': 'string'}, 'jenis': {'type': 'string', 'enum': ['bug', 'fitur', 'lainnya']}},
                'required': ['id', 'jenis'],
            },
        },
    },
    'required': ['hasil'],
}


@dataclass
class RingkasanJenis:
    diproses: int = 0
    bug: int = 0
    fitur: int = 0
    lainnya: int = 0
    gagal: int = 0      # baris yang tetap kosong (kelompok gagal, atau LLM tidak menjawab id itu)
    berhenti_kuota: bool = False


def susun_prompt(item):
    """item: list[(id, what, evidence, teks_ulasan)]."""
    bagian = []
    for i, what, evidence, teks in item:
        bagian.append(f'id: {i}\nkebutuhan (what): {what}\nkutipan: {evidence or "-"}\nulasan: {samarkan_pii(teks)[:600]}')
    return 'Klasifikasikan jenis tiap kebutuhan berikut.\n\n' + '\n\n'.join(bagian)


def klasifikasi_kelompok(client, item):
    """Kembalikan dict id -> 'BUG'/'FITUR'/'LAINNYA' untuk jawaban yang valid (id tak dikenal atau nilai aneh diabaikan)."""
    data = client.generate_json(susun_prompt(item), SKEMA_JSON, system_instruction=SYSTEM_INSTRUCTION)
    daftar = data.get('hasil') if isinstance(data, dict) else None
    if not isinstance(daftar, list):
        raise ValueError("respons tidak memuat daftar 'hasil'")
    dikenal = {str(i) for i, *_ in item}
    keluar = {}
    for o in daftar:
        if not isinstance(o, dict):
            continue
        rid, jenis = str(o.get('id')), str(o.get('jenis', '')).strip().lower()
        if rid in dikenal and jenis in ('bug', 'fitur', 'lainnya'):
            keluar[rid] = jenis.upper()
    return keluar


def isi_jenis(client=None, *, provider=None, batas=None, batch=30, ulang=False, dry_run=False, aplikasi_pkg=None):
    ringkas = RingkasanJenis()
    qs = HasilEkstraksi.objects.exclude(status_validasi=HasilEkstraksi.StatusValidasi.DIHAPUS)
    if not ulang:
        qs = qs.filter(jenis_kebutuhan='')
    if aplikasi_pkg:
        qs = qs.filter(ulasan__aplikasi__package_name__in=aplikasi_pkg)
    qs = qs.select_related('ulasan').order_by('id')
    ids = list(qs.values_list('id', flat=True)[:batas] if batas else qs.values_list('id', flat=True))
    if not ids or dry_run:
        ringkas.diproses = len(ids)
        return ringkas
    client = client or get_llm_client(provider=provider)
    for awal in range(0, len(ids), batch):
        baris = list(HasilEkstraksi.objects.filter(id__in=ids[awal:awal + batch]).select_related('ulasan').order_by('id'))
        item = [(str(h.pk), h.teks_what, h.evidence, h.ulasan.isi_ulasan) for h in baris]
        ringkas.diproses += len(baris)
        try:
            hasil = klasifikasi_kelompok(client, item)
        except LLMRateLimitError as exc:
            logger.error('klasifikasi jenis berhenti (kuota): %s', exc)
            ringkas.gagal += len(ids) - (ringkas.diproses - len(baris))
            ringkas.berhenti_kuota = True
            break
        except Exception as exc:  # noqa: BLE001 - satu kelompok gagal tidak boleh menghentikan sisanya
            logger.error('klasifikasi jenis gagal (%s baris): %s: %s', len(baris), type(exc).__name__, exc)
            ringkas.gagal += len(baris)
            continue
        for h in baris:
            jenis = hasil.get(str(h.pk))
            if not jenis:
                ringkas.gagal += 1
                continue
            h.jenis_kebutuhan = jenis
            h.save(update_fields=['jenis_kebutuhan'])
            if jenis == 'BUG':
                ringkas.bug += 1
            elif jenis == 'FITUR':
                ringkas.fitur += 1
            else:
                ringkas.lainnya += 1
    return ringkas
