"""Patrón 01 · Tool Use: definiciones, registro seguro con lista blanca y las 7 herramientas."""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from src.data.conexion import consultar
from src.data.inventario import (
    catalogo_para_entidades,
    datos_tienda,
    productos_en_base,
    productos_recomendados,
    resumen_inventario,
)
from src.models.predict import predecir
from src.nlp.entidades import COLORES_CANONICOS, extraer_entidades
from src.nlp.normalizacion import normalizar


_GRUPOS_SINONIMOS_PRENDAS: list[set[str]] = [
    {"jean", "jeans", "pantalon", "pantalones"},
    {"polera", "poleras", "camiseta", "camisetas", "remera", "remeras"},
    {"chaqueta", "chaquetas", "abrigo", "abrigos", "chamarra", "chamarras", "campera", "camperas"},
    {"camisa", "camisas"},
    {"vestido", "vestidos"},
    {"falda", "faldas"},
    {"short", "shorts", "bermuda", "bermudas"},
]

_ALIAS_TERMINO: dict[str, set[str]] = {}
for _grupo in _GRUPOS_SINONIMOS_PRENDAS:
    for _termino in _grupo:
        _ALIAS_TERMINO[_termino] = _grupo


def _variantes_termino(texto: str) -> set[str]:
    """Expande un término normalizado con variantes singular/plural y sinónimos de prenda."""
    norm = normalizar(texto)
    if not norm:
        return set()
    variantes = {norm}
    for palabra in norm.split():
        variantes.add(palabra)
        if palabra in _ALIAS_TERMINO:
            variantes |= _ALIAS_TERMINO[palabra]
        if palabra.endswith("es") and len(palabra) > 3:
            base = palabra[:-2]
            variantes.add(base)
            variantes |= _ALIAS_TERMINO.get(base, set())
        elif palabra.endswith("s") and len(palabra) > 2:
            base = palabra[:-1]
            variantes.add(base)
            variantes |= _ALIAS_TERMINO.get(base, set())
    return variantes


@dataclass
class Herramienta:
    """Una función Python tipada que el modelo LLM puede solicitar mediante Tool Use."""

    nombre: str
    descripcion: str
    funcion: Callable[..., Any]
    parametros: dict[str, dict[str, Any]] = field(default_factory=dict)
    requeridos: list[str] | None = None

    def _lista_requeridos(self) -> list[str]:
        if self.requeridos is not None:
            return list(self.requeridos)
        return list(self.parametros)

    def a_gemini(self) -> dict[str, Any]:
        """Devuelve la declaración de función compatible con Google Gemini Interactions API."""
        return {
            "type": "function",
            "name": self.nombre,
            "description": self.descripcion,
            "parameters": {
                "type": "object",
                "properties": self.parametros,
                "required": self._lista_requeridos(),
            },
        }

    def ejecutar(self, entrada: dict[str, Any]) -> str:
        """Valida argumentos estrictos (sin propiedades desconocidas) y ejecuta la función."""
        if not isinstance(entrada, dict):
            raise ValueError("Los argumentos de la herramienta deben ser un diccionario JSON.")

        desconocidos = sorted(set(entrada) - set(self.parametros))
        if desconocidos:
            raise ValueError(
                f"Argumentos no permitidos para '{self.nombre}': {', '.join(desconocidos)}."
            )

        faltantes = [req for req in self._lista_requeridos() if req not in entrada]
        if faltantes:
            raise ValueError(
                f"Faltan argumentos requeridos para '{self.nombre}': {', '.join(faltantes)}."
            )

        resultado = self.funcion(**entrada)
        if isinstance(resultado, str):
            return resultado
        return json.dumps(resultado, ensure_ascii=False, default=str)


class RegistroHerramientas:
    """Catálogo con lista blanca que aísla las herramientas accesibles a cada especialista."""

    def __init__(self, herramientas: list[Herramienta]) -> None:
        self._por_nombre = {h.nombre: h for h in herramientas}

    def __contains__(self, nombre: str) -> bool:
        return nombre in self._por_nombre

    def nombres(self) -> list[str]:
        return list(self._por_nombre)

    def a_gemini(self) -> list[dict[str, Any]]:
        return [h.a_gemini() for h in self._por_nombre.values()]

    def ejecutar(self, nombre: str, entrada: dict[str, Any]) -> tuple[str, bool, int]:
        """Ejecuta una herramienta permitida; captura errores devolviendo (contenido, es_error, duracion_ms)."""
        inicio = time.perf_counter()
        herramienta = self._por_nombre.get(nombre)
        if herramienta is None:
            disponibles = ", ".join(self._por_nombre) or "ninguna"
            duracion = int(round((time.perf_counter() - inicio) * 1000))
            return (
                f"Herramienta '{nombre}' no autorizada o inexistente. Permitidas: {disponibles}.",
                True,
                duracion,
            )

        try:
            contenido = herramienta.ejecutar(entrada)
            duracion = int(round((time.perf_counter() - inicio) * 1000))
            return contenido, False, duracion
        except Exception as exc:
            duracion = int(round((time.perf_counter() - inicio) * 1000))
            return f"Error al ejecutar {nombre}: {type(exc).__name__}: {exc}", True, duracion


# ------------------------------------------------------------------------------
# Implementación de las 7 herramientas del dominio
# ------------------------------------------------------------------------------

def fn_clasificar_intencion(texto: str) -> dict[str, Any]:
    """Expone el clasificador ML + detector OOD del 1er parcial sin fallback heurístico."""
    if os.getenv("SIMULAR_FALLO_PREDICCION", "0").strip() == "1":
        raise RuntimeError("Servicio de predicción temporalmente indisponible (fallo simulado).")

    if not isinstance(texto, str) or len(texto.strip()) < 3:
        raise ValueError("El texto a clasificar debe tener al menos 3 caracteres.")

    prediccion = predecir(texto)
    if "error" in prediccion:
        raise RuntimeError(str(prediccion["error"]))

    entidades = extraer_entidades(texto, catalogo_para_entidades())
    return {
        "intencion": prediccion["intencion"],
        "intencion_detectada": prediccion["intencion_detectada"],
        "probabilidad": prediccion["probabilidad"],
        "umbral": prediccion["umbral"],
        "confianza_suficiente": bool(prediccion["confianza_suficiente"]),
        "top3": prediccion["top3"],
        "entidades": entidades,
    }


def fn_buscar_productos(
    producto: str | None = None,
    categoria: str | None = None,
    talla: str | None = None,
    color: str | None = None,
    solo_con_stock: bool = True,
    ordenar_por: str = "relevancia",
    limite: int = 5,
) -> dict[str, Any]:
    """Consulta el catálogo real de productos con filtros flexibles sobre la BD."""
    if isinstance(limite, bool) or not isinstance(limite, int) or not (1 <= limite <= 8):
        raise ValueError("El parámetro 'limite' debe ser un entero entre 1 y 8.")
    if ordenar_por not in {"relevancia", "mas_vendidos", "precio_asc"}:
        raise ValueError("El parámetro 'ordenar_por' debe ser 'relevancia', 'mas_vendidos' o 'precio_asc'.")

    filas = productos_recomendados(limite=300) if ordenar_por == "mas_vendidos" else productos_en_base()
    if solo_con_stock:
        filas = [f for f in filas if int(f.get("stock", 0)) > 0]

    if talla:
        talla_norm = talla.strip().upper()
        filas = [f for f in filas if (f.get("talla") or "").strip().upper() == talla_norm]

    if color:
        color_norm = normalizar(color)
        color_canon = COLORES_CANONICOS.get(color_norm, color_norm)
        filas = [
            f
            for f in filas
            if color_canon in {normalizar(f.get("color") or ""), COLORES_CANONICOS.get(normalizar(f.get("color") or ""), "")}
        ]

    if categoria:
        variantes_cat = _variantes_termino(categoria)
        filas = [
            f
            for f in filas
            if _variantes_termino(f.get("categoria") or "") & variantes_cat
            or any(v in normalizar(f.get("nombre") or "") for v in variantes_cat)
        ]

    if producto:
        variantes_prod = _variantes_termino(producto)
        filas = [
            f
            for f in filas
            if any(v in normalizar(f.get("nombre") or "") for v in variantes_prod)
            or (_variantes_termino(f.get("categoria") or "") & variantes_prod)
        ]

    if ordenar_por == "precio_asc":
        filas = sorted(filas, key=lambda item: (float(item["precio"]), -int(item["stock"])))
    elif ordenar_por == "relevancia":
        filas = sorted(filas, key=lambda item: (-int(item["stock"]), float(item["precio"])))

    seleccionados = [
        {
            "sku": f["sku"],
            "nombre": f["nombre"],
            "categoria": f["categoria"],
            "talla": f.get("talla"),
            "color": f.get("color"),
            "precio_bs": round(float(f["precio"]), 2),
            "stock": int(f["stock"]),
        }
        for f in filas[:limite]
    ]
    return {"total_encontrados": len(filas), "productos": seleccionados}


def fn_consultar_politica(tema: str) -> dict[str, Any]:
    """Consulta políticas oficiales y datos operativos desde la tabla `tienda`."""
    temas_validos = {"envios", "devoluciones", "horarios_ubicacion", "metodos_pago", "todas"}
    if tema not in temas_validos:
        raise ValueError(f"Tema '{tema}' inválido. Use uno de: {', '.join(sorted(temas_validos))}.")

    tienda = datos_tienda()
    if not tienda:
        raise RuntimeError("No hay información de políticas ni tienda cargada en la base de datos.")

    base = {"tienda": tienda["nombre"], "direccion": tienda["direccion"]}
    if tema == "envios":
        base["envios"] = tienda["envios"]
    elif tema == "devoluciones":
        base["devoluciones"] = tienda["devoluciones"]
    elif tema == "horarios_ubicacion":
        base["horarios"] = tienda["horarios"]
    elif tema == "metodos_pago":
        base["metodos_pago"] = tienda["metodos_pago"]
    else:
        base.update(
            {
                "horarios": tienda["horarios"],
                "envios": tienda["envios"],
                "devoluciones": tienda["devoluciones"],
                "metodos_pago": tienda["metodos_pago"],
            }
        )
    return base


def fn_obtener_reporte_admin(tipo_reporte: str, umbral_stock: int = 5) -> dict[str, Any]:
    """Genera reportes administrativos reales sobre ventas e inventario."""
    tipos_validos = {"ventas", "mas_vendidos", "stock_bajo", "categorias", "ventas_por_fecha"}
    if tipo_reporte not in tipos_validos:
        raise ValueError(
            f"Tipo de reporte '{tipo_reporte}' inválido. Use uno de: {', '.join(sorted(tipos_validos))}."
        )
    if isinstance(umbral_stock, bool) or not isinstance(umbral_stock, int) or not (1 <= umbral_stock <= 50):
        raise ValueError("El parámetro 'umbral_stock' debe ser un entero entre 1 y 50.")

    resumen = resumen_inventario(umbral_stock=umbral_stock)
    if not resumen.get("disponible"):
        raise RuntimeError(resumen.get("motivo") or "La base de datos no está disponible.")

    if tipo_reporte == "ventas":
        ind = resumen["indicadores"]
        return {
            "tipo_reporte": "ventas",
            "ingresos_bs": ind["ingresos"],
            "unidades_vendidas": ind["unidades_vendidas"],
            "transacciones": ind["transacciones"],
            "ticket_promedio_bs": ind["ticket_promedio"],
            "desde": ind["desde"],
            "hasta": ind["hasta"],
        }
    if tipo_reporte == "mas_vendidos":
        return {"tipo_reporte": "mas_vendidos", "productos": resumen["mas_vendidos"]}
    if tipo_reporte == "stock_bajo":
        return {
            "tipo_reporte": "stock_bajo",
            "umbral_stock": resumen["umbral_stock"],
            "total_stock_bajo": resumen["total_stock_bajo"],
            "productos": resumen["stock_bajo"],
        }
    if tipo_reporte == "categorias":
        return {"tipo_reporte": "categorias", "ventas_por_categoria": resumen["ventas_por_categoria"]}
    return {"tipo_reporte": "ventas_por_fecha", "ventas_por_fecha": resumen["ventas_por_fecha"]}


def fn_consultar_valor_inventario() -> dict[str, Any]:
    """Calcula la valorización económica total del inventario y el stock por categoría."""
    resumen = resumen_inventario()
    if not resumen.get("disponible"):
        raise RuntimeError(resumen.get("motivo") or "La base de datos no está disponible.")

    ind = resumen["indicadores"]
    return {
        "productos_totales": ind["productos"],
        "unidades_en_stock": ind["unidades_en_stock"],
        "valor_inventario_bs": ind["valor_inventario"],
        "categorias_activas": ind["categorias"],
        "stock_por_categoria": resumen["stock_por_categoria"],
    }


def fn_consultar_productos_sin_rotacion(limite: int = 10) -> dict[str, Any]:
    """Lista prendas con stock positivo que no registran ventas en la tabla `ventas`."""
    if isinstance(limite, bool) or not isinstance(limite, int) or not (1 <= limite <= 20):
        raise ValueError("El parámetro 'limite' debe ser un entero entre 1 y 20.")

    filas = consultar(
        "SELECT p.sku, p.nombre, p.categoria, p.talla, p.color, p.precio, p.stock "
        "FROM productos p LEFT JOIN ventas v ON v.sku = p.sku "
        "WHERE p.stock > 0 "
        "GROUP BY p.sku, p.nombre, p.categoria, p.talla, p.color, p.precio, p.stock "
        "HAVING COALESCE(SUM(v.cantidad), 0) = 0 "
        "ORDER BY (p.precio * p.stock) DESC"
    )
    productos = []
    capital_total = 0.0
    for f in filas:
        precio = round(float(f["precio"]), 2)
        stock = int(f["stock"])
        inmovilizado = round(precio * stock, 2)
        capital_total += inmovilizado
        productos.append(
            {
                "sku": f["sku"],
                "nombre": f["nombre"],
                "categoria": f["categoria"],
                "talla": f.get("talla"),
                "color": f.get("color"),
                "precio_bs": precio,
                "stock": stock,
                "valor_inmovilizado_bs": inmovilizado,
            }
        )

    return {
        "total_sin_rotacion": len(productos),
        "capital_inmovilizado_bs": round(capital_total, 2),
        "productos": productos[:limite],
    }


def fn_pedir_informacion(campos_faltantes: list[str], pregunta: str) -> dict[str, Any]:
    """Herramienta terminal para solicitar aclaración al usuario cuando faltan datos."""
    if not isinstance(campos_faltantes, list) or not campos_faltantes:
        raise ValueError("'campos_faltantes' debe ser una lista no vacía.")
    limpios = [str(c).strip() for c in campos_faltantes if str(c).strip()]
    if not limpios:
        raise ValueError("'campos_faltantes' debe contener nombres de campo válidos.")
    if not isinstance(pregunta, str) or len(pregunta.strip()) < 5:
        raise ValueError("'pregunta' debe ser una pregunta clara de al menos 5 caracteres.")

    return {
        "accion": "pedir_informacion",
        "campos_faltantes": limpios,
        "pregunta": pregunta.strip(),
    }


# ------------------------------------------------------------------------------
# Constructores de herramientas y registros aislados por perfil
# ------------------------------------------------------------------------------

HERRAMIENTA_CLASIFICAR = Herramienta(
    nombre="clasificar_intencion",
    descripcion="Clasifica la intención y extrae entidades usando el modelo ML + OOD del primer parcial.",
    funcion=fn_clasificar_intencion,
    parametros={
        "texto": {"type": "string", "description": "Consulta textual del usuario a clasificar."},
    },
    requeridos=["texto"],
)

HERRAMIENTA_BUSCAR_PRODUCTOS = Herramienta(
    nombre="buscar_productos",
    descripcion="Busca prendas disponibles en el catálogo real de la tienda filtrando por producto, categoría, talla o color.",
    funcion=fn_buscar_productos,
    parametros={
        "producto": {"type": "string", "description": "Nombre o tipo de prenda (ej. jeans, polera, camisa)."},
        "categoria": {"type": "string", "description": "Categoría de prenda (jeans, poleras, chaquetas, vestidos, camisas, faldas)."},
        "talla": {"type": "string", "description": "Talla solicitada (ej. S, M, L, 30, 32, 34)."},
        "color": {"type": "string", "description": "Color de la prenda (ej. negro, blanco, azul, rojo, beige)."},
        "solo_con_stock": {"type": "boolean", "description": "Si es true, devuelve solo productos con stock > 0."},
        "ordenar_por": {
            "type": "string",
            "enum": ["relevancia", "mas_vendidos", "precio_asc"],
            "description": "Criterio de ordenamiento.",
        },
        "limite": {"type": "integer", "description": "Cantidad máxima de resultados entre 1 y 8."},
    },
    requeridos=[],
)

HERRAMIENTA_CONSULTAR_POLITICA = Herramienta(
    nombre="consultar_politica",
    descripcion="Consulta las políticas reales y datos de contacto de la tienda (envíos, devoluciones, horarios y métodos de pago).",
    funcion=fn_consultar_politica,
    parametros={
        "tema": {
            "type": "string",
            "enum": ["envios", "devoluciones", "horarios_ubicacion", "metodos_pago", "todas"],
            "description": "Tema de política a consultar.",
        },
    },
    requeridos=["tema"],
)

HERRAMIENTA_REPORTE_ADMIN = Herramienta(
    nombre="obtener_reporte_admin",
    descripcion="Obtiene reportes gerenciales reales de ventas, productos más vendidos, stock bajo, ventas por categoría o por fecha.",
    funcion=fn_obtener_reporte_admin,
    parametros={
        "tipo_reporte": {
            "type": "string",
            "enum": ["ventas", "mas_vendidos", "stock_bajo", "categorias", "ventas_por_fecha"],
            "description": "Tipo de reporte administrativo a generar.",
        },
        "umbral_stock": {
            "type": "integer",
            "description": "Umbral máximo de stock para alertas de stock bajo (entre 1 y 50, por defecto 5).",
        },
    },
    requeridos=["tipo_reporte"],
)

HERRAMIENTA_VALOR_INVENTARIO = Herramienta(
    nombre="consultar_valor_inventario",
    descripcion="Obtiene la valorización económica total del inventario en bolivianos y la distribución de stock por categoría.",
    funcion=fn_consultar_valor_inventario,
    parametros={},
    requeridos=[],
)

HERRAMIENTA_SIN_ROTACION = Herramienta(
    nombre="consultar_productos_sin_rotacion",
    descripcion="Identifica productos con stock disponible que no han registrado ventas (capital inmovilizado).",
    funcion=fn_consultar_productos_sin_rotacion,
    parametros={
        "limite": {
            "type": "integer",
            "description": "Número máximo de productos a listar (entre 1 y 20, por defecto 10).",
        },
    },
    requeridos=[],
)

HERRAMIENTA_PEDIR_INFO = Herramienta(
    nombre="pedir_informacion",
    descripcion="Solicita al usuario los datos mínimos faltantes cuando la consulta es ambigua o incompleta.",
    funcion=fn_pedir_informacion,
    parametros={
        "campos_faltantes": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Lista de campos necesarios para responder (ej. ['producto', 'talla']).",
        },
        "pregunta": {
            "type": "string",
            "description": "Pregunta clara y breve dirigida al usuario para obtener los datos faltantes.",
        },
    },
    requeridos=["campos_faltantes", "pregunta"],
)


def registro_prediccion() -> RegistroHerramientas:
    """Registro exclusivo para el paso inicial obligatorio con el modelo ML del 1er parcial."""
    return RegistroHerramientas([HERRAMIENTA_CLASIFICAR])


def registro_cliente() -> RegistroHerramientas:
    """Registro exclusivo del especialista de atención al cliente (sin herramientas admin)."""
    return RegistroHerramientas(
        [HERRAMIENTA_BUSCAR_PRODUCTOS, HERRAMIENTA_CONSULTAR_POLITICA, HERRAMIENTA_PEDIR_INFO]
    )


def registro_admin() -> RegistroHerramientas:
    """Registro exclusivo del especialista administrativo (analítica e inventario)."""
    return RegistroHerramientas(
        [
            HERRAMIENTA_REPORTE_ADMIN,
            HERRAMIENTA_VALOR_INVENTARIO,
            HERRAMIENTA_SIN_ROTACION,
            HERRAMIENTA_PEDIR_INFO,
        ]
    )
