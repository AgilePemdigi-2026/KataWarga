"""
TDD tests untuk Issue #54 ([AUTH-01] KW-10):
- Normalisasi email otomatis (strip + lowercase) saat penyimpanan User.
- Constraint unik case-insensitive pada level database (non-empty email).
- Penanganan IntegrityError yang anggun di signup_view & profile_view.
"""
from unittest.mock import patch

import pytest
from django.db import IntegrityError, transaction
from django.urls import reverse

from accounts.models import User


pytestmark = pytest.mark.django_db


def test_user_save_normalisasi_email_dan_constraint_unik_case_insensitive():
    u1 = User.objects.create_user(
        username="u_email_1",
        email="  Budi.Santoso@KataWarga.ID  ",
        password="Password123!",
    )
    u1.refresh_from_db()
    assert u1.email == "budi.santoso@katawarga.id"

    # Duplikat email berbeda kapitalisasi wajib ditolak di level database
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            User.objects.create_user(
                username="u_email_2",
                email="BUDI.SANTOSO@katawarga.id",
                password="Password123!",
            )


def test_user_email_kosong_ganda_tetap_diizinkan():
    u1 = User.objects.create_user(username="no_email_1", email="", password="Password123!")
    u2 = User.objects.create_user(username="no_email_2", email="", password="Password123!")
    assert u1.email == ""
    assert u2.email == ""


def test_signup_dan_profile_tangani_integrity_error_tanpa_500(client):
    # Simulasi race condition: form.clean_email lolos lalu DB melempar IntegrityError saat save
    with patch("accounts.views.SignUpForm.save", side_effect=IntegrityError("duplicate email")):
        resp = client.post(
            reverse("accounts:signup"),
            {
                "username": "race_signup",
                "email": "race@katawarga.test",
                "password1": "Xk9!pQ2#mL7v",
                "password2": "Xk9!pQ2#mL7v",
            },
        )
    assert resp.status_code == 200
    assert "Email sudah terdaftar" in resp.content.decode("utf-8")

    u = User.objects.create_user(
        username="race_prof",
        email="lama@katawarga.test",
        password="Xk9!pQ2#mL7v",
        is_active=True,
    )
    client.force_login(u)
    with patch.object(User, "save", side_effect=IntegrityError("duplicate email")):
        resp2 = client.post(reverse("accounts:profile"), {"email": "baru@katawarga.test"})
    assert resp2.status_code == 200
    assert "Email sudah digunakan akun lain" in resp2.content.decode("utf-8")
