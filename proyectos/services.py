"""Servicios del módulo de proyectos (contrato con dashboard y vistas de presupuesto)."""
from decimal import ROUND_HALF_UP, Decimal

from finanzas.models import PresupuestoManoObra

CENTAVOS = Decimal("0.01")


def _q(valor):
    return Decimal(valor).quantize(CENTAVOS, rounding=ROUND_HALF_UP)


def resumen_presupuesto(proyecto):
    """Devuelve el resumen consolidado del presupuesto aprobado del proyecto.

    Usado por dashboard.services.indicador_horas (clave `horas`) y por la pestaña
    de presupuesto del detalle de proyecto.
    """
    materiales_qs = proyecto.materiales_presupuestados.all()
    total_materiales = sum(
        (m.cantidad_presupuestada * m.costo_unitario for m in materiales_qs),
        Decimal("0"),
    )
    total_materiales = _q(total_materiales)

    mo = PresupuestoManoObra.objects.filter(proyecto=proyecto).first()
    costo_mano_obra = _q(mo.monto) if mo else Decimal("0.00")

    ultima_importacion = proyecto.importaciones_presupuesto.select_related(
        "usuario"
    ).first()

    return {
        "horas": proyecto.horas_presupuestadas,
        "materiales": total_materiales,
        "mano_obra": costo_mano_obra,
        "total": _q(total_materiales + costo_mano_obra),
        "cantidad_items": materiales_qs.count(),
        "ultima_importacion": ultima_importacion,
    }
