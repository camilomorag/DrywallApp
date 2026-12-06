from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from cuentas.models import Usuario
from cuentas.permisos import aplicar_permisos_por_defecto

PASSWORD_DEMO = "Drywall2026!"
USUARIOS = [
    ("master", Usuario.Rol.MASTER),
    ("supervisor", Usuario.Rol.SUPERVISOR),
    ("administrador", Usuario.Rol.ADMINISTRADOR),
]


class Command(BaseCommand):
    help = "Crea (o restablece) un usuario de prueba por rol. Solo para desarrollo."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Este comando solo se puede usar con DEBUG=True.")
        for username, rol in USUARIOS:
            usuario, _ = Usuario.objects.get_or_create(username=username, defaults={"rol": rol})
            usuario.rol = rol
            usuario.is_active = True
            if rol == Usuario.Rol.MASTER:
                usuario.is_staff = usuario.is_superuser = True
            usuario.set_password(PASSWORD_DEMO)
            usuario.save()
            aplicar_permisos_por_defecto(usuario)
            self.stdout.write(f"  {username} / {PASSWORD_DEMO}  ({usuario.get_rol_display()})")
        self.stdout.write(self.style.SUCCESS("Usuarios de prueba listos."))
