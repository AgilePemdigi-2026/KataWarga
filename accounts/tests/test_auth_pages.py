"""Uji halaman autentikasi, keamanan login, lupa kata sandi, dan proteksi CSRF."""
from html.parser import HTMLParser
import re

import pytest
from django.test import Client
from django.urls import reverse

from accounts.models import User
from accounts.roles import role_home_url
from accounts.views import ForgotPasswordForm


pytestmark = pytest.mark.django_db

VALID_PASSWORD = "Xk9!pQ2#mL7v"


class _ToggleButtonParser(HTMLParser):
    """Ekstrak tombol toggle kata sandi beserta SVG anak dan teks terluarnya."""

    def __init__(self):
        super().__init__()
        self.buttons = []
        self._active = None
        self._svg_depth = 0

    def handle_starttag(self, tag, attrs):
        attr_map = dict(attrs)
        if tag == "button" and "data-toggle-password" in attr_map:
            self._active = {
                "attrs": attr_map,
                "svg_classes": [],
                "button_text": [],
            }
            return

        if self._active is not None and tag == "svg":
            self._svg_depth += 1
            classes = attr_map.get("class", "").split()
            self._active["svg_classes"].extend(classes)

    def handle_endtag(self, tag):
        if self._active is None:
            return
        if tag == "svg" and self._svg_depth > 0:
            self._svg_depth -= 1
        elif tag == "button":
            self.buttons.append(
                {
                    "attrs": self._active["attrs"],
                    "svg_classes": self._active["svg_classes"],
                    "text": "".join(self._active["button_text"]).strip(),
                }
            )
            self._active = None
            self._svg_depth = 0

    def handle_data(self, data):
        if self._active is not None and self._svg_depth == 0:
            self._active["button_text"].append(data)


def _extract_toggle_buttons(html):
    parser = _ToggleButtonParser()
    parser.feed(html)
    return parser.buttons


def _extract_csrf_token(html):
    match = re.search(
        r'name=["\']csrfmiddlewaretoken["\']\s+value=["\']([^"\']+)["\']',
        html,
    )
    if match:
        return match.group(1)
    match = re.search(
        r'value=["\']([^"\']+)["\']\s+name=["\']csrfmiddlewaretoken["\']',
        html,
    )
    assert match is not None, "Token CSRF hidden input tidak ditemukan di form HTML."
    return match.group(1)


def _create_user(username, role=User.RolePengguna.TIM_DEVELOPER, is_active=True, email=None):
    return User.objects.create_user(
        username=username,
        email=email or f"{username}@katawarga.test",
        password=VALID_PASSWORD,
        role=role,
        is_active=is_active,
    )


# ===========================================================================
# 1. Rendering & Struktur Halaman Autentikasi
# ===========================================================================


@pytest.mark.parametrize(
    "url_name,heading,subtitle,expected_toggles",
    [
        (
            "accounts:login",
            "Masuk ke KataWarga",
            "Gunakan akun yang sudah diaktifkan oleh Product Owner atau administrator.",
            ["password"],
        ),
        (
            "accounts:signup",
            "Daftar Akun KataWarga",
            "Buat akun baru untuk mengajukan akses ke ruang kerja tim.",
            ["password1", "password2"],
        ),
        (
            "accounts:forgot_password",
            "Lupa Kata Sandi",
            "Masukkan username atau email terdaftar untuk menerima instruksi pemulihan kata sandi.",
            [],
        ),
    ],
)
def test_auth_pages_render_shared_layout_and_security_hygiene(
    client, url_name, heading, subtitle, expected_toggles
):
    response = client.get(reverse(url_name))
    body = response.content.decode("utf-8")

    assert response.status_code == 200
    assert "css/app.css" in body
    assert "js/app.js" in body
    assert 'href="#auth-card"' in body
    assert 'id="auth-card"' in body

    assert heading in body
    assert subtitle in body
    if url_name == "accounts:forgot_password":
        assert "Lupa Kata Sandi?" not in body

    # Bebas <style> dan inline style="..."
    assert not re.search(r"<style\b", body, re.IGNORECASE)
    assert not re.search(r"""\sstyle\s*=\s*["']""", body, re.IGNORECASE)

    # Bebas tombol OAuth pihak ketiga (Google / Apple)
    assert "Google" not in body
    assert "Apple" not in body
    main_body = body[body.index("<main"):]
    assert "google" not in main_body.lower()
    assert "apple" not in main_body.lower()
    assert "oauth" not in main_body.lower()

    # Form POST dengan CSRF token hadir
    assert '<form method="post"' in body
    assert 'name="csrfmiddlewaretoken"' in body

    # Verifikasi toggle kata sandi berbasis SVG ikon mata tanpa teks "Tampilkan"
    buttons = _extract_toggle_buttons(body)
    assert [btn["attrs"]["data-toggle-password"] for btn in buttons] == expected_toggles
    for btn in buttons:
        assert btn["attrs"].get("aria-pressed") == "false"
        assert "kw-eye-icon--show" in btn["svg_classes"]
        assert "kw-eye-icon--hide" in btn["svg_classes"]
        assert "Tampilkan" not in btn["text"]
        assert btn["text"] == ""


# ===========================================================================
# 2. Keamanan LoginAuthenticationForm & login_view
# ===========================================================================


def test_inactive_signup_user_login_flow_and_activation_by_po(client):
    signup_resp = client.post(
        reverse("accounts:signup"),
        {
            "username": "warga_baru",
            "email": "warga.baru@katawarga.test",
            "password1": VALID_PASSWORD,
            "password2": VALID_PASSWORD,
        },
    )
    assert signup_resp.status_code == 302
    assert reverse("accounts:login") in signup_resp.url

    user = User.objects.get(username="warga_baru")
    assert user.is_active is False
    assert user.is_staff is False
    assert user.is_superuser is False

    # Password benar untuk akun nonaktif -> tetap unauthenticated + pesan jelas
    inactive_resp = client.post(
        reverse("accounts:login"),
        {"username": "warga_baru", "password": VALID_PASSWORD},
    )
    inactive_body = inactive_resp.content.decode("utf-8")
    assert inactive_resp.status_code == 200
    assert "_auth_user_id" not in client.session
    assert "Akun Anda belum aktif" in inactive_body
    assert "Product Owner" in inactive_body
    assert "administrator" in inactive_body

    # Product Owner mengaktifkan akun lewat toggle_active
    po_user = _create_user("po_aktivator", role=User.RolePengguna.PRODUCT_OWNER)
    po_client = Client()
    po_client.force_login(po_user)
    activate_resp = po_client.post(
        reverse("accounts:toggle_active", kwargs={"pk": user.pk})
    )
    assert activate_resp.status_code == 302
    user.refresh_from_db()
    assert user.is_active is True

    # Setelah diaktifkan PO, login berhasil dan mengautentikasi user
    user_client = Client()
    login_resp = user_client.post(
        reverse("accounts:login"),
        {"username": "warga_baru", "password": VALID_PASSWORD},
    )
    assert login_resp.status_code == 302
    assert login_resp.url == role_home_url(user.role)
    assert user_client.session.get("_auth_user_id") == str(user.pk)


def test_inactive_user_wrong_password_and_unknown_user_share_generic_error(client):
    _create_user("nonaktif_uji", is_active=False)

    resp_wrong_pw = client.post(
        reverse("accounts:login"),
        {"username": "nonaktif_uji", "password": "PasswordSalah123!"},
    )
    body_wrong_pw = resp_wrong_pw.content.decode("utf-8")

    resp_unknown = client.post(
        reverse("accounts:login"),
        {"username": "tidak_pernah_ada", "password": "PasswordSalah123!"},
    )
    body_unknown = resp_unknown.content.decode("utf-8")

    assert resp_wrong_pw.status_code == 200
    assert resp_unknown.status_code == 200
    assert "_auth_user_id" not in client.session

    # Anti-enumerasi: pesan akun nonaktif tidak boleh bocor saat password salah
    assert "Akun Anda belum aktif" not in body_wrong_pw
    assert "Akun Anda belum aktif" not in body_unknown

    errors_wrong_pw = list(resp_wrong_pw.context["form"].non_field_errors())
    errors_unknown = list(resp_unknown.context["form"].non_field_errors())
    assert len(errors_wrong_pw) == 1
    assert errors_wrong_pw == errors_unknown


def test_login_next_url_sanitization_strips_unsafe_and_preserves_safe(client):
    login_url = reverse("accounts:login")

    # Unsafe external & protocol-relative next URL ditolak pada GET hidden input
    for unsafe_next in ("https://evil.example/hijack", "//evil.example/hijack"):
        resp_evil_get = client.get(login_url, {"next": unsafe_next})
        evil_body = resp_evil_get.content.decode("utf-8")
        assert resp_evil_get.status_code == 200
        assert 'name="next"' not in evil_body
        assert "evil.example" not in evil_body

    # Safe internal next URL dipertahankan pada GET hidden input
    resp_safe_get = client.get(login_url, {"next": "/dashboard/"})
    safe_body = resp_safe_get.content.decode("utf-8")
    assert resp_safe_get.status_code == 200
    assert '<input type="hidden" name="next" value="/dashboard/">' in safe_body

    # Unsafe next saat POST tidak boleh mengarahkan ke host eksternal
    user = _create_user("user_next", role=User.RolePengguna.TIM_DEVELOPER)
    resp_evil_post = client.post(
        login_url,
        {
            "username": "user_next",
            "password": VALID_PASSWORD,
            "next": "https://evil.example/hijack",
        },
    )
    assert resp_evil_post.status_code == 302
    assert resp_evil_post.url == role_home_url(user.role)

    # Safe next saat POST digunakan sebagai tujuan redirect
    client_safe = Client()
    resp_safe_post = client_safe.post(
        login_url,
        {
            "username": "user_next",
            "password": VALID_PASSWORD,
            "next": "/dashboard/",
        },
    )
    assert resp_safe_post.status_code == 302
    assert resp_safe_post.url == "/dashboard/"


# ===========================================================================
# 3. Keamanan & UX ForgotPasswordForm dan forgot_password_view
# ===========================================================================


def test_forgot_password_get_renders_rbac_inset_policy(client):
    response = client.get(reverse("accounts:forgot_password"))
    body = response.content.decode("utf-8")

    assert response.status_code == 200
    assert "kw-auth-inset-list" in body
    assert "Administrator" in body
    assert "Product Owner" in body
    assert 'id="identifier"' in body
    assert 'name="csrfmiddlewaretoken"' in body


@pytest.mark.parametrize("blank_input", ["", "   ", "\t  "])
def test_forgot_password_post_blank_or_whitespace_shows_inline_error(client, blank_input):
    response = client.post(
        reverse("accounts:forgot_password"),
        {"identifier": blank_input},
    )
    body = response.content.decode("utf-8")

    assert response.status_code == 200
    assert 'aria-invalid="true"' in body
    assert "Masukkan username atau email terdaftar." in body
    assert response.context["submitted"] is False


def test_forgot_password_post_rejects_over_150_chars(client):
    long_identifier = "a" * 151
    response = client.post(
        reverse("accounts:forgot_password"),
        {"identifier": long_identifier},
    )
    body = response.content.decode("utf-8")

    assert response.status_code == 200
    assert 'aria-invalid="true"' in body
    assert "Username atau email maksimal 150 karakter." in body
    assert response.context["submitted"] is False


@pytest.mark.parametrize("bad_char", ["\x00", "\x7f", "\x85"])
def test_forgot_password_post_rejects_control_characters(client, bad_char):
    payload = f"user{bad_char}name"
    form = ForgotPasswordForm({"identifier": payload})
    assert form.is_valid() is False
    assert "identifier" in form.errors
    if bad_char != "\x00":
        assert "Username atau email mengandung karakter tidak valid." in form.errors["identifier"]

    response = client.post(
        reverse("accounts:forgot_password"),
        {"identifier": payload},
    )
    body = response.content.decode("utf-8")

    assert response.status_code == 200
    assert 'aria-invalid="true"' in body
    assert response.context["submitted"] is False
    assert response.context["form"].errors["identifier"]
    if bad_char != "\x00":
        assert "Username atau email mengandung karakter tidak valid." in body


def test_forgot_password_no_user_enumeration_zero_queries_and_xss_escaped(
    client, django_assert_num_queries
):
    existing_user = _create_user("ada_di_db", email="ada@katawarga.test")
    missing_username = "tidak_terdaftar_999"
    url = reverse("accounts:forgot_password")

    # Klien anonim tanpa session tidak boleh melakukan query sama sekali (0 query, termasuk ke accounts_user)
    with django_assert_num_queries(0):
        resp_existing = Client().post(url, {"identifier": existing_user.username})

    with django_assert_num_queries(0):
        resp_missing = Client().post(url, {"identifier": missing_username})

    assert resp_existing.status_code == 200
    assert resp_missing.status_code == 200

    body_existing = resp_existing.content.decode("utf-8")
    body_missing = resp_missing.content.decode("utf-8")

    assert "Administrator" in body_existing
    assert "Product Owner" in body_existing
    assert "tidak mengirim tautan reset otomatis" in body_existing

    # Struktur dan teks panduan RBAC harus identik antara akun ada dan tidak ada
    normalized_existing = body_existing.replace(existing_user.username, "__IDENTITAS__")
    normalized_missing = body_missing.replace(missing_username, "__IDENTITAS__")
    assert normalized_existing == normalized_missing

    # Payload HTML/XSS harus ter-escape oleh template engine
    xss_payload = "<script>alert(1)</script>"
    with django_assert_num_queries(0):
        resp_xss = Client().post(url, {"identifier": xss_payload})
    xss_body = resp_xss.content.decode("utf-8")

    assert resp_xss.status_code == 200
    assert xss_payload not in xss_body
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in xss_body


@pytest.mark.parametrize(
    "role",
    [
        User.RolePengguna.REQUIREMENTS_ENGINEER,
        User.RolePengguna.ANALYST,
        User.RolePengguna.PRODUCT_OWNER,
        User.RolePengguna.TIM_DEVELOPER,
    ],
)
def test_authenticated_user_redirected_from_forgot_password_on_get_and_post(client, role):
    user = _create_user(f"auth_{role.lower()}", role=role)
    client.force_login(user)
    expected_home = role_home_url(role)
    url = reverse("accounts:forgot_password")

    get_resp = client.get(url)
    assert get_resp.status_code == 302
    assert get_resp.url == expected_home

    post_resp = client.post(url, {"identifier": "apapun"})
    assert post_resp.status_code == 302
    assert post_resp.url == expected_home


# ===========================================================================
# 4. Penegakan Middleware CSRF pada Semua Form Autentikasi
# ===========================================================================


@pytest.mark.parametrize(
    "url_name,payload",
    [
        ("accounts:login", {"username": "u", "password": "p"}),
        (
            "accounts:signup",
            {
                "username": "u_baru",
                "email": "u_baru@katawarga.test",
                "password1": VALID_PASSWORD,
                "password2": VALID_PASSWORD,
            },
        ),
        ("accounts:forgot_password", {"identifier": "budi"}),
    ],
)
def test_auth_post_without_csrf_token_rejected_with_403(url_name, payload):
    csrf_client = Client(enforce_csrf_checks=True)
    response = csrf_client.post(reverse(url_name), payload)
    assert response.status_code == 403


def test_forgot_password_post_with_valid_csrf_token_succeeds():
    csrf_client = Client(enforce_csrf_checks=True)
    url = reverse("accounts:forgot_password")

    get_resp = csrf_client.get(url)
    assert get_resp.status_code == 200
    token = _extract_csrf_token(get_resp.content.decode("utf-8"))

    post_resp = csrf_client.post(
        url,
        {
            "identifier": "budi.santoso",
            "csrfmiddlewaretoken": token,
        },
    )
    assert post_resp.status_code == 200
    assert "budi.santoso" in post_resp.content.decode("utf-8")
