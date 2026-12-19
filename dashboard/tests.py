from decimal import Decimal

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from cuentas.models import PermisoModulo, Usuario
from cuentas.permisos import aplicar_permisos_por_defecto
from proyectos.models import AsignacionSupervisor, Proyecto

from . import services


def crear_usuario(username, rol):
    u = Usuario.objects.create_user(username, password="clave-segura-123", rol_id=rol)
    aplicar_permisos_por_defecto(u)
    return u


class EstadoGlobalTests(TestCase):
    def setUp(self):
        call_command("seed_dashboard", verbosity=0)

    def estado(self, nombre):
        return services.tarjeta(Proyecto.objects.get(nombre=nombre))["estado"]

    def test_un_proyecto_en_cada_color(self):
        self.assertEqual(self.estado("Demo Verde"), "verde")
        self.assertEqual(self.estado("Demo Amarillo"), "amarillo")
        self.assertEqual(self.estado("Demo Rojo"), "rojo")

    def test_indicadores_sin_servicio_quedan_sin_datos(self):
        t = services.tarjeta(Proyecto.objects.get(nombre="Demo Verde"))
        nombres = dict(t["indicadores"])
        self.assertEqual(nombres["Costos"]["porcentaje"], Decimal("20.00"))


class VistasTests(TestCase):
    def setUp(self):
        call_command("seed_dashboard", verbosity=0)

    def test_filtro_por_estado(self):
        self.client.force_login(crear_usuario("a", "ADMINISTRADOR"))
        r = self.client.get(reverse("dashboard:home"), {"estado": "rojo"})
        self.assertEqual([t["proyecto"].nombre for t in r.context["tarjetas"]], ["Demo Rojo"])

    def test_tarjeta_muestra_id_y_buscador_por_nombre_o_id(self):
        u = crear_usuario("master1", "ADMINISTRADOR")
        self.client.force_login(u)
        rojo = Proyecto.objects.get(nombre="Demo Rojo")
        verde = Proyecto.objects.get(nombre="Demo Verde")
        r = self.client.get(reverse("dashboard:home"))
        self.assertContains(r, f"ID {rojo.pk}")
        r = self.client.get(reverse("dashboard:home"), {"q": "rojo"})
        self.assertEqual([t["proyecto"] for t in r.context["tarjetas"]], [rojo])
        r = self.client.get(reverse("dashboard:home"), {"q": f"#{verde.pk}"})
        self.assertEqual([t["proyecto"] for t in r.context["tarjetas"]], [verde])
        r = self.client.get(reverse("dashboard:home"), {"q": "zzz"})
        self.assertEqual(list(r.context["tarjetas"]), [])

    def test_supervisor_sin_permiso_recibe_403(self):
        self.client.force_login(crear_usuario("s", "SUPERVISOR"))
        self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 403)

    def test_supervisor_con_permiso_solo_ve_sus_proyectos(self):
        sup = crear_usuario("s", "SUPERVISOR")
        PermisoModulo.objects.create(usuario=sup, modulo="dashboard", nivel="consulta")
        propio = Proyecto.objects.get(nombre="Demo Amarillo")
        AsignacionSupervisor.objects.create(proyecto=propio, usuario=sup)
        self.client.force_login(sup)
        r = self.client.get(reverse("dashboard:home"))
        self.assertEqual([t["proyecto"] for t in r.context["tarjetas"]], [propio])
        ajeno = Proyecto.objects.get(nombre="Demo Rojo")
        self.assertEqual(self.client.get(reverse("dashboard:detalle", args=[ajeno.pk])).status_code, 404)

    def test_detalle_carga(self):
        self.client.force_login(crear_usuario("a", "ADMINISTRADOR"))
        p = Proyecto.objects.get(nombre="Demo Rojo")
        self.assertEqual(self.client.get(reverse("dashboard:detalle", args=[p.pk])).status_code, 200)