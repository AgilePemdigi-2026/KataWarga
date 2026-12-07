import django.db.models.deletion
from django.db import migrations, models


def _isi_aplikasi_cluster_lama(apps, schema_editor):
    """Isi `Cluster.aplikasi` untuk cluster lama yang seluruh anggotanya berasal dari satu aplikasi."""
    Cluster = apps.get_model('extraction', 'Cluster')
    ClusterAnggota = apps.get_model('extraction', 'ClusterAnggota')
    for cluster in Cluster.objects.filter(aplikasi__isnull=True).iterator():
        app_ids = set(
            ClusterAnggota.objects.filter(cluster_id=cluster.pk)
            .exclude(hasil_ekstraksi__status_validasi='DIHAPUS')
            .values_list('hasil_ekstraksi__ulasan__aplikasi_id', flat=True)
        )
        app_ids.discard(None)
        if len(app_ids) == 1:
            cluster.aplikasi_id = next(iter(app_ids))
            cluster.save(update_fields=['aplikasi'])


class Migration(migrations.Migration):

    dependencies = [
        ('reviews', '0003_ulasan_alasan_filter'),
        ('extraction', '0008_jenis_lainnya'),
    ]

    operations = [
        migrations.AddField(
            model_name='cluster',
            name='aplikasi',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='cluster_set',
                to='reviews.aplikasi',
            ),
        ),
        migrations.RunPython(_isi_aplikasi_cluster_lama, migrations.RunPython.noop),
    ]
