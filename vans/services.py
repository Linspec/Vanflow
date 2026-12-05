from datetime import timedelta
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from core.models import AuditLog
from vans.models import Booking, DailyTrip, RouteStop, TripUpdate, UserDefaultSchedule


def _log_action(actor, action, target_model, target_id, details=None, ip=None):
    """Registra trilha de auditoria pra LGPD e métricas de operação."""
    AuditLog.objects.create(
        actor=actor,
        action=action,
        target_model=target_model,
        target_id=str(target_id),
        details=details or {},
        ip_address=ip,
    )


def reserve_seat(user, trip_id, stop_id, ip_address=None):
    """
    Faz a reserva da vaga na van validando as regras do dia:
    - Acesso à rota via grupo do AD (GIA);
    - Pioneiros entram 10 min antes da abertura geral;
    - Trava de concorrência (select_for_update) contra overbooking.
    """
    now = timezone.now()

    with transaction.atomic():
        trip = DailyTrip.objects.select_for_update().select_related("route", "vehicle").get(id=trip_id)
        stop = RouteStop.objects.get(id=stop_id, route=trip.route)

        if not user.has_route_access(trip.route.ad_group_id):
            raise ValidationError("Você não tem permissão no grupo de acesso para esta rota.")

        if trip.status == DailyTrip.Status.LOCKED:
            raise ValidationError("A lista desta viagem já está travada. Fale com o motorista ou Admin.")
        if trip.status == DailyTrip.Status.COMPLETED:
            raise ValidationError("Esta viagem já foi concluída.")

        opens_at = trip.booking_opens_at
        if user.is_pioneer:
            opens_at = opens_at - timedelta(minutes=10)

        if now < opens_at:
            raise ValidationError(f"As reservas para você abrem às {timezone.localtime(opens_at):%H:%M}.")

        if Booking.objects.filter(trip=trip, user=user, status__in=["CONFIRMED", "CHECKED_IN"]).exists():
            raise ValidationError("Você já tem uma vaga reservada nesta viagem.")

        if trip.available_seats <= 0:
            raise ValidationError("Van lotada! Você será avisado se alguém cancelar.")

        booking = Booking.objects.create(
            trip=trip,
            user=user,
            boarding_stop=stop,
            status=Booking.Status.CONFIRMED,
        )

        if trip.status == DailyTrip.Status.EMPTY_DISPENSED:
            trip.status = DailyTrip.Status.OPEN
            trip.save(update_fields=["status"])

        _log_action(
            actor=user,
            action="BOOKING_CREATED",
            target_model="Booking",
            target_id=booking.id,
            details={"trip_id": str(trip.id), "stop": stop.name},
            ip=ip_address,
        )
        return booking


def confirm_default_schedule(user, target_date, ip_address=None):
    """Botão de 1 clique: reserva todos os horários salvos no padrão do passageiro."""
    defaults = UserDefaultSchedule.objects.filter(user=user).select_related("template", "boarding_stop")
    if not defaults.exists():
        raise ValidationError("Você ainda não configurou seu padrão de horários.")

    confirmed = []
    errors = []

    for pref in defaults:
        trip = DailyTrip.objects.filter(date=target_date, template=pref.template).first()
        if not trip:
            continue
        try:
            booking = reserve_seat(user, trip.id, pref.boarding_stop.id, ip_address=ip_address)
            confirmed.append(booking)
        except ValidationError as exc:
            errors.append(f"{trip.route.name} ({trip.departure_time:%H:%M}): {exc.message}")

    return confirmed, errors


def cancel_booking(user, booking_id, ip_address=None):
    """Cancela a reserva e dispara alerta de viagem vazia se zerar a van."""
    with transaction.atomic():
        booking = Booking.objects.select_for_update().select_related("trip").get(id=booking_id)

        if booking.user != user and user.role != user.Role.ADMIN:
            raise ValidationError("Você não tem permissão para cancelar esta reserva.")

        if booking.status == Booking.Status.CANCELLED:
            raise ValidationError("Esta reserva já estava cancelada.")

        booking.status = Booking.Status.CANCELLED
        booking.cancelled_at = timezone.now()
        booking.save(update_fields=["status", "cancelled_at"])

        trip = booking.trip
        if trip.active_bookings_count == 0 and trip.status == DailyTrip.Status.OPEN:
            trip.status = DailyTrip.Status.EMPTY_DISPENSED
            trip.save(update_fields=["status"])
            TripUpdate.objects.create(
                trip=trip,
                author=None,
                severity="ALERT",
                message="VIAGEM DISPENSADA (0 passageiros): Não é necessário deslocar a van neste horário.",
            )

        _log_action(
            actor=user,
            action="BOOKING_CANCELLED",
            target_model="Booking",
            target_id=booking.id,
            details={"trip_id": str(trip.id)},
            ip=ip_address,
        )
        return booking


def perform_checkin(user, booking_id, ip_address=None):
    """Confirma que o passageiro embarcou."""
    booking = Booking.objects.get(id=booking_id)

    if booking.user != user and user.role not in [user.Role.DRIVER, user.Role.ADMIN]:
        raise ValidationError("Sem permissão para fazer check-in nesta reserva.")

    if booking.status != Booking.Status.CONFIRMED:
        raise ValidationError("Apenas reservas confirmadas podem fazer check-in.")

    booking.status = Booking.Status.CHECKED_IN
    booking.checked_in_at = timezone.now()
    booking.save(update_fields=["status", "checked_in_at"])

    _log_action(user, "BOOKING_CHECKIN", "Booking", booking.id, ip=ip_address)
    return booking