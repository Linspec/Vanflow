from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path

from vans import views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", views.dashboard, name="dashboard"),
    path("demo/switch/<str:username>/", views.demo_switch_role, name="demo_switch"),
    path("reserva/padrao/", views.action_confirm_default, name="confirm_default"),
    path("reserva/<uuid:trip_id>/", views.action_reserve, name="reserve"),
    path("cancelar/<uuid:booking_id>/", views.action_cancel, name="cancel"),
    path("checkin/<uuid:booking_id>/", views.action_checkin, name="checkin"),
    path("aviso/<uuid:trip_id>/", views.action_quick_message, name="quick_message"),
    path("trava/<uuid:trip_id>/", views.action_toggle_lock, name="toggle_lock"),
    path("gastos/novo/", views.action_add_expense, name="add_expense"),
    path("gastos/excluir/<uuid:expense_id>/", views.action_delete_expense, name="delete_expense"),
    path("relatorios/reservas.csv", views.export_bookings_csv, name="export_bookings_csv"),
    path("relatorios/gastos.csv", views.export_expenses_csv, name="export_expenses_csv"),
    # Novos pontos
    path("pontos/", views.stop_suggestions, name="stop_suggestions"),
    path("pontos/novo/", views.action_create_suggestion, name="create_suggestion"),
    path("pontos/votar/<uuid:suggestion_id>/", views.action_vote_suggestion, name="vote_suggestion"),
    path("pontos/avaliar/<uuid:suggestion_id>/", views.action_review_suggestion, name="review_suggestion"),
    # Prévia Semanal + Carro Extra / Uber
    path("previa/", views.weekly_preview, name="weekly_preview"),
    path("previa/marcar/", views.action_toggle_intent, name="toggle_intent"),
    path("previa/carro-extra/", views.action_create_extra_ride, name="create_extra_ride"),
    path("previa/carro-extra/excluir/<uuid:ride_id>/", views.action_delete_extra_ride, name="delete_extra_ride"),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)