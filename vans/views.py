import csv
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from django.contrib import messages
from django.contrib.auth import login
from django.core.exceptions import ValidationError
from django.db.models import Count, Max, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.models import AuditLog, User
from vans.models import (
    Booking, DailyTrip, ExtraRide, FleetExpense, QuickMessage,
    Route, RouteStop, ScheduleTemplate, StopSuggestion,
    TripUpdate, Vehicle, WeeklyIntent
)
from vans.services import cancel_booking, confirm_default_schedule, perform_checkin, reserve_seat


def _get_client_ip(request):
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    return xff.split(",")[0].strip() if xff else request.META.get("REMOTE_ADDR")


def demo_switch_role(request, username):
    user = get_object_or_404(User, username=username)
    login(request, user)
    messages.info(request, f"Perfil alternado para: {user.get_full_name()} ({user.get_role_display()})")
    return redirect(request.META.get("HTTP_REFERER") or "dashboard")


def dashboard(request):
    if not request.user.is_authenticated:
        demo_user = User.objects.filter(username="passageiro_demo").first()
        if demo_user:
            login(request, demo_user)
        else:
            return render(request, "base.html")

    today = timezone.localdate()
    all_trips = DailyTrip.objects.filter(date=today).select_related(
        "route", "vehicle", "driver"
    ).prefetch_related("route__stops", "bookings__user", "updates")

    if request.user.role == User.Role.ADMIN:
        visible_trips = list(all_trips)
    elif request.user.role == User.Role.DRIVER:
        visible_trips = [t for t in all_trips if t.driver_id == request.user.id]
    else:
        visible_trips = [t for t in all_trips if request.user.has_route_access(t.route.ad_group_id)]

    my_bookings = {
        b.trip_id: b
        for b in Booking.objects.filter(user=request.user, trip__date=today, status__in=["CONFIRMED", "CHECKED_IN"])
    }

    trips_data = []
    for trip in visible_trips:
        active_bookings = trip.bookings.filter(status__in=["CONFIRMED", "CHECKED_IN"]).select_related("user", "boarding_stop")
        stops_summary = []
        for stop in trip.route.stops.all():
            count = sum(1 for b in active_bookings if b.boarding_stop_id == stop.id)
            stops_summary.append({"stop": stop, "count": count})

        trips_data.append({
            "trip": trip,
            "my_booking": my_bookings.get(trip.id),
            "active_bookings": active_bookings,
            "stops_summary": stops_summary,
            "updates": trip.updates.all()[:3],
        })

    expenses = FleetExpense.objects.select_related("vehicle", "route", "recorded_by").order_by("-created_at")[:20]
    total_expenses = FleetExpense.objects.aggregate(total=Sum("amount"))["total"] or 0
    total_passengers_today = Booking.objects.filter(trip__date=today, status__in=["CONFIRMED", "CHECKED_IN"]).count()
    cost_per_passenger = (total_expenses / total_passengers_today) if total_passengers_today > 0 else 0

    context = {
        "today": today,
        "trips_data": trips_data,
        "quick_messages": QuickMessage.objects.filter(is_active=True),
        "expenses": expenses,
        "total_expenses": total_expenses,
        "total_passengers_today": total_passengers_today,
        "cost_per_passenger": cost_per_passenger,
        "vehicles": Vehicle.objects.filter(is_active=True),
        "routes": Route.objects.filter(is_active=True),
    }
    return render(request, "dashboard.html", context)


@require_POST
def action_confirm_default(request):
    try:
        confirmed, errors = confirm_default_schedule(request.user, timezone.localdate(), _get_client_ip(request))
        if confirmed:
            messages.success(request, f"{len(confirmed)} vaga(s) confirmada(s) pelo seu padrão!")
        for err in errors:
            messages.warning(request, err)
    except ValidationError as exc:
        messages.error(request, exc.message)
    return redirect("dashboard")


@require_POST
def action_reserve(request, trip_id):
    stop_id = request.POST.get("stop_id")
    try:
        reserve_seat(request.user, trip_id, stop_id, _get_client_ip(request))
        messages.success(request, "Vaga reservada com sucesso!")
    except ValidationError as exc:
        messages.error(request, exc.message)
    return redirect("dashboard")


@require_POST
def action_cancel(request, booking_id):
    try:
        cancel_booking(request.user, booking_id, _get_client_ip(request))
        messages.info(request, "Reserva cancelada. Sua vaga foi liberada para a equipe.")
    except ValidationError as exc:
        messages.error(request, exc.message)
    return redirect("dashboard")


@require_POST
def action_checkin(request, booking_id):
    try:
        perform_checkin(request.user, booking_id, _get_client_ip(request))
        messages.success(request, "Check-in confirmado! Boa viagem.")
    except ValidationError as exc:
        messages.error(request, exc.message)
    return redirect("dashboard")


@require_POST
def action_quick_message(request, trip_id):
    if request.user.role not in [User.Role.DRIVER, User.Role.ADMIN]:
        messages.error(request, "Apenas motoristas ou admins podem enviar avisos.")
        return redirect("dashboard")

    trip = get_object_or_404(DailyTrip, id=trip_id)
    msg_id = request.POST.get("quick_message_id")
    qm = get_object_or_404(QuickMessage, id=msg_id)
    TripUpdate.objects.create(trip=trip, author=request.user, message=qm.text, severity=qm.severity)
    messages.success(request, "Aviso enviado para os passageiros da rota!")
    return redirect("dashboard")


@require_POST
def action_toggle_lock(request, trip_id):
    trip = get_object_or_404(DailyTrip, id=trip_id)
    can_unlock = request.user.role == User.Role.ADMIN or (request.user.role == User.Role.DRIVER and trip.allow_driver_unlock)
    if not can_unlock:
        messages.error(request, "Você não tem permissão para alterar a trava desta lista.")
        return redirect("dashboard")

    trip.status = DailyTrip.Status.OPEN if trip.status == DailyTrip.Status.LOCKED else DailyTrip.Status.LOCKED
    trip.save(update_fields=["status"])
    messages.info(request, f"Status da viagem alterado para: {trip.get_status_display()}")
    return redirect("dashboard")


@require_POST
def action_add_expense(request):
    if request.user.role not in [User.Role.DRIVER, User.Role.ADMIN]:
        messages.error(request, "Sem permissão para lançar gastos.")
        return redirect("dashboard")

    try:
        amount = Decimal(request.POST.get("amount", "0").replace(",", "."))
        if amount <= 0:
            raise ValidationError("O valor do gasto precisa ser maior que zero.")
    except (InvalidOperation, ValueError):
        messages.error(request, "Informe um valor numérico válido.")
        return redirect("dashboard")
    except ValidationError as exc:
        messages.error(request, exc.message)
        return redirect("dashboard")

    expense = FleetExpense(
        date=timezone.localdate(),
        vehicle_id=request.POST.get("vehicle_id") or None,
        route_id=request.POST.get("route_id") or None,
        recorded_by=request.user,
        category=request.POST.get("category"),
        amount=amount,
        liters=request.POST.get("liters") or None,
        notes=request.POST.get("notes", "").strip(),
        receipt_file=request.FILES.get("receipt_file"),
    )

    try:
        expense.full_clean()
        expense.save()
        messages.success(request, "Gasto registrado com sucesso!")
    except ValidationError as exc:
        messages.error(request, f"Erro ao salvar gasto: {', '.join(exc.messages)}")

    return redirect("dashboard")


@require_POST
def action_delete_expense(request, expense_id):
    if request.user.role != User.Role.ADMIN:
        messages.error(request, "Apenas administradores podem excluir gastos.")
        return redirect("dashboard")

    expense = get_object_or_404(FleetExpense, id=expense_id)
    expense.delete()
    messages.info(request, "Lançamento de gasto removido.")
    return redirect("dashboard")


def _sanitize_csv_cell(value):
    text = str(value) if value is not None else ""
    if text and text[0] in ("=", "+", "-", "@"):
        return f"'{text}"
    return text


def export_bookings_csv(request):
    if not request.user.is_authenticated or request.user.role != User.Role.ADMIN:
        messages.error(request, "Apenas administradores podem exportar relatórios.")
        return redirect("dashboard")

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="reservas_{timezone.localdate()}.csv"'
    response.write("\ufeff")

    writer = csv.writer(response, delimiter=";")
    writer.writerow(["Data", "Horario", "Rota", "Tipo", "Passageiro", "Bairro (LGPD)", "Parada", "Status"])

    bookings = Booking.objects.select_related("trip__route", "user", "boarding_stop").order_by("-trip__date", "trip__departure_time")
    for b in bookings:
        writer.writerow([
            b.trip.date.strftime("%d/%m/%Y"),
            b.trip.departure_time.strftime("%H:%M"),
            _sanitize_csv_cell(b.trip.route.name),
            b.trip.get_trip_type_display(),
            _sanitize_csv_cell(b.user.get_full_name() or b.user.username),
            _sanitize_csv_cell(b.user.home_neighborhood),
            _sanitize_csv_cell(b.boarding_stop.name),
            b.get_status_display(),
        ])

    AuditLog.objects.create(
        actor=request.user,
        action="ADMIN_EXPORT_BOOKINGS_CSV",
        target_model="Booking",
        ip_address=_get_client_ip(request),
    )
    return response


def export_expenses_csv(request):
    if not request.user.is_authenticated or request.user.role != User.Role.ADMIN:
        messages.error(request, "Apenas administradores podem exportar relatórios.")
        return redirect("dashboard")

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="gastos_frota_{timezone.localdate()}.csv"'
    response.write("\ufeff")

    writer = csv.writer(response, delimiter=";")
    writer.writerow(["Data", "Categoria", "Veiculo", "Rota", "Valor (R$)", "Litros", "Observacao", "Lancado por"])

    for e in FleetExpense.objects.select_related("vehicle", "route", "recorded_by").order_by("-date"):
        writer.writerow([
            e.date.strftime("%d/%m/%Y"),
            e.get_category_display(),
            _sanitize_csv_cell(e.vehicle.name if e.vehicle else "-"),
            _sanitize_csv_cell(e.route.name if e.route else "-"),
            f"{e.amount:.2f}".replace(".", ","),
            e.liters or "",
            _sanitize_csv_cell(e.notes),
            _sanitize_csv_cell(e.recorded_by.get_full_name() if e.recorded_by else "-"),
        ])

    AuditLog.objects.create(
        actor=request.user,
        action="ADMIN_EXPORT_EXPENSES_CSV",
        target_model="FleetExpense",
        ip_address=_get_client_ip(request),
    )
    return response


# --- Módulo de Solicitação e Votação de Novos Pontos ---

def stop_suggestions(request):
    if not request.user.is_authenticated:
        return redirect("dashboard")

    all_routes = Route.objects.filter(is_active=True)
    allowed_routes = [r for r in all_routes if request.user.has_route_access(r.ad_group_id)]

    suggestions_qs = (
        StopSuggestion.objects.select_related("route", "suggested_by")
        .prefetch_related("voters")
        .annotate(votes_count=Count("voters"))
        .order_by("-votes_count", "-created_at")
    )

    if request.user.role != User.Role.ADMIN:
        allowed_ids = [r.id for r in allowed_routes]
        suggestions_qs = suggestions_qs.filter(route_id__in=allowed_ids)

    suggestions_list = []
    for s in suggestions_qs:
        suggestions_list.append({
            "obj": s,
            "has_voted": s.voters.filter(id=request.user.id).exists(),
        })

    return render(request, "stop_suggestions.html", {
        "suggestions": suggestions_list,
        "routes": allowed_routes,
    })


@require_POST
def action_create_suggestion(request):
    route = get_object_or_404(Route, id=request.POST.get("route_id"), is_active=True)
    if not request.user.has_route_access(route.ad_group_id):
        messages.error(request, "Você não tem acesso a esta rota para sugerir pontos.")
        return redirect("stop_suggestions")

    stop_name = request.POST.get("stop_name", "").strip()
    neighborhood = request.POST.get("neighborhood", "").strip()
    if not stop_name or not neighborhood:
        messages.error(request, "Preencha o nome do ponto e o bairro/referência.")
        return redirect("stop_suggestions")

    suggestion = StopSuggestion.objects.create(
        route=route,
        suggested_by=request.user,
        stop_name=stop_name,
        neighborhood=neighborhood,
    )
    suggestion.voters.add(request.user)

    AuditLog.objects.create(
        actor=request.user,
        action="STOP_SUGGESTION_CREATED",
        target_model="StopSuggestion",
        target_id=str(suggestion.id),
        details={"route": route.name, "stop_name": stop_name},
        ip_address=_get_client_ip(request),
    )
    messages.success(request, "Sugestão enviada! Agora os colegas já podem votar nela.")
    return redirect("stop_suggestions")


@require_POST
def action_vote_suggestion(request, suggestion_id):
    suggestion = get_object_or_404(StopSuggestion, id=suggestion_id)
    if suggestion.status in [StopSuggestion.Status.APPROVED, StopSuggestion.Status.REJECTED]:
        messages.warning(request, "Esta sugestão já foi encerrada.")
        return redirect("stop_suggestions")

    if suggestion.voters.filter(id=request.user.id).exists():
        suggestion.voters.remove(request.user)
        messages.info(request, "Seu voto foi removido.")
    else:
        suggestion.voters.add(request.user)
        messages.success(request, "Voto registrado!")

    return redirect("stop_suggestions")


@require_POST
def action_review_suggestion(request, suggestion_id):
    if request.user.role != User.Role.ADMIN:
        messages.error(request, "Apenas administradores podem avaliar sugestões de pontos.")
        return redirect("stop_suggestions")

    suggestion = get_object_or_404(StopSuggestion, id=suggestion_id)
    new_status = request.POST.get("status")
    admin_response = request.POST.get("admin_response", "").strip()
    new_stop_name = request.POST.get("new_stop_name", "").strip()
    new_neighborhood = request.POST.get("new_neighborhood", "").strip()

    if new_status not in StopSuggestion.Status.values:
        messages.error(request, "Status inválido.")
        return redirect("stop_suggestions")

    was_approved = suggestion.status == StopSuggestion.Status.APPROVED
    suggestion.status = new_status
    suggestion.admin_response = admin_response

    if new_status in [StopSuggestion.Status.COUNTERPROPOSAL, StopSuggestion.Status.APPROVED]:
        if new_stop_name:
            suggestion.stop_name = new_stop_name
        if new_neighborhood:
            suggestion.neighborhood = new_neighborhood

    suggestion.save(update_fields=["status", "admin_response", "stop_name", "neighborhood"])

    if new_status == StopSuggestion.Status.APPROVED and not was_approved:
        last_order = suggestion.route.stops.aggregate(max_order=Max("order"))["max_order"] or 0
        RouteStop.objects.create(
            route=suggestion.route,
            name=suggestion.stop_name,
            address=suggestion.neighborhood,
            order=last_order + 1,
            offset_minutes=0,
        )
        messages.success(request, f"Ponto '{suggestion.stop_name}' aprovado e adicionado à rota {suggestion.route.name}!")
    else:
        messages.info(request, f"Sugestão atualizada para: {suggestion.get_status_display()}")

    AuditLog.objects.create(
        actor=request.user,
        action="STOP_SUGGESTION_REVIEWED",
        target_model="StopSuggestion",
        target_id=str(suggestion.id),
        details={
            "status": new_status,
            "stop_name": suggestion.stop_name,
            "neighborhood": suggestion.neighborhood,
            "response": admin_response,
        },
        ip_address=_get_client_ip(request),
    )
    return redirect("stop_suggestions")


# --- Módulo de Prévia Semanal + Carro Extra / Uber ---

def weekly_preview(request):
    if not request.user.is_authenticated:
        return redirect("dashboard")

    today = timezone.localdate()
    next_days = [today + timedelta(days=i) for i in range(5)]

    all_routes = Route.objects.filter(is_active=True)
    allowed_routes = [r for r in all_routes if request.user.has_route_access(r.ad_group_id)]
    allowed_route_ids = [r.id for r in allowed_routes]

    # Intenções já marcadas pelo usuário logado
    my_intents = set(
        WeeklyIntent.objects.filter(user=request.user, date__in=next_days).values_list("route_id", "date")
    )

    # Demanda total por (rota, data)
    demand_qs = (
        WeeklyIntent.objects.filter(date__in=next_days, route_id__in=allowed_route_ids)
        .values("route_id", "date")
        .annotate(total=Count("id"))
    )
    demand_map = {(d["route_id"], d["date"]): d["total"] for d in demand_qs}

    # Capacidade padrão da van em cada rota (pega do primeiro template ativo)
    capacity_map = {}
    for tmpl in ScheduleTemplate.objects.filter(is_active=True).select_related("vehicle"):
        if tmpl.route_id not in capacity_map:
            capacity_map[tmpl.route_id] = tmpl.vehicle.capacity

    routes_grid = []
    for route in allowed_routes:
        cap = capacity_map.get(route.id, 15)
        days_info = []
        for d in next_days:
            total = demand_map.get((route.id, d), 0)
            days_info.append({
                "date": d,
                "date_str": d.isoformat(),
                "marked": (route.id, d) in my_intents,
                "total": total,
                "capacity": cap,
                "over_capacity": total > cap,
            })
        routes_grid.append({"route": route, "capacity": cap, "days": days_info})

    extra_rides = ExtraRide.objects.filter(
        date__gte=today, route_id__in=allowed_route_ids
    ).select_related("route", "created_by")

    return render(request, "weekly_preview.html", {
        "next_days": next_days,
        "routes_grid": routes_grid,
        "routes": allowed_routes,
        "extra_rides": extra_rides,
        "trip_types": ScheduleTemplate.TripType.choices,
    })


@require_POST
def action_toggle_intent(request):
    route = get_object_or_404(Route, id=request.POST.get("route_id"), is_active=True)
    if not request.user.has_route_access(route.ad_group_id):
        messages.error(request, "Você não tem acesso a esta rota.")
        return redirect("weekly_preview")

    try:
        target_date = date.fromisoformat(request.POST.get("date", ""))
    except ValueError:
        messages.error(request, "Data inválida.")
        return redirect("weekly_preview")

    existing = WeeklyIntent.objects.filter(user=request.user, route=route, date=target_date).first()
    if existing:
        existing.delete()
        messages.info(request, f"Intenção removida para {target_date:%d/%m}.")
    else:
        WeeklyIntent.objects.create(user=request.user, route=route, date=target_date)
        messages.success(request, f"Presença prevista marcada para {target_date:%d/%m}!")

    return redirect("weekly_preview")


@require_POST
def action_create_extra_ride(request):
    if request.user.role != User.Role.ADMIN:
        messages.error(request, "Apenas administradores podem alocar Carro Extra / Uber.")
        return redirect("weekly_preview")

    route = get_object_or_404(Route, id=request.POST.get("route_id"), is_active=True)
    try:
        target_date = date.fromisoformat(request.POST.get("date", ""))
    except ValueError:
        messages.error(request, "Informe uma data válida.")
        return redirect("weekly_preview")

    provider = request.POST.get("provider", "").strip()
    instructions = request.POST.get("instructions", "").strip()
    trip_type = request.POST.get("trip_type", "IDA")

    if not provider or not instructions:
        messages.error(request, "Preencha o tipo (Uber/Carro Extra) e as instruções para os passageiros.")
        return redirect("weekly_preview")

    ride = ExtraRide.objects.create(
        date=target_date,
        route=route,
        trip_type=trip_type,
        provider=provider,
        instructions=instructions,
        created_by=request.user,
    )
    AuditLog.objects.create(
        actor=request.user,
        action="EXTRA_RIDE_CREATED",
        target_model="ExtraRide",
        target_id=str(ride.id),
        details={"route": route.name, "date": str(target_date), "provider": provider},
        ip_address=_get_client_ip(request),
    )
    messages.success(request, "Aviso de Carro Extra / Uber publicado para a rota!")
    return redirect("weekly_preview")


@require_POST
def action_delete_extra_ride(request, ride_id):
    if request.user.role != User.Role.ADMIN:
        messages.error(request, "Apenas administradores podem remover avisos de Carro Extra.")
        return redirect("weekly_preview")

    ride = get_object_or_404(ExtraRide, id=ride_id)
    ride.delete()
    messages.info(request, "Aviso de Carro Extra removido.")
    return redirect("weekly_preview")