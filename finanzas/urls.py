from django.urls import path

from . import views

app_name = "finanzas"

urlpatterns = [
    path("", views.factura_lista, name="factura_lista"),
    path("facturas/nueva/", views.factura_crear, name="factura_crear"),
    path("facturas/<int:pk>/", views.factura_detalle, name="factura_detalle"),
    path("facturas/<int:pk>/editar/", views.factura_editar, name="factura_editar"),
    path("facturas/<int:pk>/eliminar/", views.factura_eliminar, name="factura_eliminar"),
    path("proveedores/", views.proveedor_lista, name="proveedor_lista"),
    path("proveedores/nuevo/", views.proveedor_crear, name="proveedor_crear"),
    path("proveedores/<int:pk>/editar/", views.proveedor_editar, name="proveedor_editar"),
    path("proveedores/<int:pk>/activar/", views.proveedor_toggle, name="proveedor_toggle"),
    path("comparacion/", views.comparacion_precios, name="comparacion_precios"),
]
