from django.contrib import admin
from vans.models import (
    Booking, DailyTrip, ExtraRide, FleetExpense, QuickMessage,
    Route, RouteStop, ScheduleTemplate, StopSuggestion,
    TripUpdate, UserDefaultSchedule, Vehicle, WeeklyIntent
)


class RouteStopInline(admin.TabularInline):
    model = RouteStop
    extra = 1
    ordering = ("order",)


@admin.register(Route)
class RouteAdmin(admin.ModelAdmin):
    list_display = ("name", "ad_group_id", "default_policy", "is_active")
    list_filter = ("default_policy", "is_active")
    inlines = [RouteStopInline]


@admin.register(Vehicle)
class VehicleAdmin(admin.ModelAdmin):
    list_display = ("name", "plate", "capacity", "is_active")
    list_filter = ("is_active",)


@admin.register(ScheduleTemplate)
class ScheduleTemplateAdmin(admin.ModelAdmin):
    list_display = ("route", "trip_type", "departure_time", "vehicle", "driver", "allow_driver_unlock", "is_active")
    list_filter = ("route", "trip_type", "is_active")


@admin.register(DailyTrip)
class DailyTripAdmin(admin.ModelAdmin):
    list_display = ("date", "departure_time", "route", "trip_type", "vehicle", "driver", "status")
    list_filter = ("date", "status", "route")


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ("trip", "user", "boarding_stop", "status", "created_at")
    list_filter = ("status", "trip__date", "trip__route")


@admin.register(FleetExpense)
class FleetExpenseAdmin(admin.ModelAdmin):
    list_display = ("date", "category", "vehicle", "amount", "recorded_by")
    list_filter = ("category", "date", "vehicle")


@admin.register(StopSuggestion)
class StopSuggestionAdmin(admin.ModelAdmin):
    list_display = ("stop_name", "route", "neighborhood", "status", "suggested_by", "created_at")
    list_filter = ("status", "route")


@admin.register(WeeklyIntent)
class WeeklyIntentAdmin(admin.ModelAdmin):
    list_display = ("date", "route", "user")
    list_filter = ("date", "route")


@admin.register(ExtraRide)
class ExtraRideAdmin(admin.ModelAdmin):
    list_display = ("date", "route", "trip_type", "provider", "created_by")
    list_filter = ("date", "route")


admin.site.register(QuickMessage)
admin.site.register(TripUpdate)
admin.site.register(UserDefaultSchedule)