from django.test import TestCase
from django.urls import reverse

from cuentas.models import Rol, Usuario
from cuentas.permisos import aplicar_permisos_por_defecto

# Requiere que locale/en/LC_MESSAGES/django.mo esté compilado (python manage.py compilemessages).


def _usuario(username, rol, **extra):
    u = Usuario.objects.create_user(username, password="x", rol_id=rol, **extra)
    aplicar_permisos_por_defecto(u)
    return u


class IdiomaTests(TestCase):
    def setUp(self):
        self.master = _usuario("ana", "MASTER", first_name="Ana")
        self.client.force_login(self.master)

    def idioma(self, codigo):
        self.client.post(reverse("set_language"), {"language": codigo, "next": "/"})

    def test_por_defecto_la_pagina_esta_en_espanol(self):
        r = self.client.get(reverse("cuentas:inicio"))
        self.assertContains(r, "Hola, Ana")
        self.assertContains(r, "Tu rol")
        self.assertContains(r, "Master / Superusuario")

    def test_selector_pasa_a_ingles_y_vuelve_a_espanol(self):
        self.idioma("en")
        r = self.client.get(reverse("cuentas:inicio"))
        self.assertContains(r, "Hello, Ana")
        self.assertContains(r, "Your role")
        self.assertContains(r, "Master / Superuser")
        self.assertContains(r, "Log out")
        self.assertContains(r, 'lang="en"')
        self.idioma("es")
        self.assertContains(self.client.get(reverse("cuentas:inicio")), "Hola, Ana")

    def test_roles_renombrados_se_muestran_tal_cual(self):
        Rol.objects.filter(codigo="SUPERVISOR").update(nombre="Jefe de obra")
        _usuario("sup", "SUPERVISOR")
        self.idioma("en")
        r = self.client.get(reverse("cuentas:usuarios_lista"))
        self.assertContains(r, "Jefe de obra")
        self.assertContains(r, "Master / Superuser")

    def test_listado_de_usuarios_y_mensajes_en_ingles(self):
        otro = _usuario("luis", "ADMINISTRADOR")
        self.idioma("en")
        r = self.client.get(reverse("cuentas:usuarios_lista"))
        self.assertContains(r, "New user")
        self.assertContains(r, "Administrator")
        self.assertContains(r, "Delete luis? This action cannot be undone.")
        r = self.client.post(reverse("cuentas:usuario_toggle", args=[otro.pk]), follow=True)
        self.assertContains(r, "luis deactivated.")

    def test_pagina_403_en_ingles(self):
        self.client.force_login(_usuario("sup2", "SUPERVISOR"))
        self.idioma("en")
        r = self.client.get(reverse("dashboard:home"))
        self.assertContains(r, "You don't have permission to view this page", status_code=403)

    def test_modulos_y_niveles_en_ingles(self):
        self.client.force_login(_usuario("adm", "ADMINISTRADOR"))
        self.idioma("en")
        r = self.client.get(reverse("cuentas:inicio"))
        self.assertContains(r, "Invoices and costs")
        self.assertContains(r, "Can edit")
        self.assertContains(r, "View only")
