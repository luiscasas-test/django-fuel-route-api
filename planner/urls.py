from django.urls import path
from .views import health_check, route_fuel_plan

urlpatterns = [
    path("health/", health_check, name="health-check"),
    path("route-fuel/", route_fuel_plan, name="route-fuel-plan"),
]
