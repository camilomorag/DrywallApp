from django.core import mail
from django.test import TestCase
from django.urls import reverse

from .models import Usuario


class RecuperarTests(TestCase):
    def test_flujo_completo(self):
        u = Usuario.objects.create_user("ana", "ana@example.com", "vieja-clave-1")
        self.client.post(reverse("cuentas:recuperar"), {"email": u.email})
        ruta = next(l for l in mail.outbox[0].body.splitlines() if "/recuperar/" in l)
        r = self.client.get(ruta.split("testserver")[1], follow=True)
        clave = "Nueva-clave-2026"
        self.client.post(r.request["PATH_INFO"], {"new_password1": clave, "new_password2": clave})
        u.refresh_from_db()
        self.assertTrue(u.check_password(clave))

    def test_correo_desconocido_no_envia(self):
        self.client.post(reverse("cuentas:recuperar"), {"email": "nadie@example.com"})
        self.assertEqual(len(mail.outbox), 0)
