"""Model Pengguna — custom user dengan role (§4, §5, Issue #54 KW-10)."""
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower


class User(AbstractUser):
    class RolePengguna(models.TextChoices):
        REQUIREMENTS_ENGINEER = 'REQUIREMENTS_ENGINEER', 'Requirements Engineer'
        ANALYST = 'ANALYST', 'Analyst'
        PRODUCT_OWNER = 'PRODUCT_OWNER', 'Product Owner'
        TIM_DEVELOPER = 'TIM_DEVELOPER', 'Tim Developer'

    role = models.CharField(
        max_length=30,
        choices=RolePengguna.choices,
        default=RolePengguna.REQUIREMENTS_ENGINEER,
    )

    class Meta:
        verbose_name = 'Pengguna'
        verbose_name_plural = 'Pengguna'
        constraints = [
            models.UniqueConstraint(
                Lower('email'),
                condition=~Q(email=''),
                name='uniq_user_email_ci_nonempty',
            ),
        ]

    def save(self, *args, **kwargs):
        self.email = (self.email or '').strip().lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.username} ({self.get_role_display()})"
