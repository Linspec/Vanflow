import os
import django
from datetime import time, timedelta
from decimal import Decimal

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.utils import timezone
from core.models import User
from vans.models import (
    Booking, DailyTrip, FleetExpense, QuickMessage,
    Route, RouteStop, ScheduleTemplate, UserDefaultSchedule, Vehicle
)


def run():
    print("Populando banco de dados para a demo...")

    # 1. Usuários da Demo (Passageiro Pioneiro, Colegas, Motorista e Admin)
    admin, _ = User.objects.get_or_create(
        username="admin_demo",
        defaults={
            "first_name": "Gestor", "last_name": "Logística",
            "role": User.Role.ADMIN, "is_staff": True, "is_superuser": True,
            "ad_groups": ["SG_VAN_NITEROI", "SG_VAN_ALMOCO"],
        },
    )
    admin.set_password("Demo@1234")
    admin.save()

    driver, _ = User.objects.get_or_create(
        username="motorista_demo",
        defaults={
            "first_name": "Carlos", "last_name": "Piloto",
            "role": User.Role.DRIVER,
        },
    )
    driver.set_password("Demo@1234")
    driver.save()

    passenger, _ = User.objects.get_or_create(
        username="passageiro_demo",
        defaults={
            "first_name": "Nathan", "last_name": "Lins",
            "role": User.Role.PASSENGER, "is_pioneer": True,
            "ad_groups": ["SG_VAN_NITEROI", "SG_VAN_ALMOCO"],
            "home_neighborhood": "Santa Rosa",
            "home_address": "Rua Exemplo, 100 - Santa Rosa, Niterói",
            "lgpd_consent_at": timezone.now(),
        },
    )
    passenger.set_password("Demo@1234")
    passenger.save()

    # Colegas pra aparecerem na lista de quem já reservou
    colleagues = [
        ("ana_silva", "Ana", "Silva", "Icaraí"),
        ("bruno_costa", "Bruno", "Costa", "Centro"),
        ("mariana_lima", "Mariana", "Lima", "Fonseca"),
    ]
    colleague_objs = []
    for uname, fname, lname, bairro in colleagues:
        u, _ = User.objects.get_or_create(
            username=uname,
            defaults={
                "first_name": fname, "last_name": lname,
                "role": User.Role.PASSENGER,
                "ad_groups": ["SG_VAN_NITEROI", "SG_VAN_ALMOCO"],
                "home_neighborhood": bairro,
            },
        )
        colleague_objs.append(u)

    # 2. Veículos
    van1, _ = Vehicle.objects.get_or_create(
        plate="KXY-4A21",
        defaults={"name": "Van 01 - Sprinter Executiva", "capacity": 15},
    )

    # 3. Rotas e Múltiplas Paradas
    rota_nit, _ = Route.objects.get_or_create(
        name="Niterói x Barra",
        defaults={"ad_group_id": "SG_VAN_NITEROI", "default_policy": "FLEXIBLE"},
    )
    stop1, _ = RouteStop.objects.get_or_create(route=rota_nit, order=1, defaults={"name": "Santa Rosa (Largo do Marrão)", "offset_minutes": 0})
    stop2, _ = RouteStop.objects.get_or_create(route=rota_nit, order=2, defaults={"name": "Icaraí (Praia)", "offset_minutes": 15})
    stop3, _ = RouteStop.objects.get_or_create(route=rota_nit, order=3, defaults={"name": "Centro (Terminal)", "offset_minutes": 25})

    rota_almoco, _ = Route.objects.get_or_create(
        name="Circular Almoço (Shopping)",
        defaults={"ad_group_id": "SG_VAN_ALMOCO", "default_policy": "FLEXIBLE"},
    )
    stop_almoco, _ = RouteStop.objects.get_or_create(route=rota_almoco, order=1, defaults={"name": "Portaria Principal", "offset_minutes": 0})

    # 4. Grade Padrão (Presets do Admin)
    t_ida, _ = ScheduleTemplate.objects.get_or_create(
        route=rota_nit, trip_type="IDA", departure_time=time(7, 0),
        defaults={"vehicle": van1, "driver": driver},
    )
    t_almoco_ida, _ = ScheduleTemplate.objects.get_or_create(
        route=rota_almoco, trip_type="ALMOCO_IDA", departure_time=time(12, 0),
        defaults={"vehicle": van1, "driver": driver},
    )
    t_volta, _ = ScheduleTemplate.objects.get_or_create(
        route=rota_nit, trip_type="VOLTA", departure_time=time(17, 15),
        defaults={"vehicle": van1, "driver": driver},
    )

    # 5. Padrão próprio do passageiro (pro botão de 1 clique)
    UserDefaultSchedule.objects.get_or_create(user=passenger, template=t_ida, defaults={"boarding_stop": stop1})
    UserDefaultSchedule.objects.get_or_create(user=passenger, template=t_volta, defaults={"boarding_stop": stop1})

    # 6. Viagens de Hoje
    today = timezone.localdate()
    now = timezone.now()
    for tmpl in [t_ida, t_almoco_ida, t_volta]:
        trip, _ = DailyTrip.objects.get_or_create(
            date=today, template=tmpl,
            defaults={
                "route": tmpl.route, "vehicle": tmpl.vehicle, "driver": tmpl.driver,
                "trip_type": tmpl.trip_type, "departure_time": tmpl.departure_time,
                "booking_opens_at": now - timedelta(hours=2),
                "booking_locks_at": now + timedelta(hours=6),
            },
        )
        # Coloca colegas na Ida e na Volta pra testar a lista visível
        if tmpl in [t_ida, t_volta]:
            for col in colleague_objs:
                Booking.objects.get_or_create(
                    trip=trip, user=col,
                    defaults={"boarding_stop": stop2 if col.username == "ana_silva" else stop1},
                )

    # 7. Mensagens Prontas do Motorista (1 toque)
    mensagens = [
        ("Trânsito intenso — atraso estimado de 10 min", "WARN"),
        ("Chegando no próximo ponto de embarque", "INFO"),
        ("Aguardando mais 5 minutos no ponto", "WARN"),
        ("Atraso acima de 15 min — aviso quando estiver perto", "ALERT"),
    ]
    for txt, sev in mensagens:
        QuickMessage.objects.get_or_create(text=txt, defaults={"severity": sev})

    # 8. Gastos de exemplo pro Painel do Admin
    FleetExpense.objects.get_or_create(
        date=today, vehicle=van1, category="FUEL", amount=Decimal("320.50"),
        defaults={"route": rota_nit, "recorded_by": driver, "liters": Decimal("52.00"), "odometer_km": 48200, "notes": "Abastecimento Posto Shell"},
    )
    FleetExpense.objects.get_or_create(
        date=today, vehicle=van1, category="TOLL", amount=Decimal("12.40"),
        defaults={"route": rota_nit, "recorded_by": driver, "notes": "Ponte Rio-Niterói"},
    )

    print("Pronto! Banco populado com sucesso.")


if __name__ == "__main__":
    run()