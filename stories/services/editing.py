"""
Layanan sunting dan pemulihan riwayat teks User Story (FR-APP-06 + keputusan RE & PO).

Aturan domain:
- Hanya User Story berstatus MENUNGGU_PERSETUJUAN yang boleh disunting atau dipulihkan.
- Hanya WHO (`peran`), WHAT (`kebutuhan`), dan WHY (`alasan`, opsional) yang boleh diubah;
  skor prioritas, kategori prioritas, dan ulasan bukti tetap terkunci.
- Versi asli AI disimpan permanen pada suntingan pertama (`*_asli`); setiap perubahan dan
  pemulihan dicatat sebagai entri append-only di `RiwayatEditUserStory`.
"""
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from stories.models import RiwayatEditUserStory, UserStory


MAX_BIGINT = (1 << 63) - 1


class EditUserStoryError(Exception):
    """Error validasi atau state guard saat menyunting/memulihkan User Story."""


def _bersihkan_teks(teks):
    if teks is None:
        return ''
    return ' '.join(str(teks).split())


def _pengguna_aktif(user):
    return user if user and getattr(user, 'is_authenticated', False) else None


def _kunci_story_bisa_diedit(story: UserStory) -> UserStory:
    locked = UserStory.objects.select_for_update().get(pk=story.pk)
    if locked.status_persetujuan != UserStory.StatusPersetujuan.MENUNGGU_PERSETUJUAN:
        raise EditUserStoryError(
            'User Story yang sudah diputuskan tidak dapat diedit. '
            f'Status saat ini: {locked.get_status_persetujuan_display()}.'
        )
    return locked


def _versi_berikutnya(story: UserStory) -> int:
    maks = story.riwayat_edit_set.aggregate(m=Max('versi'))['m'] or 0
    return int(maks) + 1


def _terapkan_perubahan(
    story_locked: UserStory,
    *,
    peran_baru: str,
    kebutuhan_baru: str,
    alasan_baru: str,
    aksi: str,
    catatan: str,
    editor_user=None,
) -> UserStory:
    peran_lama = story_locked.peran
    kebutuhan_lama = story_locked.kebutuhan
    alasan_lama = story_locked.alasan

    if (peran_baru, kebutuhan_baru, alasan_baru) == (peran_lama, kebutuhan_lama, alasan_lama):
        raise EditUserStoryError('Tidak ada perubahan pada teks User Story.')

    update_fields = [
        'peran',
        'kebutuhan',
        'alasan',
        'disunting_oleh',
        'tanggal_disunting',
    ]

    if not story_locked.pernah_disunting:
        story_locked.peran_asli = peran_lama
        story_locked.kebutuhan_asli = kebutuhan_lama
        story_locked.alasan_asli = alasan_lama
        story_locked.pernah_disunting = True
        update_fields.extend(['peran_asli', 'kebutuhan_asli', 'alasan_asli', 'pernah_disunting'])

    editor = _pengguna_aktif(editor_user)
    story_locked.peran = peran_baru
    story_locked.kebutuhan = kebutuhan_baru
    story_locked.alasan = alasan_baru
    story_locked.disunting_oleh = editor
    story_locked.tanggal_disunting = timezone.now()
    story_locked.save(update_fields=update_fields)

    RiwayatEditUserStory.objects.create(
        user_story=story_locked,
        versi=_versi_berikutnya(story_locked),
        aksi=aksi,
        peran_sebelum=peran_lama,
        kebutuhan_sebelum=kebutuhan_lama,
        alasan_sebelum=alasan_lama,
        peran_sesudah=peran_baru,
        kebutuhan_sesudah=kebutuhan_baru,
        alasan_sesudah=alasan_baru,
        catatan=_bersihkan_teks(catatan)[:300],
        pengguna=editor,
    )
    return story_locked


@transaction.atomic
def edit_user_story(
    story: UserStory,
    *,
    peran,
    kebutuhan,
    alasan='',
    catatan='',
    editor_user=None,
) -> UserStory:
    """Sunting WHO, WHAT, dan WHY (WHY boleh kosong) dan catat riwayat versi baru."""
    story_locked = _kunci_story_bisa_diedit(story)

    peran_baru = _bersihkan_teks(peran)
    kebutuhan_baru = _bersihkan_teks(kebutuhan)
    alasan_baru = _bersihkan_teks(alasan)

    if not peran_baru:
        raise EditUserStoryError('WHO (peran) tidak boleh kosong.')
    if not kebutuhan_baru:
        raise EditUserStoryError('WHAT (kebutuhan) tidak boleh kosong.')
    if len(peran_baru) > 200:
        raise EditUserStoryError('WHO (peran) maksimal 200 karakter.')
    if len(kebutuhan_baru) > 1000:
        raise EditUserStoryError('WHAT (kebutuhan) maksimal 1000 karakter.')
    if len(alasan_baru) > 1000:
        raise EditUserStoryError('WHY (alasan) maksimal 1000 karakter.')

    return _terapkan_perubahan(
        story_locked,
        peran_baru=peran_baru,
        kebutuhan_baru=kebutuhan_baru,
        alasan_baru=alasan_baru,
        aksi=RiwayatEditUserStory.Aksi.SUNTING,
        catatan=catatan,
        editor_user=editor_user,
    )


@transaction.atomic
def pulihkan_user_story(
    story: UserStory,
    *,
    versi_id=None,
    ke_asli: bool = False,
    editor_user=None,
) -> UserStory:
    """
    Pulihkan teks User Story ke versi asli AI (`ke_asli=True`) atau ke snapshot riwayat tertentu (`versi_id`).
    IDOR-safe: `versi_id` selalu difilter terhadap `user_story=story_locked`.
    """
    story_locked = _kunci_story_bisa_diedit(story)

    if ke_asli:
        if not story_locked.pernah_disunting:
            raise EditUserStoryError('User Story ini belum pernah diedit.')
        peran_target = story_locked.peran_asli
        kebutuhan_target = story_locked.kebutuhan_asli
        alasan_target = story_locked.alasan_asli
        catatan = 'Dipulihkan ke Versi Asli (AI)'
    elif versi_id is not None:
        try:
            versi_pk = int(versi_id)
        except (ValueError, TypeError):
            raise EditUserStoryError('Versi riwayat yang dipilih tidak valid.')
        if versi_pk < 1 or versi_pk > MAX_BIGINT:
            raise EditUserStoryError('Versi riwayat yang dipilih tidak ditemukan untuk User Story ini.')
        try:
            entry = RiwayatEditUserStory.objects.get(user_story=story_locked, pk=versi_pk)
        except RiwayatEditUserStory.DoesNotExist:
            raise EditUserStoryError('Versi riwayat yang dipilih tidak ditemukan untuk User Story ini.')
        peran_target = entry.peran_sesudah
        kebutuhan_target = entry.kebutuhan_sesudah
        alasan_target = entry.alasan_sesudah
        catatan = f'Dipulihkan ke Versi #{entry.versi}'
    else:
        raise EditUserStoryError('Pilih versi riwayat atau versi asli AI untuk dipulihkan.')

    if (peran_target, kebutuhan_target, alasan_target) == (
        story_locked.peran,
        story_locked.kebutuhan,
        story_locked.alasan,
    ):
        raise EditUserStoryError('Teks User Story saat ini sudah sama dengan versi tersebut.')

    return _terapkan_perubahan(
        story_locked,
        peran_baru=peran_target,
        kebutuhan_baru=kebutuhan_target,
        alasan_baru=alasan_target,
        aksi=RiwayatEditUserStory.Aksi.PULIHKAN,
        catatan=catatan,
        editor_user=editor_user,
    )
