from django.contrib import admin

from .models import Factura, FacturaItem, Proveedor


class FacturaItemInline(admin.TabularInline):
    model = FacturaItem
    extra = 0
    readonly_fields = ("total",)


@admin.register(Proveedor)
class ProveedorAdmin(admin.ModelAdmin):
    list_display = ("nombre", "documento", "telefono", "activo")
    search_fields = ("nombre", "documento")


@admin.register(Factura)
class FacturaAdmin(admin.ModelAdmin):
    list_display = ("numero", "proveedor", "proyecto", "fecha", "total")
    list_filter = ("proyecto", "proveedor")
    inlines = [FacturaItemInline]
    readonly_fields = ("total",)
