"""
Clustering semantik berbasis embedding (Sprint 3, bagian D).

Mengikuti Prasetya et al. (JISEBI 12(2), 2026): embedding HANYA dari teks WHAT, jarak cosine,
agglomerative clustering dengan average linkage dan ambang jarak, dan story perwakilan
= anggota yang paling dekat ke centroid cluster.

Alur: pastikan embedding (cache di DB) -> matriks jarak cosine -> agglomerative -> simpan Cluster
(+ ClusterAnggota yang menautkan cluster ke hasil ekstraksi dan, lewat itu, ke ulasan sumber).
Metode TF-IDF lama (extraction/services/clustering.py) tetap tersedia sebagai baseline.
"""
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Optional

import numpy as np
from django.conf import settings
from django.db import transaction
from sklearn.cluster import AgglomerativeClustering
from sklearn.metrics import silhouette_score

from extraction.models import Cluster, ClusterAnggota, HasilEkstraksi
from extraction.services.clustering import bentuk_label_topik
from extraction.services.llm.pii import samarkan_pii

logger = logging.getLogger('extraction.clustering')
METODE = 'embedding'


# --------------------------------------------------------------------------- embedder
class Embedder(ABC):
    nama = 'embedder'

    @abstractmethod
    def embed(self, teks_list):
        """Kembalikan ndarray (n, d), tiap baris L2-normalized."""


def _normalisasi(matriks):
    m = np.asarray(matriks, dtype=float)
    norma = np.linalg.norm(m, axis=1, keepdims=True)
    norma[norma == 0] = 1.0
    return m / norma


class GeminiEmbedder(Embedder):
    def __init__(self, client=None, model=None, dimensi=None, batch=None, provider=None):
        from extraction.services.llm import get_llm_client
        provider = provider or settings.EMBED_PROVIDER  # didefinisikan di base.py; sengaja tanpa default agar salah ketik terlihat
        self.client = client or get_llm_client(provider=provider)
        if provider == 'kampus':
            default_model = settings.LLM_KAMPUS.get('embedding_model', '')
        else:
            default_model = settings.LLM.get('embedding_model', 'gemini-embedding-001')
        self.nama = model or default_model
        self.dimensi = dimensi or settings.LLM.get('embedding_dim')
        self.batch = batch or settings.CLUSTERING.get('batch_embedding', 50)

    def embed(self, teks_list):
        bersih = [samarkan_pii(t) for t in teks_list]
        hasil = []
        for awal in range(0, len(bersih), self.batch):
            hasil.extend(self.client.embed(
                bersih[awal:awal + self.batch], model=self.nama, dimensi=self.dimensi,
                task_type='CLUSTERING'))
        # Vektor berdimensi < penuh tidak otomatis ternormalisasi: normalisasi di sini.
        return _normalisasi(hasil)


# --------------------------------------------------------------------------- inti numerik
def jarak_cosine(vektor):
    """Matriks jarak cosine dari vektor L2-normalized."""
    v = _normalisasi(vektor)
    d = 1.0 - v @ v.T
    np.fill_diagonal(d, 0.0)
    return np.clip(d, 0.0, 2.0)


def bentuk_label(vektor, ambang, *, jarak=None):
    """Label cluster (agglomerative, cosine, average linkage, distance_threshold=ambang)."""
    n = len(vektor)
    if n == 1:
        return np.array([0])
    d = jarak if jarak is not None else jarak_cosine(vektor)
    return AgglomerativeClustering(
        n_clusters=None, metric='precomputed', linkage='average', distance_threshold=ambang,
    ).fit_predict(d)


def indeks_representatif(vektor_anggota):
    """Indeks anggota terdekat ke centroid (kemiripan cosine tertinggi)."""
    v = _normalisasi(vektor_anggota)
    centroid = v.mean(axis=0)
    norma = np.linalg.norm(centroid)
    if norma == 0:
        return 0
    return int(np.argmax(v @ (centroid / norma)))


def rata_jarak_internal(vektor_anggota):
    n = len(vektor_anggota)
    if n < 2:
        return 0.0
    d = jarak_cosine(vektor_anggota)
    return float(d.sum() / (n * (n - 1)))


def skor_silhouette(vektor, label, *, jarak=None):
    """Silhouette (cosine); None bila tidak terdefinisi (kurang dari 2 cluster atau semua singleton)."""
    k = len(set(label))
    if k < 2 or k >= len(label):
        return None
    d = jarak if jarak is not None else jarak_cosine(vektor)
    return float(silhouette_score(d, label, metric='precomputed'))


# --------------------------------------------------------------------------- DB
@dataclass
class HasilClusteringEmbedding:
    diproses: int = 0
    cluster_baru: int = 0
    anggota_ditambahkan: int = 0
    singleton: int = 0
    ukuran_maks: int = 0
    ambang: float = 0.0
    silhouette: Optional[float] = None
    embedding_baru: int = 0
    cluster_dihapus: int = 0
    ringkasan: List[dict] = field(default_factory=list)


def _default_queryset():
    return (
        HasilEkstraksi.objects.filter(cluster_set__isnull=True)
        .exclude(status_validasi=HasilEkstraksi.StatusValidasi.DIHAPUS)
        .exclude(teks_what='')
        .exclude(jenis_kebutuhan=HasilEkstraksi.JenisKebutuhan.LAINNYA)
        .select_related('ulasan__aplikasi')
        .order_by('id')
    )  # LAINNYA = bukan kebutuhan spesifik


def _queryset_bangun_ulang():
    """Populasi untuk pengelompokan ulang: semua hasil aktif kecuali yang sudah masuk cluster yang disentuh analis."""
    return (
        HasilEkstraksi.objects.exclude(status_validasi=HasilEkstraksi.StatusValidasi.DIHAPUS)
        .exclude(teks_what='')
        .exclude(jenis_kebutuhan=HasilEkstraksi.JenisKebutuhan.LAINNYA)
        .exclude(
            cluster_set__cluster__status_cluster__in=[
                s for s, _ in Cluster.StatusCluster.choices
                if s != Cluster.StatusCluster.MENUNGGU_VALIDASI
            ]
        )
        .select_related('ulasan__aplikasi')
        .order_by('id')
    )


def _partisi_per_aplikasi(items):
    """Kelompokkan item per `ulasan.aplikasi_id` agar satu cluster hanya milik satu aplikasi."""
    grup = {}
    for h in items:
        app_id = h.ulasan.aplikasi_id if h.ulasan_id else None
        grup.setdefault(app_id, []).append(h)
    return sorted(grup.items(), key=lambda kv: (-1 if kv[0] is None else kv[0]))


def _kunci_teks(teks):
    return ' '.join((teks or '').lower().split())


def pastikan_embedding(items, embedder):
    """
    Isi `embedding_what` untuk item yang belum punya (atau dari model lain). Mengembalikan jumlah item yang terisi.

    Hemat kuota: (1) teks WHAT yang sama persis (setelah normalisasi spasi/huruf besar) hanya di-embed SEKALI dan
    dipakai bersama, termasuk memakai ulang embedding yang sudah tersimpan di DB untuk teks yang sama;
    (2) disimpan PER BATCH, sehingga bila kuota habis (429) di tengah jalan, batch yang sudah berhasil tidak
    dihitung ulang pada percobaan berikutnya (penting untuk kuota harian free tier: 1.000 teks/hari).
    """
    perlu = [h for h in items if not h.embedding_what or h.model_embedding != embedder.nama]
    if not perlu:
        return 0
    cache = {}
    for teks, vek in (HasilEkstraksi.objects.filter(model_embedding=embedder.nama)
                      .exclude(embedding_what__isnull=True).values_list('teks_what', 'embedding_what')):
        cache.setdefault(_kunci_teks(teks), vek)
    unik = {}
    for h in perlu:
        k = _kunci_teks(h.teks_what)
        if k not in cache:
            unik.setdefault(k, h.teks_what)
    baru = list(unik.items())
    ukuran = getattr(embedder, 'batch', None) or settings.CLUSTERING.get('batch_embedding', 50)
    jeda = float(settings.CLUSTERING.get('jeda_embedding_detik', 35) or 0)
    terisi = set()

    def _isi():
        siap = [h for h in perlu if h.pk not in terisi and _kunci_teks(h.teks_what) in cache]
        for h in siap:
            h.embedding_what, h.model_embedding = cache[_kunci_teks(h.teks_what)], embedder.nama
            terisi.add(h.pk)
        if siap:
            HasilEkstraksi.objects.bulk_update(siap, ['embedding_what', 'model_embedding'], batch_size=200)

    for awal in range(0, len(baru), ukuran):
        potong = baru[awal:awal + ukuran]
        if awal and jeda:
            time.sleep(jeda)
        vektor = embedder.embed([samarkan_pii(teks) for _, teks in potong])
        for (k, _), v in zip(potong, vektor):
            cache[k] = [round(float(x), 6) for x in v]
        _isi()  # simpan per batch: kemajuan tidak hilang bila batch berikutnya gagal (429)
    _isi()  # item yang teksnya sudah ada di cache DB
    logger.info('embedding: %d item, %d teks unik di-embed, %d dipakai ulang', len(perlu), len(baru),
                len(perlu) - len(baru))
    return len(perlu)


def pusatkan(vektor):
    """Kurangi vektor rata-rata lalu normalisasi ulang. Embedding teks pendek sejenis cenderung rapat
    (anisotropik); pemusatan memperlebar jarak relatif antar-topik. Bila semua vektor identik,
    kembalikan vektor ternormalisasi agar jarak cosine antar-item tetap 0 (tidak pecah jadi singleton)."""
    v = np.asarray(vektor, dtype=float)
    if len(v) < 2:
        return v
    terpusat = v - v.mean(axis=0)
    if np.all(np.linalg.norm(terpusat, axis=1) < 1e-12):
        return _normalisasi(v)
    return _normalisasi(terpusat)


def _pakai_pusat(pusat):
    return pusat if pusat is not None else bool(getattr(settings, 'CLUSTERING', {}).get('pusatkan', True))


def _matriks(items, pusat=None):
    X = np.array([h.embedding_what for h in items], dtype=float)
    return pusatkan(X) if _pakai_pusat(pusat) else X


def _gabung_silhouette(skor_bobot):
    """Rata-rata tertimbang silhouette lintas partisi aplikasi yang memiliki silhouette terdefinisi."""
    valid = [(s, n) for s, n in skor_bobot if s is not None and n > 0]
    if not valid:
        return None
    total_n = sum(n for _, n in valid)
    return float(sum(s * n for s, n in valid) / total_n)


def sweep(ambang_list, queryset=None, embedder=None, pusat=None):
    """Untuk tiap ambang: jumlah cluster, singleton, ukuran terbesar, silhouette (dipisah per aplikasi). Tidak menyimpan."""
    embedder = embedder or GeminiEmbedder()
    # Tanpa queryset: seluruh populasi yang akan dikelompokkan ulang. Memakai _default_queryset() di sini
    # membuat sweep kosong begitu semua hasil sudah ber-cluster.
    items = list(queryset if queryset is not None else _queryset_bangun_ulang().distinct())
    if not items:
        return []
    pastikan_embedding(items, embedder)
    partisi = []
    for app_id, grup in _partisi_per_aplikasi(items):
        X_app = _matriks(grup, pusat)
        D_app = jarak_cosine(X_app) if len(X_app) > 1 else None
        partisi.append((app_id, grup, X_app, D_app))
    baris = []
    for a in ambang_list:
        total_cluster, total_singleton, ukuran_maks = 0, 0, 0
        sils = []
        for _, grup, X_app, D_app in partisi:
            label = bentuk_label(X_app, a, jarak=D_app)
            ukuran = np.bincount(label)
            total_cluster += int(len(ukuran))
            total_singleton += int((ukuran == 1).sum())
            ukuran_maks = max(ukuran_maks, int(ukuran.max()))
            sils.append((skor_silhouette(X_app, label, jarak=D_app), len(grup)))
        baris.append({
            'ambang': a,
            'cluster': total_cluster,
            'singleton': total_singleton,
            'ukuran_maks': ukuran_maks,
            'silhouette': _gabung_silhouette(sils),
        })
    return baris


def kelompokkan_embedding(queryset=None, distance_threshold=None, dry_run=False, embedder=None,
                          bangun_ulang=False, pusat=None):
    """
    Kelompokkan HasilEkstraksi (yang belum ber-cluster) berdasarkan embedding WHAT,
    DIPISAH PER APLIKASI sehingga ulasan dari aplikasi berbeda tidak pernah dicampur dalam satu cluster.
    `bangun_ulang`: hapus dulu cluster berstatus MENUNGGU_VALIDASI (yang belum disentuh analis)
    agar anggotanya ikut dikelompokkan ulang, mis. setelah ambang diubah.

    Embedding dihitung dan disimpan per batch DI LUAR transaksi cluster agar kemajuan cache
    tidak di-rollback saat kuota habis (429) dan lock DB tidak tertahan selama I/O jaringan.
    """
    cfg = getattr(settings, 'CLUSTERING', {})
    ambang = distance_threshold if distance_threshold is not None else cfg.get('ambang_embedding', 0.6)
    hasil = HasilClusteringEmbedding(ambang=ambang)

    if queryset is None:
        qs = _queryset_bangun_ulang() if bangun_ulang else _default_queryset()
        items = list(qs.distinct())
    else:
        items = list(queryset)
    hasil.diproses = len(items)
    if not items:
        if bangun_ulang and not dry_run and queryset is None:
            with transaction.atomic():
                hapus = Cluster.objects.filter(status_cluster=Cluster.StatusCluster.MENUNGGU_VALIDASI)
                hasil.cluster_dihapus = hapus.count()
                hapus.delete()
        return hasil

    embedder = embedder or GeminiEmbedder()
    hasil.embedding_baru = pastikan_embedding(items, embedder)  # cache embedding disimpan walau dry-run
    if dry_run and hasil.embedding_baru:
        logger.warning('dry_run: %s embedding baru TETAP ditulis ke basis data (cache embedding_what); '
                       'cluster tidak disimpan.', hasil.embedding_baru)

    rencana = []
    sils = []
    for app_id, grup in _partisi_per_aplikasi(items):
        X_app = _matriks(grup, pusat)
        D_app = jarak_cosine(X_app) if len(X_app) > 1 else None
        label = bentuk_label(X_app, ambang, jarak=D_app)
        sils.append((skor_silhouette(X_app, label, jarak=D_app), len(grup)))
        kelompok = {}
        for idx, lb in enumerate(label):
            kelompok.setdefault(int(lb), []).append(idx)
        for idxs in kelompok.values():
            sub = X_app[idxs]
            rep_idx = idxs[indeks_representatif(sub)]
            rata = rata_jarak_internal(sub)
            anggota_items = [grup[i] for i in idxs]
            rep_item = grup[rep_idx]
            rencana.append((app_id, anggota_items, rep_item, rata))

    rencana.sort(key=lambda r: len(r[1]), reverse=True)
    hasil.silhouette = _gabung_silhouette(sils)
    hasil.cluster_baru = len(rencana)
    hasil.anggota_ditambahkan = len(items)
    hasil.singleton = sum(1 for _, ang, _, _ in rencana if len(ang) == 1)
    hasil.ukuran_maks = max(len(ang) for _, ang, _, _ in rencana)

    for _, anggota_items, rep_item, rata in rencana:
        hasil.ringkasan.append({
            'ukuran': len(anggota_items),
            'representatif': rep_item.teks_what,
            'rata_jarak': round(rata, 3),
            'anggota': [h.teks_what for h in anggota_items if h.pk != rep_item.pk][:5],
        })

    if not dry_run:
        with transaction.atomic():
            if bangun_ulang and queryset is None:
                hapus = Cluster.objects.filter(status_cluster=Cluster.StatusCluster.MENUNGGU_VALIDASI)
                hasil.cluster_dihapus = hapus.count()
                hapus.delete()

            # Tutup jendela TOCTOU: selama embedding I/O, analis bisa saja menyetujui/menghapus
            # cluster atau item; kecualikan item yang kini sudah menempel di cluster aktif atau DIHAPUS.
            semua_ids = [h.pk for h in items]
            sudah_terpasang = set(
                ClusterAnggota.objects.filter(hasil_ekstraksi_id__in=semua_ids)
                .values_list('hasil_ekstraksi_id', flat=True)
            )
            masih_aktif = set(
                HasilEkstraksi.objects.filter(pk__in=semua_ids)
                .exclude(status_validasi=HasilEkstraksi.StatusValidasi.DIHAPUS)
                .values_list('pk', flat=True)
            )
            tervalidasi_rencana = []
            for app_id, anggota_items, rep_item, rata in rencana:
                sisa = [h for h in anggota_items if h.pk in masih_aktif and h.pk not in sudah_terpasang]
                if not sisa:
                    continue
                rep_final = rep_item if rep_item.pk in {h.pk for h in sisa} else sisa[0]
                tervalidasi_rencana.append((app_id, sisa, rep_final, rata))

            for app_id, anggota_items, rep_item, rata in tervalidasi_rencana:
                cluster = Cluster.objects.create(
                    aplikasi_id=app_id,
                    # label ringkas gaya Sprint 3 (frontend); story perwakilan disimpan di `representatif`
                    nama_topik=bentuk_label_topik(rep_item.teks_what, rep_item.teks_why)[:200],
                    jumlah_anggota=len(anggota_items),
                    status_cluster=Cluster.StatusCluster.MENUNGGU_VALIDASI,
                    representatif=rep_item,
                    metode=METODE,
                    ambang_jarak=ambang,
                    rata_jarak=rata,
                )
                ClusterAnggota.objects.bulk_create(
                    [ClusterAnggota(cluster=cluster, hasil_ekstraksi=h) for h in anggota_items]
                )

            if len(tervalidasi_rencana) != len(rencana) or sum(len(a) for _, a, _, _ in tervalidasi_rencana) != hasil.anggota_ditambahkan:
                hasil.cluster_baru = len(tervalidasi_rencana)
                hasil.anggota_ditambahkan = sum(len(a) for _, a, _, _ in tervalidasi_rencana)
                hasil.singleton = sum(1 for _, ang, _, _ in tervalidasi_rencana if len(ang) == 1)
                hasil.ukuran_maks = max((len(ang) for _, ang, _, _ in tervalidasi_rencana), default=0)
    logger.info('clustering embedding: n=%s cluster=%s singleton=%s ambang=%s silhouette=%s dry_run=%s',
                hasil.diproses, hasil.cluster_baru, hasil.singleton, ambang, hasil.silhouette, dry_run)
    return hasil
