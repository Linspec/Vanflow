import uuid
from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        PASSENGER = "PASSENGER", "Passageiro"
        DRIVER = "DRIVER", "Motorista"
        ADMIN = "ADMIN", "Administrador"

    class BookingPolicy(models.TextChoices):
        DEFAULT = "DEFAULT", "Seguir regra da rota"
        LOCKED_SCHEDULE = "LOCKED_SCHEDULE", "Travado em horário fixo"
        LOCKED_ROUTE = "LOCKED_ROUTE", "Travado em rota única"
        FLEXIBLE = "FLEXIBLE", "Flexível (múltiplas rotas)"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    role = models.CharField(max_length=15, choices=Role.choices, default=Role.PASSENGER)

    # Regra de negócio: 10 min de antecedência para pioneiros
    is_pioneer = models.BooleanField(default=False, verbose_name="Pioneiro do projeto")
    booking_policy = models.CharField(
        max_length=20, choices=BookingPolicy.choices, default=BookingPolicy.DEFAULT
    )

    # Preparação para SSO Entra ID / GIA (lista de grupos SG_VAN_*)
    entra_oid = models.CharField(max_length=64, blank=True, null=True, unique=True)
    ad_groups = models.JSONField(default=list, blank=True)

    # LGPD: Dados pessoais com finalidade específica (estudo de novos pontos)
    home_address = models.CharField(
        max_length=255, blank=True, verbose_name="Endereço residencial (LGPD)"
    )
    home_neighborhood = models.CharField(max_length=100, blank=True, verbose_name="Bairro")
    lgpd_consent_at = models.DateTimeField(null=True, blank=True)

    @property
    def public_display_name(self):
        """Retorna apenas Nome + Inicial do Sobrenome para a lista visível na van (LGPD)."""
        if self.first_name and self.last_name:
            return f"{self.first_name} {self.last_name[0]}."
        return self.get_full_name() or self.username

    def has_route_access(self, ad_group_name: str) -> bool:
        if self.role == self.Role.ADMIN or not ad_group_name:
            return True
        return ad_group_name in (self.ad_groups or [])


class AuditLog(models.Model):
    """Trilha de auditoria para compliance, segurança e LGPD."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name="audit_logs")
    action = models.CharField(max_length=100)
    target_model = models.CharField(max_length=50)
    target_id = models.CharField(max_length=64, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]