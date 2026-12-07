"""Cálculos de facturas de materiales (T8). Sin vistas ni formularios.

`finanzas/services.py` (contrato de T0 / T9) se apoya en `gasto_materiales`.
"""
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Sum

from proyectos.models import PresupuestoMaterial
from proyectos.semaforo import comparar

from .models import CENTAVOS, FacturaItem

CERO = Decimal("0")


def _centavos(valor):
    """Redondea a 2 decimales (SQLite devuelve las sumas con 12)."""
    return (valor or CERO).quantize(CENTAVOS, rounding=ROUND_HALF_UP)


def gasto_materiales(proyecto):
    """Suma de todos los ítems de las facturas del proyecto."""
    total = FacturaItem.objects.filter(factura__proyecto=proyecto).aggregate(t=Sum("total"))["t"]
    return _centavos(total)


def comparar_item(precio, material, umbral):
    """Precio unitario facturado de un ítem frente al costo unitario presupuestado."""
    return comparar(precio, material.costo_unitario, umbral)


def comparar_precios(proyecto):
    """Precio real (promedio ponderado de facturas) vs. costo unitario presupuestado.

    Devuelve {'filas': [...], 'fuera_presupuesto': Decimal, 'gasto_materiales': Decimal,
    'presupuesto_materiales': Decimal}. Cada fila:
        material, cantidad_facturada, gasto, precio_real (None si no hay facturas),
        costo_presupuestado, diferencia, porcentaje, estado, sobrecosto
    `sobrecosto` = (precio_real - presupuestado) * cantidad facturada; positivo = se pagó de más.
    """
    umbral = proyecto.umbral_alerta
    materiales = PresupuestoMaterial.objects.filter(proyecto=proyecto).annotate(
        cant_facturada=Sum("facturas_items__cantidad"),
        gasto=Sum("facturas_items__total"),
    )
    filas = []
    presupuesto_total = CERO
    for m in materiales:
        presupuesto_total += m.cantidad_presupuestada * m.costo_unitario
        fila = {
            "material": m,
            "cantidad_facturada": _centavos(m.cant_facturada),
            "gasto": _centavos(m.gasto),
            "costo_presupuestado": m.costo_unitario,
            "precio_real": None, "diferencia": None, "porcentaje": None,
            "estado": None, "sobrecosto": None,
        }
        if m.cant_facturada:
            precio_real = (m.gasto / m.cant_facturada).quantize(CENTAVOS, rounding=ROUND_HALF_UP)
            datos = comparar(precio_real, m.costo_unitario, umbral)
            fila.update(
                precio_real=precio_real, diferencia=datos["diferencia"],
                porcentaje=datos["porcentaje"], estado=datos["estado"],
                sobrecosto=(datos["diferencia"] * m.cant_facturada).quantize(CENTAVOS, rounding=ROUND_HALF_UP),
            )
        filas.append(fila)

    fuera = FacturaItem.objects.filter(factura__proyecto=proyecto, material__isnull=True).aggregate(t=Sum("total"))["t"]
    return {
        "filas": filas,
        "fuera_presupuesto": _centavos(fuera),
        "gasto_materiales": gasto_materiales(proyecto),
        "presupuesto_materiales": presupuesto_total.quantize(CENTAVOS, rounding=ROUND_HALF_UP),
    }
