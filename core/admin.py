from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from core.models import AuditLog, User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "first_name", "last_name", "role", "is_pioneer", "home_neighborhood")
    list_filter = ("role", "is_pioneer", "booking_policy")
    search_fields = ("username", "first_name", "last_name", "email", "home_neighborhood")

    # Adiciona nossos campos de negócio e LGPD na tela de edição do usuário
    fieldsets = BaseUserAdmin.fieldsets + (
        ("Regras VanFlow & GIA", {
            "fields": ("role", "is_pioneer", "booking_policy", "entra_oid", "ad_groups"),
        }),
        ("Dados Residenciais (LGPD)", {
            "fields": ("home_address", "home_neighborhood", "lgpd_consent_at"),
        }),
    )


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    """Log de auditoria é somente leitura pra ninguém adulterar histórico."""
    list_display = ("created_at", "actor", "action", "target_model", "ip_address")
    list_filter = ("action", "target_model")
    search_fields = ("actor__username", "target_id")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False