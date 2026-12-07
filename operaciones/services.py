from decimal import Decimal

from django.db.models import Sum

from proyectos.models import PresupuestoMaterial
from proyectos.semaforo import comparar_material

from .models import RecepcionItem, RecepcionMaterial

CERO = Decimal("0")
DOS = Decimal("0.01")


def _items_vigentes(proyecto):
    """Ítems de recepciones NO anuladas del proyecto."""
    return RecepcionItem.objects.filter(recepcion__proyecto=proyecto, recepcion__anulada=False)


def materiales_recibidos(proyecto):
    """{material_id: Decimal} con lo recibido por material del presupuesto.

    No cuenta recepciones anuladas ni ítems libres (sin material)."""
    filas = (
        _items_vigentes(proyecto)
        .filter(material__isnull=False)
        .values("material_id")
        .annotate(total=Sum("cantidad"))
    )
    return {f["material_id"]: Decimal(str(f["total"])).quantize(DOS) for f in filas}


def fuera_de_presupuesto(proyecto):
    """Ítems recibidos sin material del presupuesto (no anulados)."""
    return (
        _items_vigentes(proyecto)
        .filter(material__isnull=True)
        .select_related("recepcion")
        .order_by("-recepcion__fecha", "-id")
    )


def contraste_materiales(proyecto):
    """Una fila por material presupuestado: {"material": ..., **comparar_material(...)}."""
    recibidos = materiales_recibidos(proyecto)
    filas = []
    for material in PresupuestoMaterial.objects.filter(proyecto=proyecto).order_by("codigo", "id"):
        comp = comparar_material(
            recibidos.get(material.pk, CERO), material.cantidad_presupuestada, proyecto.umbral_alerta
        )
        filas.append({"material": material, **comp})
    return filas


def datos_panel(proyecto):
    """Todo lo que necesita el panel de materiales (página y pestaña del proyecto)."""
    return {
        "proyecto": proyecto,
        "contraste": contraste_materiales(proyecto),
        "fuera": fuera_de_presupuesto(proyecto),
        "recepciones": RecepcionMaterial.objects.filter(proyecto=proyecto)
        .select_related("registrado_por", "anulada_por")
        .prefetch_related("items__material"),
    }