from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('extraction', '0006_log_validasi'),
    ]

    operations = [
        migrations.AddField(
            model_name='hasilekstraksi',
            name='jenis_kebutuhan',
            field=models.CharField(blank=True, choices=[('BUG', 'Pelaporan Bug'), ('FITUR', 'Request Fitur')],
                                   db_index=True, default='', max_length=10),
        ),
    ]
