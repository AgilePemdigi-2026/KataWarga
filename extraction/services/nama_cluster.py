"""
Penamaan cluster oleh LLM (Sprint 3). Nama heuristik lama (`bentuk_label_topik`) hanya memotong tiga kata
pertama dari WHAT wakil cluster sehingga sering berupa potongan kalimat ("Kendala Giliran Mau Ngurus").
Di sini LLM membaca beberapa WHAT anggota lalu menulis nama topik singkat yang menggambarkan kebutuhannya.

Aturan aman:
- hanya cluster MENUNGGU_VALIDASI yang namanya BUKAN hasil edit manual (`nama_topik_manual=False`);
- secara bawaan hanya cluster yang namanya masih nama heuristik (idempoten, tidak memanggil LLM berulang);
  `ulang=True` menamai ulang semua yang memenuhi syarat pertama;
- gagal pada satu kelompok tidak menghentikan kelompok lain; nama lama dipertahankan.
"""
import logging
import re
from dataclasses import dataclass

from extraction.models import Cluster, HasilEkstraksi
from extraction.services.clustering import bentuk_label_topik
from extraction.services.llm import LLMRateLimitError, get_llm_client
from extraction.services.llm.pii import samarkan_pii

logger = logging.getLogger('extraction.pipeline')

VERSI_PROMPT_NAMA = 'n1'
CONTOH_PER_CLUSTER = 6
MAKS_KATA = 9
MAKS_KARAKTER = 80

SYSTEM_INSTRUCTION = """\
Kamu membantu analis kebutuhan perangkat lunak. Tiap cluster berisi kebutuhan pengguna (kalimat WHAT dari \
ulasan aplikasi layanan publik) yang mirip. Beri tiap cluster SATU nama topik dalam bahasa Indonesia baku.

Aturan nama:
- 3 sampai 8 kata, berupa frasa benda yang menyebut masalah atau kebutuhan SPESIFIK, bukan potongan kalimat. \
Contoh baik: "Kode EFIN tidak terkirim", "Unduh sertifikat vaksin gagal", "Pendaftaran harus datang ke Dukcapil", \
"Tombol lupa PIN tidak tersedia", "OTP SMS tidak masuk".
- Sebut aplikasi atau fitur bila itu inti topiknya (login, OTP, EFIN, NPWP, SPT, PIN, verifikasi wajah, notifikasi).
- Rangkum tema yang paling banyak muncul; abaikan anggota yang menyimpang. Jangan menyalin kalimat mentah, \
jangan memakai kata gaul atau emosi (ribet, parah, aneh), jangan diawali "Kendala" atau "Masalah" saja.
- Bila anggota terlalu umum untuk dirangkum, pakai nama jujur seperti "Keluhan umum aplikasi sering error".
- Jangan memuat nama orang, NIK, nomor telepon, atau email.
Kembalikan satu objek per id cluster, dengan id persis seperti input."""

SKEMA_JSON = {
    'type': 'object',
    'properties': {
        'hasil': {
            'type': 'array',
            'items': {
                'type': 'object',
                'properties': {'id': {'type': 'string'}, 'nama': {'type': 'string'}},
                'required': ['id', 'nama'],
            },
        },
    },
    'required': ['hasil'],
}


@dataclass
class RingkasanNama:
    diproses: int = 0
    diganti: int = 0
    gagal: int = 0
    berhenti_kuota: bool = False


def _contoh_what(cluster):
    """WHAT wakil dulu, lalu anggota lain (unik, aktif), maksimal CONTOH_PER_CLUSTER."""
    teks, terlihat = [], set()
    urutan = []
    if cluster.representatif_id and cluster.representatif:
        urutan.append(cluster.representatif)
    urutan += [ca.hasil_ekstraksi for ca in cluster.anggota_set.all()]
    for h in urutan:
        if h.status_validasi == HasilEkstraksi.StatusValidasi.DIHAPUS:
            continue
        t = ' '.join((h.teks_what or '').split())
        if t and t.lower() not in terlihat:
            terlihat.add(t.lower())
            teks.append(t)
        if len(teks) >= CONTOH_PER_CLUSTER:
            break
    return teks


def susun_prompt(item):
    """item: list[(id, jumlah_anggota, petunjuk_jenis, [what, ...])]."""
    bagian = []
    for cid, n, petunjuk, whats in item:
        baris = '\n'.join(f'  - {samarkan_pii(w)[:200]}' for w in whats)
        bagian.append(f'id: {cid}\nanggota: {n}\njenis dominan: {petunjuk or "-"}\ncontoh kebutuhan:\n{baris}')
    return 'Beri nama topik tiap cluster berikut.\n\n' + '\n\n'.join(bagian)


def bersihkan_nama(nama):
    """Rapikan nama dari LLM; kembalikan '' bila tidak layak dipakai."""
    t = re.sub(r'\s+', ' ', str(nama or '')).strip().strip('"\'`').rstrip('.')
    if not t:
        return ''
    kata = t.split()
    if len(kata) > MAKS_KATA:
        t = ' '.join(kata[:MAKS_KATA])
    t = t[:MAKS_KARAKTER].rstrip()
    if len(t.split()) < 2:
        return ''
    return t[0].upper() + t[1:]


def beri_nama_kelompok(client, item):
    """Kembalikan dict id -> nama bersih untuk jawaban valid (id tak dikenal / nama kosong diabaikan)."""
    data = client.generate_json(susun_prompt(item), SKEMA_JSON, system_instruction=SYSTEM_INSTRUCTION)
    daftar = data.get('hasil') if isinstance(data, dict) else None
    if not isinstance(daftar, list):
        raise ValueError("respons tidak memuat daftar 'hasil'")
    dikenal = {str(i) for i, *_ in item}
    keluar = {}
    for o in daftar:
        if not isinstance(o, dict):
            continue
        cid, nama = str(o.get('id')), bersihkan_nama(o.get('nama'))
        if cid in dikenal and nama:
            keluar[cid] = nama
    return keluar


def _masih_nama_heuristik(c):
    rep = c.representatif
    if rep is None:
        return False
    return c.nama_topik == bentuk_label_topik(rep.teks_what, rep.teks_why)[:200]


def namai_cluster(client=None, *, provider=None, batas=None, batch=12, ulang=False, dry_run=False):
    ringkas = RingkasanNama()
    qs = (Cluster.objects.filter(status_cluster=Cluster.StatusCluster.MENUNGGU_VALIDASI, nama_topik_manual=False)
          .select_related('representatif').prefetch_related('anggota_set__hasil_ekstraksi').order_by('-jumlah_anggota', 'id'))
    kandidat = [c for c in qs if ulang or _masih_nama_heuristik(c)]
    if batas:
        kandidat = kandidat[:batas]
    ringkas.diproses = len(kandidat)
    if not kandidat or dry_run:
        return ringkas
    client = client or get_llm_client(provider=provider)
    for awal in range(0, len(kandidat), batch):
        kelompok = kandidat[awal:awal + batch]
        item = []
        for c in kelompok:
            j = c.ringkasan_jenis()
            item.append((str(c.pk), c.jumlah_anggota, j['dominan'].lower(), _contoh_what(c)))
        try:
            hasil = beri_nama_kelompok(client, item)
        except LLMRateLimitError as exc:
            logger.error('penamaan cluster berhenti (kuota): %s', exc)
            ringkas.gagal += len(kandidat) - awal
            ringkas.berhenti_kuota = True
            break
        except Exception as exc:  # noqa: BLE001 - satu kelompok gagal tidak boleh menghentikan sisanya
            logger.error('penamaan cluster gagal (%s cluster): %s: %s', len(kelompok), type(exc).__name__, exc)
            ringkas.gagal += len(kelompok)
            continue
        for c in kelompok:
            nama = hasil.get(str(c.pk))
            if not nama:
                ringkas.gagal += 1
                continue
            c.nama_topik = nama[:200]
            c.save(update_fields=['nama_topik'])
            ringkas.diganti += 1
    return ringkas
