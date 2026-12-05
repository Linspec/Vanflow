import os
import uuid
from django.conf import settings
from django.core.validators import FileExtensionValidator, MinValueValidator
from django.db import models


def receipt_upload_path(instance, filename):
    """Renomeia o arquivo com UUID para evitar Path Traversal e colisão."""
    ext = os.path.splitext(filename)[1].lower()
    return f"receipts/{instance.date.year}/{instance.date.month}/{uuid.uuid4()}{ext}"


class Vehicle(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=60)
    plate = models.CharField(max_length=10, unique=True)
    capacity = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.name} ({self.plate}) - {self.capacity} lug."


class Route(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100)
    ad_group_id = models.CharField(
        max_length=100, blank=True, help_text="Grupo de segurança no AD/GIA (ex: SG_VAN_NITEROI)"
    )
    default_policy = models.CharField(
        max_length=20,
        choices=[
            ("LOCKED_SCHEDULE", "Travado em horário fixo"),
            ("LOCKED_ROUTE", "Travado na rota"),
            ("FLEXIBLE", "Flexível"),
        ],
        default="FLEXIBLE",
    )
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class RouteStop(models.Model):
    """Múltiplos pontos de parada ordenados por rota."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    route = models.ForeignKey(Route, on_delete=models.CASCADE, related_name="stops")
    name = models.CharField(max_length=120)
    address = models.CharField(max_length=255, blank=True)
    order = models.PositiveSmallIntegerField(default=1)
    offset_minutes = models.PositiveSmallIntegerField(
        default=0, help_text="Minutos após a saída inicial"
    )

    class Meta:
        ordering = ["route", "order"]
        unique_together = ("route", "order")

    def __str__(self):
        return f"{self.route.name} - #{self.order} {self.name}"


class ScheduleTemplate(models.Model):
    """Preset do Admin: define a grade fixa para gerar viagens diárias automaticamente."""
    class TripType(models.TextChoices):
        IDA = "IDA", "Ida (Trabalho)"
        VOLTA = "VOLTA", "Volta (Casa)"
        ALMOCO_IDA = "ALMOCO_IDA", "Almoço (Ida)"
        ALMOCO_VOLTA = "ALMOCO_VOLTA", "Almoço (Volta)"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    route = models.ForeignKey(Route, on_delete=models.CASCADE, related_name="templates")
    vehicle = models.ForeignKey(Vehicle, on_delete=models.PROTECT)
    driver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        limit_choices_to={"role": "DRIVER"},
    )
    trip_type = models.CharField(max_length=15, choices=TripType.choices)
    departure_time = models.TimeField()
    cutoff_minutes_before = models.PositiveSmallIntegerField(default=30)
    allow_driver_unlock = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.route.name} | {self.get_trip_type_display()} - {self.departure_time:%H:%M}"


class DailyTrip(models.Model):
    """Instância real da viagem no dia."""
    class Status(models.TextChoices):
        OPEN = "OPEN", "Aberta para reservas"
        LOCKED = "LOCKED", "Lista travada"
        EMPTY_DISPENSED = "EMPTY_DISPENSED", "Dispensada (0 passageiros)"
        COMPLETED = "COMPLETED", "Concluída"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    date = models.DateField(db_index=True)
    template = models.ForeignKey(ScheduleTemplate, on_delete=models.SET_NULL, null=True, blank=True)
    route = models.ForeignKey(Route, on_delete=models.PROTECT)
    vehicle = models.ForeignKey(Vehicle, on_delete=models.PROTECT)
    driver = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="driven_trips"
    )
    trip_type = models.CharField(max_length=15, choices=ScheduleTemplate.TripType.choices)
    departure_time = models.TimeField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    allow_driver_unlock = models.BooleanField(default=True)

    booking_opens_at = models.DateTimeField()
    booking_locks_at = models.DateTimeField()

    class Meta:
        ordering = ["date", "departure_time"]

    @property
    def active_bookings_count(self):
        return self.bookings.filter(status__in=["CONFIRMED", "CHECKED_IN"]).count()

    @property
    def available_seats(self):
        return max(0, self.vehicle.capacity - self.active_bookings_count)


class UserDefaultSchedule(models.Model):
    """Padrão próprio do passageiro para confirmação em 1 clique."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="default_schedules"
    )
    template = models.ForeignKey(ScheduleTemplate, on_delete=models.CASCADE)
    boarding_stop = models.ForeignKey(RouteStop, on_delete=models.PROTECT)

    class Meta:
        unique_together = ("user", "template")


class Booking(models.Model):
    class Status(models.TextChoices):
        CONFIRMED = "CONFIRMED", "Confirmada"
        CHECKED_IN = "CHECKED_IN", "Check-in realizado"
        CANCELLED = "CANCELLED", "Cancelada"
        NO_SHOW = "NO_SHOW", "Falta (No-Show)"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    trip = models.ForeignKey(DailyTrip, on_delete=models.CASCADE, related_name="bookings")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="bookings"
    )
    boarding_stop = models.ForeignKey(RouteStop, on_delete=models.PROTECT)
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.CONFIRMED)
    created_at = models.DateTimeField(auto_now_add=True)
    checked_in_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["trip", "user"],
                condition=models.Q(status__in=["CONFIRMED", "CHECKED_IN"]),
                name="unique_active_booking_per_trip",
            )
        ]


class QuickMessage(models.Model):
    """Mensagens prontas (1 toque) para o motorista não digitar dirigindo."""
    text = models.CharField(max_length=140)
    severity = models.CharField(
        max_length=10,
        choices=[("INFO", "Informativo"), ("WARN", "Atenção"), ("ALERT", "Atraso")],
        default="INFO",
    )
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.text


class TripUpdate(models.Model):
    """Feed de avisos da viagem."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    trip = models.ForeignKey(DailyTrip, on_delete=models.CASCADE, related_name="updates")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    message = models.CharField(max_length=255)
    severity = models.CharField(max_length=10, default="INFO")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class FleetExpense(models.Model):
    """Controle de gastos (combustível, pedágio, Uber extra) com evidência."""
    class Category(models.TextChoices):
        FUEL = "FUEL", "Combustível"
        TOLL = "TOLL", "Pedágio"
        MAINTENANCE = "MAINTENANCE", "Manutenção"
        EXTRA_RIDE = "EXTRA_RIDE", "Carro Extra / Uber Corporativo"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    date = models.DateField()
    vehicle = models.ForeignKey(Vehicle, on_delete=models.PROTECT, null=True, blank=True)
    route = models.ForeignKey(Route, on_delete=models.SET_NULL, null=True, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    category = models.CharField(max_length=15, choices=Category.choices)
    amount = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0.01)])
    liters = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    odometer_km = models.PositiveIntegerField(null=True, blank=True)
    notes = models.CharField(max_length=255, blank=True)
    receipt_file = models.FileField(
        upload_to=receipt_upload_path,
        blank=True,
        null=True,
        validators=[FileExtensionValidator(allowed_extensions=["pdf", "jpg", "jpeg", "png"])],
    )
    created_at = models.DateTimeField(auto_now_add=True)


class StopSuggestion(models.Model):
    """Sugestão e votação de novos pontos de embarque."""
    class Status(models.TextChoices):
        PENDING = "PENDING", "Em votação / Análise"
        COUNTERPROPOSAL = "COUNTERPROPOSAL", "Contraproposta do Admin"
        APPROVED = "APPROVED", "Aprovado (Adicionado à rota)"
        REJECTED = "REJECTED", "Não aprovado"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    route = models.ForeignKey(Route, on_delete=models.CASCADE, related_name="stop_suggestions")
    suggested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="stop_suggestions"
    )
    stop_name = models.CharField(max_length=120, verbose_name="Nome do ponto sugerido")
    neighborhood = models.CharField(max_length=100, verbose_name="Bairro / Referência")
    voters = models.ManyToManyField(
        settings.AUTH_USER_MODEL, related_name="voted_stop_suggestions", blank=True
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    admin_response = models.CharField(max_length=255, blank=True, verbose_name="Resposta / Contraproposta")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.stop_name} ({self.route.name})"


class WeeklyIntent(models.Model):
    """
    Prévia semanal de uso: o passageiro avisa antes quais dias pretende ir.
    Isso não trava vaga, mas dá pro Admin a previsão de demanda pra acionar
    carro extra ou Uber antes do dia lotar.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="weekly_intents"
    )
    route = models.ForeignKey(Route, on_delete=models.CASCADE, related_name="weekly_intents")
    date = models.DateField(db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "route", "date")
        ordering = ["date"]


class ExtraRide(models.Model):
    """
    Alocação de Carro Extra ou Uber Corporativo quando a demanda passa da van.
    Fica visível pros passageiros da rota com o voucher ou ponto de encontro.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    date = models.DateField(db_index=True)
    route = models.ForeignKey(Route, on_delete=models.CASCADE, related_name="extra_rides")
    trip_type = models.CharField(
        max_length=15, choices=ScheduleTemplate.TripType.choices, default="IDA"
    )
    provider = models.CharField(max_length=80, verbose_name="Tipo (ex: Uber Corporativo, Carro Extra)")
    instructions = models.CharField(
        max_length=255, verbose_name="Instruções / Voucher / Ponto de encontro"
    )
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["date", "-created_at"]