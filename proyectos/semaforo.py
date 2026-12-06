"""Lógica del semáforo de presupuesto (sin base de datos).

Reglas (umbral = porcentaje preventivo, 90 por defecto):
    verde     real <  umbral% del presupuesto
    amarillo  umbral% <= real <= presupuesto      (llegar justo al 100% sigue siendo amarillo)
    rojo      real >  presupuesto

Bordes documentados:
    * real == umbral% exacto      -> amarillo
    * real == presupuesto exacto  -> amarillo (no se ha excedido todavía)
    * presupuesto == 0:  real == 0 -> verde;  real > 0 -> rojo (se gastó algo sin presupuesto)
    * valores negativos o no numéricos -> ValueError

Todo se calcula con Decimal para evitar errores de redondeo con dinero y horas.
"""
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

VERDE = "verde"
AMARILLO = "amarillo"
ROJO = "rojo"
UMBRAL_POR_DEFECTO = Decimal("90")

_GRAVEDAD = {VERDE: 0, AMARILLO: 1, ROJO: 2}
_CENTAVOS = Decimal("0.01")


def _dec(valor, nombre="valor"):
    if isinstance(valor, bool) or valor is None:
        raise ValueError(f"{nombre} no es numérico: {valor!r}")
    try:
        if isinstance(valor, float) and valor == valor and valor not in (float("inf"), float("-inf")):
            valor = round(valor, 9)  # absorbe el ruido binario de los float (0.1 + 0.2)
        numero = valor if isinstance(valor, Decimal) else Decimal(str(valor))
    except InvalidOperation:
        raise ValueError(f"{nombre} no es numérico: {valor!r}") from None
    if not numero.is_finite():
        raise ValueError(f"{nombre} no es un número finito: {valor!r}")
    return numero


def _validar(real, presupuestado, umbral):
    real = _dec(real, "real")
    presupuestado = _dec(presupuestado, "presupuestado")
    umbral = _dec(umbral, "umbral")
    if real < 0 or presupuestado < 0:
        raise ValueError("real y presupuestado no pueden ser negativos")
    if not (0 < umbral <= 100):
        raise ValueError("el umbral debe estar entre 0 (sin incluir) y 100")
    return real, presupuestado, umbral


def calcular_estado(real, presupuestado, umbral=UMBRAL_POR_DEFECTO):
    """Devuelve 'verde', 'amarillo' o 'rojo'."""
    real, presupuestado, umbral = _validar(real, presupuestado, umbral)
    if presupuestado == 0:
        return VERDE if real == 0 else ROJO
    if real > presupuestado:
        return ROJO
    if real >= presupuestado * umbral / 100:
        return AMARILLO
    return VERDE


def comparar(real, presupuestado, umbral=UMBRAL_POR_DEFECTO):
    """Resumen de un rubro (horas o dinero).

    diferencia = real - presupuestado  (positiva = se pasó, negativa = queda margen)
    porcentaje = real / presupuestado * 100 con 2 decimales; None si presupuestado es 0
    """
    real, presupuestado, umbral = _validar(real, presupuestado, umbral)
    porcentaje = None
    if presupuestado != 0:
        porcentaje = (real / presupuestado * 100).quantize(_CENTAVOS, rounding=ROUND_HALF_UP)
    return {
        "real": real,
        "presupuestado": presupuestado,
        "diferencia": real - presupuestado,
        "porcentaje": porcentaje,
        "estado": calcular_estado(real, presupuestado, umbral),
    }


def comparar_material(recibido, presupuestado, umbral=UMBRAL_POR_DEFECTO):
    """Como `comparar`, más `faltante` (lo que aún no llega) y `excedente` (lo que sobra).

    Ej.: 120 recibidas sobre 100 presupuestadas -> excedente 20, faltante 0, estado rojo.
    """
    datos = comparar(recibido, presupuestado, umbral)
    datos["faltante"] = max(datos["presupuestado"] - datos["real"], Decimal("0"))
    datos["excedente"] = max(datos["real"] - datos["presupuestado"], Decimal("0"))
    return datos


def peor_estado(estados):
    """El más grave de una lista de estados (rojo > amarillo > verde). Vacía -> verde.

    Sirve para el estado global de un proyecto a partir de horas, materiales y costos.
    """
    estados = list(estados)
    for e in estados:
        if e not in _GRAVEDAD:
            raise ValueError(f"estado desconocido: {e!r}")
    return max(estados, key=_GRAVEDAD.__getitem__, default=VERDE)