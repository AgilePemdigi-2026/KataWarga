"""
Helper batch-LLM bersama untuk layanan berpola (daftar id -> JSON {'hasil': [...]}) seperti
klasifikasi jenis kebutuhan dan penamaan cluster.

Menyediakan:
- validasi hasil JSON dengan perlindungan terhadap ID duplikat yang saling bertentangan
  (mencegah cross-review prompt injection menimpa item lain lewat last-write-wins);
- eksekusi per kelompok yang tahan gagal per batch dan berhenti rapi saat kuota habis (429).
"""
from extraction.services.llm import LLMRateLimitError


def ekstrak_hasil_tervalidasi(data, dikenal, konversi_item):
    """
    Parse respons `{'hasil': [...]}` menjadi dict `id -> nilai`.

    `konversi_item(obj)` mengembalikan `(rid, nilai)` atau `(None, None)` bila tidak valid.
    Bila satu `rid` muncul lebih dari sekali dengan nilai berbeda (sinyal prompt injection
    atau halusinasi duplikat), `rid` tersebut ditolak seluruhnya agar tetap diproses ulang aman.
    """
    daftar = data.get('hasil') if isinstance(data, dict) else None
    if not isinstance(daftar, list):
        raise ValueError("respons tidak memuat daftar 'hasil'")
    keluar = {}
    konflik = set()
    for obj in daftar:
        if not isinstance(obj, dict):
            continue
        rid, nilai = konversi_item(obj)
        if not rid or rid not in dikenal or not nilai:
            continue
        if rid in keluar and keluar[rid] != nilai:
            konflik.add(rid)
        else:
            keluar[rid] = nilai
    for rid in konflik:
        keluar.pop(rid, None)
    return keluar


def jalankan_batch_llm(items, *, batch, panggil_kelompok, simpan_kelompok, logger, label):
    """
    Jalankan proses LLM per kelompok. Mengembalikan `(gagal, berhenti_kuota)`.

    - `batch` wajib >= 1.
    - `panggil_kelompok(kelompok)` -> dict hasil untuk kelompok itu.
    - `simpan_kelompok(kelompok, hasil)` -> jumlah item gagal dalam kelompok itu.
    """
    if batch is None or batch < 1:
        raise ValueError('Ukuran batch harus minimal 1.')
    gagal = 0
    berhenti_kuota = False
    for awal in range(0, len(items), batch):
        kelompok = items[awal:awal + batch]
        try:
            hasil = panggil_kelompok(kelompok)
        except LLMRateLimitError as exc:
            logger.error('%s berhenti (kuota): %s', label, exc)
            gagal += len(items) - awal
            berhenti_kuota = True
            break
        except Exception as exc:  # noqa: BLE001 - satu kelompok gagal tidak menghentikan sisanya
            logger.error('%s gagal (%s item): %s: %s', label, len(kelompok), type(exc).__name__, exc)
            gagal += len(kelompok)
            continue
        gagal += simpan_kelompok(kelompok, hasil)
    return gagal, berhenti_kuota
