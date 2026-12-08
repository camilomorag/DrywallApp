"""Contrato de T0 para otras apps (dashboard, alertas). La firma de gasto_real no cambia.

T8 deja `materiales` real. T9 completa `mano_obra` (suma de PagoManoObra).
"""
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Sum
from django.utils.translation import gettext as _

from proyectos.semaforo import comparar

from .facturacion import gasto_materiales
from .models import PagoManoObra, PresupuestoManoObra

CENTAVOS = Decimal("0.01")


def _q(valor):
    return Decimal(valor).quantize(CENTAVOS, rounding=ROUND_HALF_UP)


def gasto_mano_obra(proyecto):
    suma = PagoManoObra.objects.filter(proyecto=proyecto).aggregate(t=Sum("monto"))["t"] or Decimal("0")
    return _q(suma)


def gasto_real(proyecto):
    materiales = gasto_materiales(proyecto)
    mano_obra = gasto_mano_obra(proyecto)
    return {"materiales": materiales, "mano_obra": mano_obra, "total": materiales + mano_obra}


def presupuesto_materiales(proyecto):
    total = sum(
        (m.cantidad_presupuestada * m.costo_unitario for m in proyecto.materiales_presupuestados.all()),
        Decimal("0"),
    )
    return _q(total)


def presupuesto_mano_obra(proyecto):
    fila = PresupuestoManoObra.objects.filter(proyecto=proyecto).first()
    return _q(fila.monto) if fila else Decimal("0.00")


def resumen_costos(proyecto):
    """Presupuesto vs. gasto real por rubro y total, con semáforo (usa proyecto.umbral_alerta)."""
    gasto = gasto_real(proyecto)
    pres_mat = presupuesto_materiales(proyecto)
    pres_mo = presupuesto_mano_obra(proyecto)
    umbral = proyecto.umbral_alerta
    return {
        "rubros": [
            {"nombre": _("Materiales"), **comparar(gasto["materiales"], pres_mat, umbral)},
            {"nombre": _("Mano de obra"), **comparar(gasto["mano_obra"], pres_mo, umbral)},
        ],
        "total": comparar(gasto["total"], pres_mat + pres_mo, umbral),
        "presupuesto_materiales": pres_mat,
        "presupuesto_mano_obra": pres_mo,
    }