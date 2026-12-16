"""
Test suite untuk Frontend UX contracts, template structure, dan static assets (P0.1, P1.1, P1.2, P2).
Kompatibel dengan pytest dan django.test.runner.DiscoverRunner.
"""

from pathlib import Path
from django.conf import settings
from django.test import SimpleTestCase


class FrontendUXContractsTestCase(SimpleTestCase):
    def test_pipeline_template_ux_contracts(self):
        """Memverifikasi template pipeline memiliki indeterminate progress dan atribut aksesibilitas."""
        template_path = Path(settings.BASE_DIR) / "templates" / "extraction" / "pipeline.html"
        self.assertTrue(template_path.exists(), "pipeline.html must exist")
        content = template_path.read_text(encoding="utf-8")

        self.assertTrue('id="pipeline-run-form"' in content or 'data-pipeline-form' in content)
        self.assertIn('id="pipeline-progress"', content)
        self.assertIn('role="status"', content)
        self.assertIn('aria-live="polite"', content)
        self.assertIn('kw-progress--indeterminate', content)
        self.assertIn("Pengambilan Review", content)
        self.assertIn("Filtering Review", content)
        self.assertIn("Ekstraksi AI &amp; Clustering", content)
        self.assertIn("Validasi Analyst", content)

    def test_compose_template_skeleton_separation(self):
        """
        Memverifikasi template compose memisahkan #story-results dari #story-loading
        sehingga skeleton DOM tidak tertimpa/hancur saat swap HTMX.
        """
        template_path = Path(settings.BASE_DIR) / "templates" / "stories" / "compose.html"
        self.assertTrue(template_path.exists(), "compose.html must exist")
        content = template_path.read_text(encoding="utf-8")

        self.assertIn('id="story-loading"', content)
        self.assertIn('id="story-results"', content)
        self.assertIn('hx-target="#story-results"', content)
        self.assertIn('hx-indicator="#story-loading"', content)

    def test_app_js_loading_lifecycle_contracts(self):
        """Memverifikasi app.js memiliki kontrak marker data-kw-loading dan lifecycle HTMX."""
        js_path = Path(settings.BASE_DIR) / "static" / "js" / "app.js"
        self.assertTrue(js_path.exists(), "app.js must exist")
        content = js_path.read_text(encoding="utf-8")

        self.assertTrue('submitter.dataset.kwLoading = "1"' in content or 'submitter.dataset.kwLoading' in content)
        self.assertIn('data-kw-loading', content)
        self.assertIn('data-kw-submitting', content)
        self.assertIn('[data-kw-loading="1"]', content)
        self.assertIn("htmx:afterRequest", content)
        self.assertIn("htmx:responseError", content)
        self.assertIn("htmx:sendError", content)
        self.assertIn("htmx:timeout", content)

    def test_app_css_reduced_motion_and_hover_contracts(self):
        """Memverifikasi CSS memiliki aturan prefers-reduced-motion dan transisi yang konsisten."""
        css_path = Path(settings.BASE_DIR) / "static" / "css" / "app.css"
        self.assertTrue(css_path.exists(), "app.css must exist")
        content = css_path.read_text(encoding="utf-8")

        self.assertIn("@media (prefers-reduced-motion: reduce)", content)
        self.assertIn("animation: none !important", content)
        self.assertIn("transition: none !important", content)
        self.assertIn(".kw-progress--indeterminate", content)
        self.assertIn(".kw-pipeline-progress", content)

    def test_auth_templates_extend_base_auth(self):
        """Memverifikasi base_auth.html tersedia dan diwarisi oleh seluruh template autentikasi."""
        base_auth_path = Path(settings.BASE_DIR) / "templates" / "accounts" / "base_auth.html"
        self.assertTrue(base_auth_path.exists(), "base_auth.html must exist")

        for filename in ("login.html", "signup.html", "forgot_password.html"):
            tpl_path = Path(settings.BASE_DIR) / "templates" / "accounts" / filename
            self.assertTrue(tpl_path.exists(), f"{filename} must exist")
            content = tpl_path.read_text(encoding="utf-8")
            self.assertIn('{% extends "accounts/base_auth.html" %}', content)

    def test_app_css_chart_and_auth_light_mode_contracts(self):
        """Memverifikasi token grafik, dukungan light-mode [aria-invalid="true"], dan pembersihan dead CSS."""
        css_path = Path(settings.BASE_DIR) / "static" / "css" / "app.css"
        content = css_path.read_text(encoding="utf-8")

        self.assertIn("--kw-chart-sentiment", content)
        self.assertIn("--kw-chart-story", content)
        self.assertIn(":where(html.light)", content)
        self.assertIn('[aria-invalid="true"]', content)
        self.assertIn(":where(html.light) .kw-auth-card .kw-input", content)
        self.assertIn('.kw-auth-card .kw-input[aria-invalid="true"]', content)

        # Aturan CSS mati yang sudah dihapus tidak boleh muncul kembali
        self.assertNotIn(".kw-chart-caption", content)
        self.assertNotIn(".kw-auth__art", content)

    def test_app_js_chart_and_password_toggle_contracts(self):
        """Memverifikasi helper grafik SVG/async dan preservasi ikon SVG toggle kata sandi di app.js."""
        js_path = Path(settings.BASE_DIR) / "static" / "js" / "app.js"
        content = js_path.read_text(encoding="utf-8")

        self.assertIn("parseOptionalNumber", content)
        self.assertIn("splitContiguousRuns", content)
        self.assertIn("AbortController", content)
        self.assertIn("initPasswordToggles", content)

        toggle_start = content.index("function initPasswordToggles()")
        toggle_end = content.index("function initSpotlight()", toggle_start)
        toggle_body = content[toggle_start:toggle_end]
        self.assertIn('if (!button.querySelector("svg"))', toggle_body)
