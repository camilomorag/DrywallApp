from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from cuentas.models import Usuario
from cuentas.permisos import aplicar_permisos_por_defecto

from .models import AsignacionSupervisor, Proyecto


def crear_usuario(username, rol, **extra):
    usuario = Usuario.objects.create_user(
        username, password="clave-segura-123", rol_id=rol, **extra)
    aplicar_permisos_por_defecto(usuario)
    return usuario


class ProyectosCrudTests(TestCase):
    def setUp(self):
        self.master = crear_usuario("master_t3", Usuario.Rol.MASTER)
        self.admin = crear_usuario("admin_t3", Usuario.Rol.ADMINISTRADOR)
        self.sup1 = crear_usuario(
            "sup1_t3", Usuario.Rol.SUPERVISOR, first_name="Carlos", last_name="Perez")
        self.sup2 = crear_usuario(
            "sup2_t3", Usuario.Rol.SUPERVISOR, first_name="Ana", last_name="Gomez")

        self.proyecto_a = Proyecto.objects.create(
            nombre="Torre Norte",
            direccion="100 Main St, Miami",
            cliente="Inmobiliaria A",
            estado=Proyecto.Estado.ACTIVO,
            umbral_alerta=Decimal("85.00"),
        )
        self.proyecto_b = Proyecto.objects.create(
            nombre="Edificio Sur",
            direccion="200 Ocean Dr, Miami",
            cliente="Constructora B",
            estado=Proyecto.Estado.PAUSADO,
            umbral_alerta=Decimal("90.00"),
        )
        AsignacionSupervisor.objects.create(
            proyecto=self.proyecto_a, usuario=self.sup1)

    def test_anonimo_redirige_al_login(self):
        resp = self.client.get(reverse("proyectos:lista"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse("cuentas:login"), resp["Location"])

    def test_supervisor_solo_ve_proyectos_asignados(self):
        self.client.force_login(self.sup1)
        resp = self.client.get(reverse("proyectos:lista"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Torre Norte")
        self.assertNotContains(resp, "Edificio Sur")

        self.assertEqual(self.client.get(
            reverse("proyectos:detalle", args=[self.proyecto_a.pk])).status_code, 200)
        self.assertEqual(self.client.get(
            reverse("proyectos:detalle", args=[self.proyecto_b.pk])).status_code, 404)

    def test_supervisor_no_puede_crear_ni_editar(self):
        self.client.force_login(self.sup1)
        self.assertEqual(self.client.get(
            reverse("proyectos:crear")).status_code, 403)
        self.assertEqual(self.client.get(
            reverse("proyectos:editar", args=[self.proyecto_a.pk])).status_code, 403)

    def test_master_crea_proyecto_con_supervisor_y_umbral(self):
        self.client.force_login(self.master)
        resp = self.client.post(
            reverse("proyectos:crear"),
            {
                "nombre": "Plaza Central",
                "direccion": "500 Brickell Ave",
                "cliente": "Grupo Coral",
                "estado": Proyecto.Estado.ACTIVO,
                "umbral_alerta": "88.50",
                "supervisores": [self.sup1.pk, self.sup2.pk],
            },
        )
        nuevo = Proyecto.objects.get(nombre="Plaza Central")
        self.assertRedirects(resp, reverse(
            "proyectos:detalle", args=[nuevo.pk]))
        self.assertEqual(nuevo.umbral_alerta, Decimal("88.50"))
        self.assertEqual(nuevo.asignaciones_supervisor.count(), 2)

    def test_no_se_crea_proyecto_sin_supervisor(self):
        self.client.force_login(self.master)
        resp = self.client.post(reverse("proyectos:crear"), {
            "nombre": "Sin Supervisor", "estado": Proyecto.Estado.ACTIVO,
            "umbral_alerta": "90.00",
        })
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Proyecto.objects.filter(nombre="Sin Supervisor").exists())
        self.assertContains(resp, "Debes asignar al menos un supervisor")

    def test_busqueda_y_filtro_por_estado(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("proyectos:lista"), {"q": "Torre"})
        self.assertContains(resp, "Torre Norte")
        self.assertNotContains(resp, "Edificio Sur")

        resp_estado = self.client.get(reverse("proyectos:lista"), {
                                      "estado": Proyecto.Estado.PAUSADO})
        self.assertContains(resp_estado, "Edificio Sur")
        self.assertNotContains(resp_estado, "Torre Norte")

    def test_asignar_y_quitar_supervisor_desde_detalle(self):
        self.client.force_login(self.master)
        resp = self.client.post(
            reverse("proyectos:asignar_supervisor", args=[self.proyecto_a.pk]),
            {"usuario": self.sup2.pk},
        )
        self.assertRedirects(resp, reverse(
            "proyectos:detalle", args=[self.proyecto_a.pk]))
        asig = AsignacionSupervisor.objects.get(
            proyecto=self.proyecto_a, usuario=self.sup2)

        resp_del = self.client.post(
            reverse("proyectos:quitar_supervisor",
                    args=[self.proyecto_a.pk, asig.pk])
        )
        self.assertRedirects(resp_del, reverse(
            "proyectos:detalle", args=[self.proyecto_a.pk]))
        self.assertFalse(
            AsignacionSupervisor.objects.filter(pk=asig.pk).exists())
