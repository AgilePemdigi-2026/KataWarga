# KataWarga

Platform ekstraksi kebutuhan perangkat lunak yang mengubah ulasan publik aplikasi layanan digital pemerintah di Google Play Store menjadi kandidat user story dan item backlog yang tervalidasi per aplikasi.

## Language

**Aplikasi**:
Satu layanan digital pemerintah target yang dianalisis secara terpisah (mis. SATU SEHAT, IKD, M-Pajak) dan memiliki tim pengembang serta backlog sendiri.
_Avoid_: Produk, sistem, target

**Ulasan**:
Satu komentar pengguna dari Google Play Store milik tepat satu **Aplikasi**, beserta rating bintang dan status penyaringan relevansinya (`LOLOS` atau `DIBUANG`).
_Avoid_: Review, komentar mentah

**Hasil Ekstraksi**:
Satu kandidat kebutuhan terstruktur (`WHO`, `WHAT`, `WHY`, dan kutipan bukti) yang diekstrak dari satu **Ulasan**. Satu **Ulasan** dapat menghasilkan beberapa **Hasil Ekstraksi**.
_Avoid_: Ekstraksi mentah, item NLP

**Jenis Kebutuhan**:
Klasifikasi tiap **Hasil Ekstraksi** menjadi `BUG` (gangguan fungsi yang seharusnya bekerja), `FITUR` (kemampuan atau perubahan alur yang diminta), atau `LAINNYA` (pujian/permintaan terlalu umum yang tidak diikutkan ke **Cluster**).
_Avoid_: Kategori, tipe ulasan

**Cluster**:
Kelompok **Hasil Ekstraksi** yang bermakna serupa dan **wajib berasal dari tepat satu Aplikasi**. Ulasan dari **Aplikasi** berbeda tidak pernah digabung dalam satu **Cluster** yang sama.
_Avoid_: Grup lintas-aplikasi, topik gabungan

**Representatif**:
Satu **Hasil Ekstraksi** aktif di dalam sebuah **Cluster** yang paling dekat ke pusat (centroid) kemiripan anggotanya dan menjadi sumber utama perumusan **User Story**.
_Avoid_: Sampel acak, anggota pertama

**User Story**:
Rumusan kebutuhan baku (*"Sebagai [WHO], saya ingin [WHAT], supaya [WHY]"*) beserta skor prioritas yang disusun dari tepat satu **Cluster** tervalidasi milik satu **Aplikasi** untuk ditinjau Product Owner.
_Avoid_: Tiket, requirement mentah

**Backlog Item**:
Satu **User Story** yang telah disetujui Product Owner untuk dikerjakan oleh Tim Developer pada **Aplikasi** terkait.
_Avoid_: Task, issue
