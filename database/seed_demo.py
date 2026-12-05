"""Script semilla determinista para poblar la base de datos de la tienda demo.

Uso local (desde backend/):
    .venv/Scripts/python.exe ../database/seed_demo.py
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict

import pandas as pd

RAIZ_PROYECTO = Path(__file__).resolve().parent.parent
RAIZ_BACKEND = RAIZ_PROYECTO / "backend"
if str(RAIZ_BACKEND) not in sys.path:
    sys.path.insert(0, str(RAIZ_BACKEND))

from src.data.conexion import consultar  # noqa: E402
from src.data.inventario import datos_tienda, importar_tablas  # noqa: E402


TIENDA_DEMO = [
    {
        "nombre": "Atelier Andino",
        "direccion": "Av. Ballivián #450, La Paz",
        "horarios": "Lunes a sábado de 9:30 a 20:00; domingos de 10:00 a 15:00",
        "envios": "Envíos a todo el país en 24 a 48 horas hábiles; envío gratis en compras desde Bs 250",
        "devoluciones": "Cambios y devoluciones hasta 15 días calendario con prenda sin uso y etiquetas originales",
        "metodos_pago": "Efectivo, QR Simple, transferencia bancaria y tarjetas Visa/Mastercard",
    }
]

PRODUCTOS_DEMO = [
    {"sku": "JN-NEG-32", "nombre": "Jean Slim Negro", "categoria": "jeans", "talla": "32", "color": "negro", "precio": "220.0", "stock": "8"},
    {"sku": "JN-NEG-34", "nombre": "Jean Slim Negro", "categoria": "jeans", "talla": "34", "color": "negro", "precio": "220.0", "stock": "2"},
    {"sku": "PL-BLA-M", "nombre": "Polera Básica Algodón", "categoria": "poleras", "talla": "M", "color": "blanco", "precio": "85.0", "stock": "14"},
    {"sku": "CH-CUE-L", "nombre": "Chaqueta de Cuero Clásica", "categoria": "chaquetas", "talla": "L", "color": "negro", "precio": "480.0", "stock": "1"},
    {"sku": "VS-ROJ-S", "nombre": "Vestido Midi Seda", "categoria": "vestidos", "talla": "S", "color": "rojo", "precio": "310.0", "stock": "3"},
    {"sku": "CM-BLA-M", "nombre": "Camisa Lino Blanca", "categoria": "camisas", "talla": "M", "color": "blanco", "precio": "165.0", "stock": "9"},
    {"sku": "JN-AZU-30", "nombre": "Jean Recto Azul", "categoria": "jeans", "talla": "30", "color": "azul", "precio": "215.0", "stock": "7"},
    {"sku": "PL-NEG-L", "nombre": "Polera Básica Algodón", "categoria": "poleras", "talla": "L", "color": "negro", "precio": "85.0", "stock": "12"},
    {"sku": "CM-AZU-L", "nombre": "Camisa Oxford Azul", "categoria": "camisas", "talla": "L", "color": "azul", "precio": "175.0", "stock": "6"},
    # 3 SKUs intencionalmente con stock > 0 y 0 ventas (sin rotación)
    {"sku": "VS-NEG-M", "nombre": "Vestido Cóctel Negro", "categoria": "vestidos", "talla": "M", "color": "negro", "precio": "340.0", "stock": "5"},
    {"sku": "CH-DEN-M", "nombre": "Chaqueta Denim Clásica", "categoria": "chaquetas", "talla": "M", "color": "azul", "precio": "290.0", "stock": "6"},
    {"sku": "FD-BEI-S", "nombre": "Falda Plisada Beige", "categoria": "faldas", "talla": "S", "color": "beige", "precio": "155.0", "stock": "7"},
]

VENTAS_DEMO = [
    {"fecha": "2026-11-01", "sku": "JN-NEG-32", "cantidad": "2", "precio_unitario": "220.0"},
    {"fecha": "2026-11-03", "sku": "PL-BLA-M", "cantidad": "4", "precio_unitario": "85.0"},
    {"fecha": "2026-11-05", "sku": "CM-BLA-M", "cantidad": "2", "precio_unitario": "165.0"},
    {"fecha": "2026-11-07", "sku": "JN-AZU-30", "cantidad": "1", "precio_unitario": "215.0"},
    {"fecha": "2026-11-09", "sku": "PL-NEG-L", "cantidad": "3", "precio_unitario": "85.0"},
    {"fecha": "2026-11-11", "sku": "VS-ROJ-S", "cantidad": "1", "precio_unitario": "310.0"},
    {"fecha": "2026-11-13", "sku": "CH-CUE-L", "cantidad": "1", "precio_unitario": "480.0"},
    {"fecha": "2026-11-15", "sku": "JN-NEG-34", "cantidad": "1", "precio_unitario": "220.0"},
    {"fecha": "2026-11-17", "sku": "CM-AZU-L", "cantidad": "2", "precio_unitario": "175.0"},
    {"fecha": "2026-11-19", "sku": "PL-BLA-M", "cantidad": "3", "precio_unitario": "85.0"},
    {"fecha": "2026-11-21", "sku": "JN-NEG-32", "cantidad": "1", "precio_unitario": "220.0"},
    {"fecha": "2026-11-23", "sku": "CM-BLA-M", "cantidad": "1", "precio_unitario": "165.0"},
    {"fecha": "2026-11-25", "sku": "PL-NEG-L", "cantidad": "2", "precio_unitario": "85.0"},
    {"fecha": "2026-11-27", "sku": "JN-AZU-30", "cantidad": "2", "precio_unitario": "215.0"},
    {"fecha": "2026-11-30", "sku": "VS-ROJ-S", "cantidad": "1", "precio_unitario": "310.0"},
]


def poblar_demo() -> Dict[str, Any]:
    """Reinicia y carga los registros fijos de la tienda demo en SQLite/PostgreSQL."""
    hojas = [
        ("tienda", pd.DataFrame(TIENDA_DEMO)),
        ("productos", pd.DataFrame(PRODUCTOS_DEMO)),
        ("ventas", pd.DataFrame(VENTAS_DEMO)),
    ]
    resumen = importar_tablas(hojas, reemplazar=True)
    total_productos = int(consultar("SELECT COUNT(*) AS n FROM productos")[0]["n"])
    total_ventas = int(consultar("SELECT COUNT(*) AS n FROM ventas")[0]["n"])
    tienda = datos_tienda()
    return {
        "tienda": tienda["nombre"] if tienda else None,
        "productos": total_productos,
        "ventas": total_ventas,
        "hojas": resumen["hojas"],
    }


if __name__ == "__main__":
    resultado = poblar_demo()
    print(
        f"Semilla cargada correctamente -> Tienda: {resultado['tienda']} | "
        f"Productos: {resultado['productos']} | Ventas: {resultado['ventas']}"
    )
