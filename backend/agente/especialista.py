"""Patrón 01 · Tool Use acotado en bucle para los especialistas Cliente y Admin."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from agente.herramientas import RegistroHerramientas


SISTEMA_CLIENTE = (
    "Especialista de ventas de la tienda. Responde en español, breve y directo, usando solo datos "
    "reales de `buscar_productos` o `consultar_politica` (incluye SKU, stock y precio en Bs). "
    "Si falta la prenda/categoría para consultar stock, precio o tallas, llama a "
    "`pedir_informacion` sin adivinar."
)

SISTEMA_ADMIN = (
    "Analista ejecutivo exclusivo de administradores. Responde en español y conciso con cifras "
    "reales de `obtener_reporte_admin`, `consultar_valor_inventario` y "
    "`consultar_productos_sin_rotacion` (combina herramientas si el pedido es integral). "
    "Si el pedido es ambiguo, llama a `pedir_informacion`."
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
        entidades = {k: v for k, v in (clasificacion_ml.get("entidades") or {}).items() if v}
        entidades_txt = (
            json.dumps(entidades, ensure_ascii=False, separators=(",", ":"))
            if entidades
            else "ninguna"
        )

        turnos = (sesion or {}).get("turnos", [])
        if turnos:
            lineas = [f"- {t['rol']}: {str(t['texto'])[:120]}" for t in turnos[-2:]]
            if sesion and sesion.get("esperando_dato") and sesion.get("consulta_pendiente"):
                lineas.append(f"- Pendiente: {str(sesion['consulta_pendiente'])[:120]}")
            resumen_historial = "\n" + "\n".join(lineas)
        else:
            resumen_historial = "ninguno"

        return (
            f"ML: intencion={intencion} ({probabilidad:.1%}) | entidades={entidades_txt}\n"
            f"Historial: {resumen_historial}\n"
            f"Consulta: {texto}"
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
