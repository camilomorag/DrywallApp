from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from cuentas.models import Usuario
from cuentas.permisos import aplicar_permisos_por_defecto
from finanzas.models import Factura, PagoManoObra, Proveedor
from proyectos.models import PresupuestoMaterial, Proyecto

# Requiere locale/en/LC_MESSAGES/django.mo compilado (python manage.py compilemessages).


class FinanzasIdiomaTests(TestCase):
    def setUp(self):
        self.admin = Usuario.objects.create_user("adm", password="x", rol_id="ADMINISTRADOR")
        aplicar_permisos_por_defecto(self.admin)
        self.proyecto = Proyecto.objects.create(nombre="Torre A")
        PresupuestoMaterial.objects.create(
            proyecto=self.proyecto, codigo="L1", descripcion="Lámina 1/2", unidad="u",
            cantidad_presupuestada=Decimal("100"), costo_unitario=Decimal("10.00"))
        self.prov = Proveedor.objects.create(nombre="Ferretería Sol")
        self.factura = Factura.objects.create(proyecto=self.proyecto, proveedor=self.prov, numero="F-1")
        self.pago = PagoManoObra.objects.create(proyecto=self.proyecto, monto=Decimal("50.00"))
        self.client.force_login(self.admin)
        self.client.post(reverse("set_language"), {"language": "en", "next": "/"})

    def test_listas_en_ingles(self):
        r = self.client.get(reverse("finanzas:factura_lista"))
        self.assertContains(r, "New invoice")
        self.assertContains(r, "Total of filtered invoices")
        self.assertContains(r, "Ferretería Sol")  # contenido del usuario intacto
        r = self.client.get(reverse("finanzas:proveedor_lista"))
        self.assertContains(r, "Tax ID / document")
        self.assertContains(r, "Phone")

    def test_formulario_de_factura_en_ingles(self):
        r = self.client.get(reverse("finanzas:factura_crear") + f"?proyecto={self.proyecto.pk}")
        self.assertContains(r, "Invoice items")
        self.assertContains(r, "— Choose a supplier —")
        self.assertContains(r, "— outside budget —")
        self.assertContains(r, "Invoice number")
        self.assertContains(r, "PDF, JPG or PNG, 10 MB maximum. Optional.")

    def test_detalle_y_confirmacion_en_ingles(self):
        r = self.client.get(reverse("finanzas:factura_detalle", args=[self.factura.pk]))
        self.assertContains(r, "Invoice F-1")
        self.assertContains(r, "Delete this invoice and its items? This action cannot be undone.")

    def test_costos_en_ingles(self):
        r = self.client.get(reverse("finanzas:costos_proyecto", args=[self.proyecto.pk]))
        self.assertContains(r, "Project costs · Torre A")
        self.assertContains(r, "Labor payments")
        self.assertContains(r, "Alert threshold:")
        self.assertContains(r, " %.")  # el % literal de blocktrans (%%) se muestra bien
        self.assertNotContains(r, "%%")
        self.assertContains(r, "Delete this payment of 50")

    def test_comparacion_en_ingles(self):
        r = self.client.get(reverse("finanzas:comparacion_precios") + f"?proyecto={self.proyecto.pk}")
        self.assertContains(r, "Actual vs. budgeted price · Torre A")
        self.assertContains(r, "Cost overrun")
        self.assertContains(r, "No invoices yet")

    def test_mensajes_en_ingles(self):
        r = self.client.post(reverse("finanzas:proveedor_toggle", args=[self.prov.pk]), follow=True)
        self.assertContains(r, "Ferretería Sol deactivated.")
        r = self.client.post(reverse("finanzas:pago_eliminar", args=[self.pago.pk]), follow=True)
        self.assertContains(r, "Payment deleted.")
        r = self.client.post(reverse("finanzas:proveedor_crear"), {"nombre": "ferretería sol"})
        self.assertContains(r, "A supplier with that name already exists.")
