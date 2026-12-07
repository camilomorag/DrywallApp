from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from cuentas.models import PermisoModulo, Usuario
from cuentas.permisos import aplicar_permisos_por_defecto
from proyectos.models import AsignacionSupervisor, PresupuestoMaterial, Proyecto

from .models import Factura, FacturaItem, PagoManoObra, PresupuestoManoObra, Proveedor
from .services import gasto_real, resumen_costos


def crear_usuario(username, rol):
    usuario = Usuario.objects.create_user(username, password="clave-segura-123", rol_id=rol)
    aplicar_permisos_por_defecto(usuario)
    return usuario


class CostosBase(TestCase):
    """Presupuesto de ejemplo: 100.000 = 60.000 materiales + 40.000 mano de obra."""

    def setUp(self):
        self.proyecto = Proyecto.objects.create(nombre="Torre A")
        PresupuestoMaterial.objects.create(
            proyecto=self.proyecto, descripcion="Lámina",
            cantidad_presupuestada=Decimal("100"), costo_unitario=Decimal("600"),
        )
        PresupuestoManoObra.objects.create(proyecto=self.proyecto, monto=Decimal("40000"))
        self._n = 0

    def facturar(self, monto, proyecto=None):
        self._n += 1
        proveedor, _ = Proveedor.objects.get_or_create(nombre="Ferretería Sol")
        factura = Factura.objects.create(
            proyecto=proyecto or self.proyecto, proveedor=proveedor, numero=f"F-{self._n}"
        )
        FacturaItem.objects.create(
            factura=factura, descripcion="Lámina", cantidad=Decimal("1"), precio_unitario=Decimal(monto)
        )
        factura.recalcular_total()

    def pagar(self, monto, proyecto=None):
        PagoManoObra.objects.create(proyecto=proyecto or self.proyecto, monto=Decimal(monto))


class CalculoTests(CostosBase):
    def test_sin_facturas_ni_pagos_vale_cero(self):
        g = gasto_real(self.proyecto)
        self.assertEqual((g["materiales"], g["mano_obra"], g["total"]), (0, 0, 0))

    def test_valores_conocidos(self):
        self.facturar(30000)
        self.pagar(45000)
        g = gasto_real(self.proyecto)
        self.assertEqual(g["materiales"], Decimal("30000"))
        self.assertEqual(g["mano_obra"], Decimal("45000"))
        self.assertEqual(g["total"], Decimal("75000"))
        r = resumen_costos(self.proyecto)
        self.assertEqual(r["total"]["presupuestado"], Decimal("100000"))
        self.assertEqual(r["total"]["diferencia"], Decimal("-25000"))
        self.assertEqual(r["total"]["porcentaje"], Decimal("75.00"))
        self.assertEqual(r["total"]["estado"], "verde")

    def test_semaforo_por_rubro(self):
        self.facturar(30000)   # 50 % de 60.000 -> verde
        self.pagar(45000)      # 112,5 % de 40.000 -> rojo
        materiales, mano_obra = resumen_costos(self.proyecto)["rubros"]
        self.assertEqual(materiales["estado"], "verde")
        self.assertEqual(mano_obra["estado"], "rojo")

    def test_suma_varias_facturas_y_pagos(self):
        self.facturar(10000)
        self.facturar(5000)
        self.pagar(1000)
        self.pagar(2500)
        g = gasto_real(self.proyecto)
        self.assertEqual((g["materiales"], g["mano_obra"], g["total"]),
                         (Decimal("15000"), Decimal("3500"), Decimal("18500")))

    def test_no_mezcla_proyectos(self):
        otro = Proyecto.objects.create(nombre="Torre B")
        self.pagar(999, proyecto=otro)
        self.facturar(999, proyecto=otro)
        self.assertEqual(gasto_real(self.proyecto)["total"], 0)

    def test_gasto_sin_presupuesto_es_rojo(self):
        vacio = Proyecto.objects.create(nombre="Sin presupuesto")
        self.pagar(100, proyecto=vacio)
        r = resumen_costos(vacio)
        self.assertEqual(r["total"]["estado"], "rojo")
        self.assertIsNone(r["total"]["porcentaje"])


class VistasTests(CostosBase):
    def test_master_ve_la_pantalla(self):
        self.client.force_login(crear_usuario("m", "MASTER"))
        r = self.client.get(reverse("finanzas:costos_proyecto", args=[self.proyecto.pk]))
        self.assertEqual(r.status_code, 200)

    def test_supervisor_sin_finanzas_recibe_403(self):
        self.client.force_login(crear_usuario("s", "SUPERVISOR"))
        r = self.client.get(reverse("finanzas:costos_proyecto", args=[self.proyecto.pk]))
        self.assertEqual(r.status_code, 403)

    def test_administrador_registra_pago(self):
        self.client.force_login(crear_usuario("a", "ADMINISTRADOR"))
        r = self.client.post(
            reverse("finanzas:pago_crear", args=[self.proyecto.pk]),
            {"fecha": "2026-12-01", "monto": "1500.50", "descripcion": "Semana 1"},
        )
        self.assertRedirects(r, reverse("finanzas:costos_proyecto", args=[self.proyecto.pk]))
        self.assertEqual(gasto_real(self.proyecto)["mano_obra"], Decimal("1500.50"))

    def test_monto_debe_ser_positivo(self):
        self.client.force_login(crear_usuario("a", "ADMINISTRADOR"))
        for monto in ("0", "-5"):
            self.client.post(
                reverse("finanzas:pago_crear", args=[self.proyecto.pk]),
                {"fecha": "2026-12-01", "monto": monto, "descripcion": "x"},
            )
        self.assertEqual(PagoManoObra.objects.count(), 0)

    def test_eliminar_pago(self):
        self.pagar(500)
        pago = PagoManoObra.objects.get()
        self.client.force_login(crear_usuario("a", "ADMINISTRADOR"))
        self.client.post(reverse("finanzas:pago_eliminar", args=[pago.pk]))
        self.assertEqual(PagoManoObra.objects.count(), 0)

    def test_supervisor_con_finanzas_solo_ve_sus_proyectos(self):
        sup = crear_usuario("s", "SUPERVISOR")
        PermisoModulo.objects.create(usuario=sup, modulo="finanzas", nivel="modificacion")
        self.client.force_login(sup)
        url = reverse("finanzas:costos_proyecto", args=[self.proyecto.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.pagar(500)
        pago = PagoManoObra.objects.get()
        self.assertEqual(self.client.post(reverse("finanzas:pago_eliminar", args=[pago.pk])).status_code, 404)
        AsignacionSupervisor.objects.create(proyecto=self.proyecto, usuario=sup)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_editar_presupuesto_de_mano_de_obra(self):
        self.client.force_login(crear_usuario("a", "ADMINISTRADOR"))
        self.client.post(reverse("finanzas:presupuesto_mo_editar", args=[self.proyecto.pk]), {"monto": "55000"})
        self.assertEqual(resumen_costos(self.proyecto)["presupuesto_mano_obra"], Decimal("55000.00"))