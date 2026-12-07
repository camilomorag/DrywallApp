from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from proyectos.models import PresupuestoMaterial, Proyecto

from .models import RecepcionItem, RecepcionMaterial
from .services import contraste_materiales, fuera_de_presupuesto, materiales_recibidos

D = Decimal
Usuario = get_user_model()


class ContrasteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.proyecto = Proyecto.objects.create(nombre="Torre A")
        cls.lamina = PresupuestoMaterial.objects.create(
            proyecto=cls.proyecto, codigo="L1", descripcion="Lámina 1/2", unidad="u",
            cantidad_presupuestada=D("100"), costo_unitario=D("10.00"))
        cls.usuario = Usuario.objects.create_user("u1", password="x", rol_id="ADMINISTRADOR")

    def recibir(self, items, fecha=date(2026, 12, 1)):
        r = RecepcionMaterial.objects.create(
            proyecto=self.proyecto, fecha=fecha, registrado_por=self.usuario)
        for material, descripcion, cantidad in items:
            RecepcionItem.objects.create(
                recepcion=r, material=material, descripcion=descripcion, cantidad=D(cantidad))
        return r

    def fila(self):
        return next(f for f in contraste_materiales(self.proyecto) if f["material"] == self.lamina)

    def test_excedente_120_sobre_100_es_rojo(self):
        self.recibir([(self.lamina, "", "120")])
        fila = self.fila()
        self.assertEqual(fila["excedente"], D("20"))
        self.assertEqual(fila["estado"], "rojo")

    def test_faltante(self):
        self.recibir([(self.lamina, "", "60")])
        fila = self.fila()
        self.assertEqual(fila["faltante"], D("40"))
        self.assertEqual(fila["excedente"], D("0"))

    def test_suma_de_varias_recepciones(self):
        self.recibir([(self.lamina, "", "30")])
        self.recibir([(self.lamina, "", "45.50")], fecha=date(2026, 12, 2))
        self.assertEqual(materiales_recibidos(self.proyecto), {self.lamina.pk: D("75.50")})

    def test_recepcion_anulada_no_cuenta(self):
        r = self.recibir([(self.lamina, "", "120")])
        self.recibir([(self.lamina, "", "10")])
        r.anular(self.usuario, "Error de digitación")
        r.refresh_from_db()
        self.assertTrue(r.anulada)
        self.assertEqual(r.anulada_por, self.usuario)
        self.assertEqual(materiales_recibidos(self.proyecto), {self.lamina.pk: D("10.00")})
        with self.assertRaises(ValueError):
            r.anular(self.usuario, "otra vez")

    def test_anular_exige_motivo(self):
        r = self.recibir([(self.lamina, "", "5")])
        with self.assertRaises(ValueError):
            r.anular(self.usuario, "   ")

    def test_item_libre_no_entra_al_contraste_pero_si_a_fuera_de_presupuesto(self):
        self.recibir([(None, "Pintura blanca", "3")])
        self.assertEqual(materiales_recibidos(self.proyecto), {})
        libres = list(fuera_de_presupuesto(self.proyecto))
        self.assertEqual([i.descripcion for i in libres], ["Pintura blanca"])