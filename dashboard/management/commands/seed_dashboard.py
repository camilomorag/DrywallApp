from decimal import Decimal

from django.core.management.base import BaseCommand

from finanzas.models import Factura, FacturaItem, PagoManoObra, PresupuestoManoObra, Proveedor
from proyectos.models import PresupuestoMaterial, Proyecto

# nombre -> (gasto en materiales, pagos de mano de obra). Presupuesto: 10.000 + 10.000.
CASOS = {
    "Demo Verde": (2000, 2000),      # 20 %
    "Demo Amarillo": (9500, 9000),   # 92,5 %
    "Demo Rojo": (12000, 9000),      # 105 %
}


class Command(BaseCommand):
    help = "Crea 3 proyectos de ejemplo (verde, amarillo, rojo) para el dashboard."

    def handle(self, *args, **opts):
        proveedor, _ = Proveedor.objects.get_or_create(nombre="Proveedor Demo")
        for nombre, (materiales, mano_obra) in CASOS.items():
            proyecto, creado = Proyecto.objects.get_or_create(nombre=nombre)
            if not creado:
                self.stdout.write(f"{nombre}: ya existe, se omite")
                continue
            PresupuestoMaterial.objects.create(
                proyecto=proyecto, descripcion="Lámina demo",
                cantidad_presupuestada=Decimal("100"), costo_unitario=Decimal("100"),
            )
            PresupuestoManoObra.objects.create(proyecto=proyecto, monto=Decimal("10000"))
            factura = Factura.objects.create(proyecto=proyecto, proveedor=proveedor, numero=f"DEMO-{proyecto.pk}")
            FacturaItem.objects.create(factura=factura, descripcion="Compra demo",
                                       cantidad=Decimal("1"), precio_unitario=Decimal(materiales))
            factura.recalcular_total()
            PagoManoObra.objects.create(proyecto=proyecto, monto=Decimal(mano_obra))
            self.stdout.write(self.style.SUCCESS(f"{nombre}: creado"))