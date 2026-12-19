from django.urls import path

from . import views

app_name = "proyectos"

urlpatterns = [
    path("", views.proyecto_lista, name="lista"),
    path("nuevo/", views.proyecto_crear, name="crear"),
    path("<int:pk>/", views.proyecto_detalle, name="detalle"),
    path("<int:pk>/editar/", views.proyecto_editar, name="editar"),
    path(
        "<int:pk>/supervisores/asignar/",
        views.asignar_supervisor,
        name="asignar_supervisor",
    ),
    path(
        "<int:pk>/supervisores/<int:asignacion_id>/quitar/",
        views.quitar_supervisor,
        name="quitar_supervisor",
    ),
    path(
        "<int:pk>/presupuesto/importar/",
        views.importar_presupuesto,
        name="importar_presupuesto",
    ),
    path(
        "<int:pk>/presupuesto/confirmar/",
        views.confirmar_importacion_presupuesto,
        name="confirmar_importacion_presupuesto",
    ),
    path(
        "<int:pk>/presupuesto/material/nuevo/",
        views.material_crear,
        name="material_crear",
    ),
    path(
        "<int:pk>/presupuesto/material/<int:material_id>/editar/",
        views.material_editar,
        name="material_editar",
    ),
    path(
        "<int:pk>/presupuesto/material/<int:material_id>/eliminar/",
        views.material_eliminar,
        name="material_eliminar",
    ),
    path(
        "<int:pk>/historial/subir/",
        views.plano_subir,
        name="plano_subir",
    ),
    path(
        "<int:pk>/historial/<int:version_id>/archivo/",
        views.plano_archivo,
        name="plano_archivo",
    ),
]
