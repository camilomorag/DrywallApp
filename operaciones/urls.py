from django.urls import path

from . import views

app_name = "operaciones"

urlpatterns = [
    path("proyectos/<int:pk>/materiales/", views.materiales_proyecto, name="materiales_proyecto"),
    path("materiales/nueva/", views.recepcion_crear, name="recepcion_crear"),
    path("materiales/<int:pk>/editar/", views.recepcion_editar, name="recepcion_editar"),
    path("materiales/<int:pk>/anular/", views.recepcion_anular, name="recepcion_anular"),
]