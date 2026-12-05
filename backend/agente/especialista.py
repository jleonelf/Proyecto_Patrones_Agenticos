"""Patrón 01 · Tool Use acotado en bucle para los especialistas Cliente y Admin."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from agente.herramientas import RegistroHerramientas


SISTEMA_CLIENTE = (
    "Eres el especialista de atención al cliente de la tienda de ropa. Responde en español, "
    "de forma breve y verificable. Nunca inventes precios, tallas, stock ni políticas: usa siempre "
    "`buscar_productos` o `consultar_politica`. Si el usuario pregunta por disponibilidad, precio o "
    "tallas sin indicar qué prenda o categoría busca (por ejemplo solo dice '¿tienen en talla M?' o "
    "'¿cuánto cuesta?'), NO adivines ni listes todo el catálogo: llama a la herramienta "
    "`pedir_informacion` indicando los campos faltantes y una pregunta clara. Incluye SKU, stock y "
    "precios en Bs tal como vienen de la herramienta."
)

SISTEMA_ADMIN = (
    "Eres el especialista de analítica ejecutiva e inventario exclusivo para administradores de la "
    "tienda de ropa. Responde en español con cifras reales obtenidas únicamente mediante "
    "`obtener_reporte_admin`, `consultar_valor_inventario` y `consultar_productos_sin_rotacion`. "
    "Puedes combinar varias herramientas en el mismo turno o en turnos consecutivos cuando el "
    "administrador pida un análisis integral (por ejemplo stock bajo + valor del inventario + "
    "prendas sin rotación o ventas por categoría/fecha). Si la solicitud es demasiado ambigua y no "
    "precisa qué métrica o reporte necesita, llama a `pedir_informacion`."
)


def _resumir_herramienta(nombre: str, contenido: str, es_error: bool) -> str:
    """Construye un resumen corto legible para la traza web y el registro JSONL."""
    if es_error:
        return contenido[:140]
    try:
        datos = json.loads(contenido)
    except Exception:
        return contenido[:140]

    if not isinstance(datos, dict):
        return str(datos)[:140]

    if nombre == "buscar_productos":
        total = datos.get("total_encontrados", 0)
        return f"{total} producto(s) encontrado(s) en catálogo"
    if nombre == "consultar_politica":
        return f"Políticas oficiales de {datos.get('tienda', 'la tienda')}"
    if nombre == "obtener_reporte_admin":
        return f"Reporte '{datos.get('tipo_reporte', 'admin')}' generado con datos reales"
    if nombre == "consultar_valor_inventario":
        valor = datos.get("valor_inventario_bs", 0)
        unidades = datos.get("unidades_en_stock", 0)
        return f"{unidades} unidades en stock · Valor total Bs {valor}"
    if nombre == "consultar_productos_sin_rotacion":
        total = datos.get("total_sin_rotacion", 0)
        capital = datos.get("capital_inmovilizado_bs", 0)
        return f"{total} prenda(s) sin rotación · Capital Bs {capital}"
    if nombre == "pedir_informacion":
        campos = ", ".join(datos.get("campos_faltantes", []))
        return f"Solicita aclaración ({campos})"
    return contenido[:140]


@dataclass
class ResultadoEspecialista:
    """Resultado consolidado de la ejecución de un especialista."""

    respuesta: str
    decision: str
    pasos_herramientas: list[dict[str, Any]] = field(default_factory=list)
    errores: list[str] = field(default_factory=list)
    campos_faltantes: list[str] = field(default_factory=list)
    uso_llm: dict[str, Any] = field(default_factory=dict)


class Especialista:
    """Ejecuta un ciclo acotado de Tool Use contra Google Gemini o ClienteGuion."""

    def __init__(
        self,
        nombre: str,
        sistema: str,
        registro: RegistroHerramientas,
        cliente: Any,
        max_vueltas: int = 4,
        max_herramientas: int = 6,
    ) -> None:
        self.nombre = nombre
        self.sistema = sistema
        self.registro = registro
        self.cliente = cliente
        self.max_vueltas = max_vueltas
        self.max_herramientas = max_herramientas

    @staticmethod
    def _construir_entrada_inicial(
        texto: str,
        clasificacion_ml: dict[str, Any],
        sesion: dict[str, Any] | None,
    ) -> str:
        intencion = clasificacion_ml.get("intencion", "desconocido")
        probabilidad = float(clasificacion_ml.get("probabilidad", 0.0))
        entidades = clasificacion_ml.get("entidades", {})

        turnos = (sesion or {}).get("turnos", [])
        if turnos:
            lineas = [f"- {t['rol']}: {t['texto']}" for t in turnos[-4:]]
            if sesion and sesion.get("esperando_dato") and sesion.get("consulta_pendiente"):
                lineas.append(f"- Consulta pendiente por aclarar: {sesion['consulta_pendiente']}")
            resumen_historial = "\n" + "\n".join(lineas)
        else:
            resumen_historial = "ninguno"

        return (
            "Contexto del clasificador del sistema (Primer Parcial):\n"
            f"- Intención predicha: {intencion} (confianza: {probabilidad:.1%})\n"
            f"- Entidades detectadas: {json.dumps(entidades, ensure_ascii=False)}\n"
            f"- Historial reciente de sesión: {resumen_historial}\n\n"
            f"Consulta del usuario: {texto}"
        )

    def atender(
        self,
        texto: str,
        clasificacion_ml: dict[str, Any],
        sesion: dict[str, Any] | None = None,
        paso_inicial: int = 1,
    ) -> ResultadoEspecialista:
        entrada_actual: str | list[dict[str, Any]] = self._construir_entrada_inicial(
            texto, clasificacion_ml, sesion
        )
        prev_id: str | None = None
        pasos: list[dict[str, Any]] = []
        errores: list[str] = []
        herramientas_usadas = 0
        paso_actual = paso_inicial
        declaraciones = self.registro.a_gemini()

        for _ in range(1, self.max_vueltas + 1):
            respuesta_llm = self.cliente.completar(
                entrada_actual,
                sistema=self.sistema,
                herramientas=declaraciones,
                previous_interaction_id=prev_id,
            )

            if not respuesta_llm.llamadas:
                texto_final = respuesta_llm.texto.strip() or (
                    "No se pudo generar una respuesta con los datos disponibles."
                )
                return ResultadoEspecialista(
                    respuesta=texto_final,
                    decision="responder",
                    pasos_herramientas=pasos,
                    errores=errores,
                    uso_llm=self.cliente.uso.a_dict(),
                )

            resultados_turno: list[dict[str, Any]] = []
            for llamada in respuesta_llm.llamadas:
                if herramientas_usadas >= self.max_herramientas:
                    return ResultadoEspecialista(
                        respuesta=(
                            "Se alcanzó el límite máximo de ejecuciones de herramientas para esta "
                            "consulta. Por favor reformula tu solicitud de forma más específica."
                        ),
                        decision="tope_alcanzado",
                        pasos_herramientas=pasos,
                        errores=errores,
                        uso_llm=self.cliente.uso.a_dict(),
                    )

                herramientas_usadas += 1
                contenido, es_error, duracion_ms = self.registro.ejecutar(
                    llamada.nombre, llamada.argumentos
                )
                pasos.append(
                    {
                        "paso": paso_actual,
                        "nombre": llamada.nombre,
                        "argumentos": dict(llamada.argumentos),
                        "es_error": es_error,
                        "duracion_ms": duracion_ms,
                        "resumen_resultado": _resumir_herramienta(
                            llamada.nombre, contenido, es_error
                        ),
                    }
                )
                paso_actual += 1

                if es_error:
                    errores.append(contenido)

                if llamada.nombre == "pedir_informacion" and not es_error:
                    datos_pedir = json.loads(contenido)
                    return ResultadoEspecialista(
                        respuesta=datos_pedir["pregunta"],
                        decision="pedir_informacion",
                        pasos_herramientas=pasos,
                        errores=errores,
                        campos_faltantes=list(datos_pedir["campos_faltantes"]),
                        uso_llm=self.cliente.uso.a_dict(),
                    )

                bloque: dict[str, Any] = {
                    "type": "function_result",
                    "call_id": llamada.id,
                    "name": llamada.nombre,
                    "result": [{"type": "text", "text": contenido}],
                }
                if es_error:
                    bloque["is_error"] = True
                resultados_turno.append(bloque)

            entrada_actual = resultados_turno
            prev_id = respuesta_llm.interaction_id

        return ResultadoEspecialista(
            respuesta=(
                "Se alcanzó el límite máximo de iteraciones del especialista sin concluir una "
                "respuesta final. Por favor intenta con una consulta más puntual."
            ),
            decision="tope_alcanzado",
            pasos_herramientas=pasos,
            errores=errores,
            uso_llm=self.cliente.uso.a_dict(),
        )
