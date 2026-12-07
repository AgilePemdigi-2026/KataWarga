"""
Uji koneksi LLM kampus (Ollama, OpenAI-compatible) dan/atau Gemini.

    python manage.py llm_check --provider kampus --daftar-model
    python manage.py llm_check --provider semua

Endpoint kampus hanya terjangkau dari aplikasi yang berjalan di server (Coolify), bukan dari laptop.
"""
import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from extraction.services.llm import LLMError, get_llm_client

SKEMA_UJI = {'type': 'object', 'properties': {'balasan': {'type': 'string'}}, 'required': ['balasan']}


class Command(BaseCommand):
    help = 'Uji koneksi, daftar model, dan waktu respons LLM (kampus/gemini).'

    def add_arguments(self, parser):
        parser.add_argument('--provider', choices=['kampus', 'gemini', 'semua'], default='kampus')
        parser.add_argument('--daftar-model', action='store_true')

    def handle(self, *args, **opts):
        daftar = ['kampus', 'gemini'] if opts['provider'] == 'semua' else [opts['provider']]
        gagal = 0
        for provider in daftar:
            self.stdout.write(f'== {provider} ==')
            if provider == 'kampus':
                self.stdout.write(f"base_url={settings.LLM_KAMPUS['base_url'] or '(kosong)'} "
                                  f"model={settings.LLM_KAMPUS['model']} "
                                  f"embedding={settings.LLM_KAMPUS['embedding_model'] or '(tidak ada)'}")
            try:
                klien = get_llm_client(provider=provider)
                if opts['daftar_model']:
                    self.stdout.write('model tersedia: ' + (', '.join(klien.daftar_model()) or '(kosong)'))
                t0 = time.monotonic()
                hasil = klien.generate_json('Balas dengan JSON: {"balasan": "halo"}', SKEMA_UJI)
                dt = time.monotonic() - t0
                self.stdout.write(self.style.SUCCESS(f'OK {klien.model}: {hasil} ({dt:.1f} dtk)'))
            except (LLMError, ValueError) as exc:
                gagal += 1
                self.stdout.write(self.style.ERROR(f'GAGAL {type(exc).__name__}: {exc}'))
        if gagal:
            raise CommandError(f'{gagal} penyedia gagal diuji.')
