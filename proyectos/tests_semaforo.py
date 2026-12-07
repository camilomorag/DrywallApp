from decimal import Decimal

from django.test import SimpleTestCase

from .semaforo import (AMARILLO, ROJO, VERDE, calcular_estado, comparar,
                       comparar_material, peor_estado)


class CalcularEstadoTests(SimpleTestCase):
    def test_casos(self):
        casos = [
            # real, presupuestado, umbral, esperado
            (0, 100, 90, VERDE),
            (50, 100, 90, VERDE),
            ("89.99", 100, 90, VERDE),
            (90, 100, 90, AMARILLO),      # borde del umbral: amarillo
            (95, 100, 90, AMARILLO),
            (100, 100, 90, AMARILLO),     # borde del 100%: amarillo, no rojo
            ("100.01", 100, 90, ROJO),
            (110, 100, 90, ROJO),         # ejemplo de la propuesta: 110 h sobre 100
            (79, 100, 80, VERDE),         # umbral personalizado
            (80, 100, 80, AMARILLO),
            (100, 100, 100, AMARILLO),    # umbral 100: sin zona preventiva intermedia
            (0, 0, 90, VERDE),            # presupuesto cero
            (5, 0, 90, ROJO),
            (Decimal("99999.99"), Decimal("100000"), 90, AMARILLO),  # dinero
            (100001, 100000, 90, ROJO),
        ]
        for real, presupuestado, umbral, esperado in casos:
            with self.subTest(real=real, presupuestado=presupuestado, umbral=umbral):
                self.assertEqual(calcular_estado(real, presupuestado, umbral), esperado)

    def test_umbral_por_defecto_es_90(self):
        self.assertEqual(calcular_estado(90, 100), AMARILLO)
        self.assertEqual(calcular_estado(89, 100), VERDE)

    def test_acepta_floats_sin_errores_de_redondeo(self):
        self.assertEqual(calcular_estado(0.1 + 0.2, 0.3), AMARILLO)  # 0.30000000000000004 != 0.3 en float
        self.assertEqual(calcular_estado(90.0, 100.0), AMARILLO)

    def test_entradas_invalidas(self):
        invalidos = [(-1, 100, 90), (1, -100, 90), (None, 100, 90), (1, None, 90),
                     ("abc", 100, 90), (float("nan"), 100, 90), (float("inf"), 100, 90),
                     (True, 100, 90), (1, 100, 0), (1, 100, -5), (1, 100, 101)]
        for args in invalidos:
            with self.subTest(args=args), self.assertRaises(ValueError):
                calcular_estado(*args)


class CompararTests(SimpleTestCase):
    def test_horas_excedidas(self):
        r = comparar(110, 100)
        self.assertEqual(r["diferencia"], Decimal("10"))
        self.assertEqual(r["porcentaje"], Decimal("110.00"))
        self.assertEqual(r["estado"], ROJO)
        self.assertEqual(r["real"], Decimal("110"))
        self.assertEqual(r["presupuestado"], Decimal("100"))

    def test_con_margen(self):
        r = comparar(40, 100)
        self.assertEqual(r["diferencia"], Decimal("-60"))
        self.assertEqual(r["porcentaje"], Decimal("40.00"))
        self.assertEqual(r["estado"], VERDE)

    def test_porcentaje_redondeado(self):
        self.assertEqual(comparar(1, 3)["porcentaje"], Decimal("33.33"))
        self.assertEqual(comparar(2, 3)["porcentaje"], Decimal("66.67"))

    def test_presupuesto_cero(self):
        r = comparar(0, 0)
        self.assertIsNone(r["porcentaje"])
        self.assertEqual(r["estado"], VERDE)
        self.assertEqual(comparar(3, 0)["estado"], ROJO)


class CompararMaterialTests(SimpleTestCase):
    def test_excedente_laminas(self):
        r = comparar_material(120, 100)   # ejemplo de la propuesta
        self.assertEqual(r["excedente"], Decimal("20"))
        self.assertEqual(r["faltante"], Decimal("0"))
        self.assertEqual(r["estado"], ROJO)

    def test_faltante(self):
        r = comparar_material(60, 100)
        self.assertEqual(r["faltante"], Decimal("40"))
        self.assertEqual(r["excedente"], Decimal("0"))
        self.assertEqual(r["estado"], VERDE)

    def test_exacto(self):
        r = comparar_material(100, 100)
        self.assertEqual((r["faltante"], r["excedente"]), (Decimal("0"), Decimal("0")))
        self.assertEqual(r["estado"], AMARILLO)

    def test_incluye_campos_de_comparar(self):
        self.assertTrue({"real", "presupuestado", "diferencia", "porcentaje", "estado"} <= set(comparar_material(1, 2)))


class PeorEstadoTests(SimpleTestCase):
    def test_orden(self):
        self.assertEqual(peor_estado([VERDE, VERDE]), VERDE)
        self.assertEqual(peor_estado([VERDE, AMARILLO]), AMARILLO)
        self.assertEqual(peor_estado([AMARILLO, ROJO, VERDE]), ROJO)

    def test_vacio_y_invalido(self):
        self.assertEqual(peor_estado([]), VERDE)
        with self.assertRaises(ValueError):
            peor_estado(["azul"])