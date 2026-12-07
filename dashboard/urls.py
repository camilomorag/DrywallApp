from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.home, name="home"),
    path("proyectos/<int:pk>/", views.detalle, name="detalle"),
]