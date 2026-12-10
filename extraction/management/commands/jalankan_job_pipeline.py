"""
Management command internal: python manage.py jalankan_job_pipeline <job_id>

Dipanggil oleh `extraction.services.job_pipeline.luncurkan_subprocess()` pada proses terpisah
dari worker Gunicorn sehingga proses ekstraksi/embedding tidak kena timeout HTTP 100s/120s.
"""
from django.core.management.base import BaseCommand, CommandError

from extraction.models import JobPipeline
from extraction.services import job_pipeline


class Command(BaseCommand):
    help = 'Jalankan satu JobPipeline background berdasarkan ID.'

    def add_arguments(self, parser):
        parser.add_argument('job_id', type=int, help='Primary key JobPipeline yang akan dieksekusi.')

    def handle(self, *args, **opts):
        job_id = opts['job_id']
        try:
            job = job_pipeline.eksekusi_job(job_id)
        except JobPipeline.DoesNotExist:
            raise CommandError(f'JobPipeline #{job_id} tidak ditemukan.')

        if job.status == JobPipeline.Status.GAGAL:
            raise CommandError(f'JobPipeline #{job.pk} gagal: {job.pesan_error}')
        self.stdout.write(self.style.SUCCESS(f'JobPipeline #{job.pk} selesai: {job.ringkasan}'))
