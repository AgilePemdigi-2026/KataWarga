from django.db import migrations, models
from django.db.models import Q
from django.db.models.functions import Lower


def _normalisasi_dan_amankan_email(apps, schema_editor):
    """Normalisasi email lama ke lowercase/strip dan hindari kegagalan migrasi jika ada duplikat legacy."""
    User = apps.get_model("accounts", "User")
    terlihat = set()
    for user in User.objects.all().order_by("pk"):
        norm = (user.email or "").strip().lower()
        target = norm
        if target:
            if target in terlihat:
                lokal, _, domain = target.partition("@")
                target = f"{lokal}+dup{user.pk}@{domain}" if domain else f"{target}+dup{user.pk}"
            terlihat.add(target)
        if user.email != target:
            user.email = target
            user.save(update_fields=["email"])


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(_normalisasi_dan_amankan_email, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="user",
            constraint=models.UniqueConstraint(
                Lower("email"),
                condition=~Q(email=""),
                name="uniq_user_email_ci_nonempty",
            ),
        ),
    ]
