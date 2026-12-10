from django.urls import path

from . import views

app_name = "operaciones"

urlpatterns = [
    # Materiales (T7)
    path("proyectos/<int:pk>/materiales/",
         views.materiales_proyecto, name="materiales_proyecto"),
    path("materiales/nueva/", views.recepcion_crear, name="recepcion_crear"),
    path("materiales/<int:pk>/editar/",
         views.recepcion_editar, name="recepcion_editar"),
    path("materiales/<int:pk>/anular/",
         views.recepcion_anular, name="recepcion_anular"),

    # Asistencia y horas (T6)
    path("proyectos/<int:pk>/asistencia/",
         views.asistencia_proyecto, name="asistencia_proyecto"),
    path(
        "proyectos/<int:pk>/asistencia/entrada/<int:trabajador_id>/",
        views.asistencia_entrada,
        name="asistencia_entrada",
    ),
    path("asistencia/<int:pk>/salida/",
         views.asistencia_salida, name="asistencia_salida"),
    path("asistencia/<int:pk>/editar/",
         views.asistencia_editar, name="asistencia_editar"),
    path("asistencia/<int:pk>/eliminar/",
         views.asistencia_eliminar, name="asistencia_eliminar"),

    # CRUD de trabajadores (T6)
    path("trabajadores/", views.trabajadores_lista, name="trabajadores_lista"),
    path("trabajadores/nuevo/", views.trabajador_crear, name="trabajador_crear"),
    path("trabajadores/<int:pk>/editar/",
         views.trabajador_editar, name="trabajador_editar"),
    path("trabajadores/<int:pk>/toggle/",
         views.trabajador_toggle_activo, name="trabajador_toggle"),
]
