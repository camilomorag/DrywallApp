from django.http import HttpResponse
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from .models import PermisoModulo, Usuario
from .permisos import (aplicar_permisos_por_defecto, proyectos_visibles,
                       requiere_permiso, tiene_permiso)

C, M = PermisoModulo.Nivel.CONSULTA, PermisoModulo.Nivel.MODIFICACION


def crear(username, rol, **kw):
    u = Usuario.objects.create_user(username, password="clave-segura-123", rol_id=rol, **kw)
    aplicar_permisos_por_defecto(u)
    return u


class PermisosTests(TestCase):
    def setUp(self):
        self.master = crear("master", Usuario.Rol.MASTER)
        self.sup = crear("sup", Usuario.Rol.SUPERVISOR)
        self.adm = crear("adm", Usuario.Rol.ADMINISTRADOR)

    def test_master_todo(self):
        for m in PermisoModulo.Modulo.values:
            self.assertTrue(tiene_permiso(self.master, m, M))

    def test_supervisor(self):
        self.assertTrue(tiene_permiso(self.sup, "asistencia", M))
        self.assertTrue(tiene_permiso(self.sup, "materiales", M))
        self.assertFalse(tiene_permiso(self.sup, "finanzas", C))

    def test_administrador(self):
        self.assertTrue(tiene_permiso(self.adm, "finanzas", M))
        self.assertTrue(tiene_permiso(self.adm, "dashboard", C))
        self.assertFalse(tiene_permiso(self.adm, "dashboard", M))
        self.assertFalse(tiene_permiso(self.adm, "asistencia", C))

    def test_consulta_no_escribe(self):
        PermisoModulo.objects.filter(usuario=self.sup, modulo="asistencia").update(nivel=C)
        self.assertTrue(tiene_permiso(self.sup, "asistencia", C))
        self.assertFalse(tiene_permiso(self.sup, "asistencia", M))

    def test_inactivo_sin_acceso(self):
        self.sup.is_active = False
        self.assertFalse(tiene_permiso(self.sup, "asistencia", C))


class DecoradorTests(TestCase):
    def setUp(self):
        self.rf = RequestFactory()
        self.vista = requiere_permiso("asistencia", "modificacion")(lambda r: HttpResponse("ok"))

    def test_anonimo_redirige_al_login(self):
        from django.contrib.auth.models import AnonymousUser
        req = self.rf.get("/x/")
        req.user = AnonymousUser()
        resp = self.vista(req)
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse("cuentas:login"), resp["Location"])

    def test_sin_permiso_403(self):
        from django.core.exceptions import PermissionDenied
        req = self.rf.get("/x/")
        req.user = crear("adm", Usuario.Rol.ADMINISTRADOR)
        with self.assertRaises(PermissionDenied):
            self.vista(req)

    def test_con_permiso_ok(self):
        req = self.rf.get("/x/")
        req.user = crear("sup", Usuario.Rol.SUPERVISOR)
        self.assertEqual(self.vista(req).status_code, 200)


class LoginTests(TestCase):
    def test_login_y_logout(self):
        crear("sup", Usuario.Rol.SUPERVISOR)
        r = self.client.post(reverse("cuentas:login"), {"username": "sup", "password": "clave-segura-123"})
        self.assertRedirects(r, reverse("cuentas:inicio"))
        self.assertEqual(self.client.get(reverse("cuentas:inicio")).status_code, 200)
        self.client.post(reverse("cuentas:logout"))
        self.assertEqual(self.client.get(reverse("cuentas:inicio")).status_code, 302)

    def test_clave_incorrecta(self):
        crear("sup", Usuario.Rol.SUPERVISOR)
        r = self.client.post(reverse("cuentas:login"), {"username": "sup", "password": "mal"})
        self.assertEqual(r.status_code, 200)

    def test_inicio_requiere_login(self):
        r = self.client.get(reverse("cuentas:inicio"))
        self.assertEqual(r.status_code, 302)
        self.assertIn("/cuentas/login/", r["Location"])


class PanelTests(TestCase):
    def setUp(self):
        self.master = crear("master", Usuario.Rol.MASTER)
        self.sup = crear("sup", Usuario.Rol.SUPERVISOR)

    def test_solo_master_entra(self):
        self.client.force_login(self.sup)
        for name in ("usuarios_lista", "usuario_crear"):
            self.assertEqual(self.client.get(reverse(f"cuentas:{name}")).status_code, 403)
        self.assertEqual(self.client.get(reverse("cuentas:usuario_permisos", args=[self.sup.pk])).status_code, 403)

    def test_anonimo_redirige(self):
        self.assertEqual(self.client.get(reverse("cuentas:usuarios_lista")).status_code, 302)

    def test_crear_usuario_aplica_defaults(self):
        self.client.force_login(self.master)
        self.client.post(reverse("cuentas:usuario_crear"), {
            "username": "nuevo", "rol": "ADMINISTRADOR",
            "password1": "Clave-muy-segura-9", "password2": "Clave-muy-segura-9"})
        u = Usuario.objects.get(username="nuevo")
        self.assertTrue(tiene_permiso(u, "finanzas", M))

    def test_matriz_se_refleja_de_inmediato(self):
        self.client.force_login(self.master)
        datos = {m: "" for m in PermisoModulo.Modulo.values}
        datos["dashboard"] = "consulta"
        self.client.post(reverse("cuentas:usuario_permisos", args=[self.sup.pk]), datos)
        self.assertTrue(tiene_permiso(self.sup, "dashboard", C))
        self.assertFalse(tiene_permiso(self.sup, "asistencia", C))

    def test_restaurar_defaults(self):
        self.client.force_login(self.master)
        self.sup.permisos.all().delete()
        self.client.post(reverse("cuentas:usuario_permisos", args=[self.sup.pk]), {"restaurar": "1"})
        self.assertTrue(tiene_permiso(self.sup, "asistencia", M))

    def test_no_desactivar_ultimo_master(self):
        self.client.force_login(self.master)
        self.client.post(reverse("cuentas:usuario_toggle", args=[self.master.pk]))
        self.master.refresh_from_db()
        self.assertTrue(self.master.is_active)

    def test_no_quitarse_rol_master_siendo_el_ultimo(self):
        self.client.force_login(self.master)
        r = self.client.post(reverse("cuentas:usuario_editar", args=[self.master.pk]),
                             {"rol": "SUPERVISOR", "is_active": "on"})
        self.assertEqual(r.status_code, 200)
        self.master.refresh_from_db()
        self.assertEqual(self.master.rol_id, "MASTER")

    def test_puede_desactivar_master_si_hay_otro(self):
        otro = crear("master2", Usuario.Rol.MASTER)
        self.client.force_login(self.master)
        self.client.post(reverse("cuentas:usuario_toggle", args=[otro.pk]))
        otro.refresh_from_db()
        self.assertFalse(otro.is_active)

    def test_reset_password(self):
        self.client.force_login(self.master)
        self.client.post(reverse("cuentas:usuario_password", args=[self.sup.pk]),
                         {"new_password1": "Otra-clave-segura-7", "new_password2": "Otra-clave-segura-7"})
        self.sup.refresh_from_db()
        self.assertTrue(self.sup.check_password("Otra-clave-segura-7"))


class ProyectosVisiblesTests(TestCase):
    def test_sin_app_proyectos_no_rompe(self):
        u = crear("sup", Usuario.Rol.SUPERVISOR)
        self.assertEqual(len(proyectos_visibles(u)), 0)


class ComandoDemoTests(TestCase):
    @override_settings(DEBUG=True)
    def test_crea_un_usuario_por_rol_y_es_repetible(self):
        from io import StringIO
        for _ in range(2):
            call_command("crear_usuarios_demo", stdout=StringIO())
        self.assertEqual(Usuario.objects.count(), 3)
        sup = Usuario.objects.get(username="supervisor")
        self.assertTrue(sup.check_password("Drywall2026!"))
        self.assertTrue(tiene_permiso(sup, "asistencia", M))
        self.assertFalse(tiene_permiso(sup, "finanzas", C))

    @override_settings(DEBUG=False)
    def test_se_niega_en_produccion(self):
        with self.assertRaises(CommandError):
            call_command("crear_usuarios_demo")
        self.assertEqual(Usuario.objects.count(), 0)
