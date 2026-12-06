"""Contrato de T0 para otras apps (dashboard, alertas). Firma fija: no cambiarla.

T8 deja `materiales` real. T9 completa `mano_obra` (suma de PagoManoObra).
"""
from decimal import Decimal

from .facturacion import gasto_materiales


def gasto_real(proyecto):
    materiales = gasto_materiales(proyecto)
    mano_obra = Decimal("0")  # TODO T9: sumar PagoManoObra del proyecto
    return {"materiales": materiales, "mano_obra": mano_obra, "total": materiales + mano_obra}
