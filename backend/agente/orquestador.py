"""Orquestador central (`AgenteTienda`) que integra Tool Use (ML + negocio), Router y trazas."""

from __future__ import annotations

import json
import threading
from datetime import datetime
from typing import Any, Callable

from src.data.inventario import datos_tienda

from agente.cliente_llm import ClienteGemini
from agente.config_agente import ConfigAgente, cargar_config_agente
from agente.enrutador import Enrutador
from agente.especialista import SISTEMA_ADMIN, SISTEMA_CLIENTE, Especialista
from agente.herramientas import (
    registro_admin,
    registro_cliente,
    registro_prediccion,
)
from agente.registro import RegistroTrazas


class AgenteTienda:
    """Coordina el flujo completo del agente desde la clasificación ML hasta el log JSONL."""

    def __init__(
        self,
        config: ConfigAgente | None = None,
        cliente_factory: Callable[[ConfigAgente, str], Any] | None = None,
        registro_trazas: RegistroTrazas | None = None,
    ) -> None:
        self.config = config or cargar_config_agente()
        self.cliente_factory = cliente_factory
        self.registro_trazas = registro_trazas or RegistroTrazas(self.config.ruta_trazas)
        self.enrutador = Enrutador()
        self._sesiones: dict[str, dict[str, Any]] = {}
        self._lock_sesion = threading.Lock()

    def _crear_cliente(self, nombre_especialista: str) -> Any:
        if self.cliente_factory is not None:
            return self.cliente_factory(self.config, nombre_especialista)
        return ClienteGemini(self.config)

    def _obtener_sesion(self, sesion_id: str | None) -> dict[str, Any] | None:
        if not sesion_id:
            return None
        with self._lock_sesion:
            actual = self._sesiones.get(sesion_id)
            if actual is None:
                return None
            return {
                "esperando_dato": actual.get("esperando_dato", False),
                "ultimo_especialista": actual.get("ultimo_especialista"),
                "campos_faltantes": list(actual.get("campos_faltantes", [])),
                "consulta_pendiente": actual.get("consulta_pendiente"),
                "turnos": list(actual.get("turnos", [])),
            }

    def _actualizar_sesion(
        self,
        sesion_id: str | None,
        *,
        texto: str,
        respuesta: str,
        ruta_nombre: str,
        decision: str,
        campos_faltantes: list[str],
    ) -> bool:
        if not sesion_id:
            return decision == "pedir_informacion"

        with self._lock_sesion:
            sesion = self._sesiones.setdefault(
                sesion_id,
                {
                    "esperando_dato": False,
                    "ultimo_especialista": None,
                    "campos_faltantes": [],
                    "consulta_pendiente": None,
                    "turnos": [],
                },
            )
            turnos = sesion["turnos"]
            turnos.append({"rol": "usuario", "texto": texto})
            turnos.append({"rol": "agente", "texto": respuesta})
            if len(turnos) > 12:
                sesion["turnos"] = turnos[-12:]

            if decision == "pedir_informacion" and ruta_nombre in {
                "especialista_cliente",
                "especialista_admin",
            }:
                sesion["esperando_dato"] = True
                sesion["ultimo_especialista"] = ruta_nombre
                sesion["campos_faltantes"] = list(campos_faltantes)
                sesion["consulta_pendiente"] = texto
            elif ruta_nombre in {"especialista_cliente", "especialista_admin"}:
                sesion["esperando_dato"] = False
                sesion["ultimo_especialista"] = ruta_nombre
                sesion["campos_faltantes"] = []
                sesion["consulta_pendiente"] = None
            else:
                sesion["esperando_dato"] = False
                sesion["campos_faltantes"] = []
                sesion["consulta_pendiente"] = None

            return bool(sesion["esperando_dato"])

    def _respuesta_conversacional(self, intencion: str) -> str:
        tienda = datos_tienda()
        nombre_tienda = tienda["nombre"] if tienda else "Atelier Andino"
        if intencion == "despedida":
            return (
                f"¡Gracias por visitar {nombre_tienda}! Si necesitas consultar tallas, precios o "
                "políticas de envío más adelante, aquí estaré."
            )
        return (
            f"¡Hola! Bienvenido a {nombre_tienda}. Puedo ayudarte a consultar disponibilidad de "
            "prendas, tallas, precios, recomendaciones y políticas de envíos o devoluciones."
        )

    def _construir_traza(
        self,
        *,
        id_ejecucion: str,
        sesion_id: str | None,
        rol: str,
        entrada: str,
        clasificacion_ml: dict[str, Any] | None,
        ruta: dict[str, str],
        especialista: str | None,
        herramientas: list[dict[str, Any]],
        decision: str,
        errores: list[str],
        respuesta: str,
        uso_llm: dict[str, Any],
        esperando_dato: bool = False,
        campos_faltantes: list[str] | None = None,
    ) -> dict[str, Any]:
        return {
            "id_ejecucion": id_ejecucion,
            "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
            "sesion_id": sesion_id,
            "rol": rol,
            "entrada": entrada,
            "clasificacion_ml": clasificacion_ml,
            "ruta": ruta,
            "especialista": especialista,
            "herramientas": herramientas,
            "decision": decision,
            "errores": errores,
            "respuesta": respuesta,
            "esperando_dato": esperando_dato,
            "campos_faltantes": campos_faltantes or [],
            "uso_llm": uso_llm,
            "version": {
                "proyecto_base": self.config.version_proyecto_base,
                "agente": self.config.version_agente,
            },
        }

    def registrar_acceso_denegado(
        self,
        texto: str,
        sesion_id: str | None = None,
        motivo_error: str = "Acceso administrador sin X-Admin-Token válido",
    ) -> dict[str, Any]:
        """Registra en JSONL un intento de acceso administrativo no autenticado."""
        id_ejecucion = self.registro_trazas.generar_id()
        traza = self._construir_traza(
            id_ejecucion=id_ejecucion,
            sesion_id=sesion_id,
            rol="cliente",
            entrada=texto,
            clasificacion_ml=None,
            ruta={
                "nombre": "denegado_rol",
                "motivo": "Solicitud con rol 'admin' rechazada por falta de credencial X-Admin-Token válida",
            },
            especialista=None,
            herramientas=[],
            decision="denegado_rol",
            errores=[motivo_error],
            respuesta="Acceso administrador denegado: se requiere un token X-Admin-Token válido.",
            uso_llm={"modelo": self.config.modelo, "llamadas": 0, "tokens_entrada": 0, "tokens_salida": 0},
        )
        self.registro_trazas.guardar(traza)
        return traza

    def atender(
        self,
        texto: str,
        rol: str = "cliente",
        sesion_id: str | None = None,
    ) -> dict[str, Any]:
        """Ejecuta el ciclo completo: Tool ML -> Router -> Especialista -> JSONL."""
        id_ejecucion = self.registro_trazas.generar_id()
        uso_cero = {
            "modelo": self.config.modelo,
            "llamadas": 0,
            "tokens_entrada": 0,
            "tokens_salida": 0,
        }

        # Paso 0 obligatorio: clasificar_intencion con el modelo congelado del 1er parcial
        reg_ml = registro_prediccion()
        contenido_ml, error_ml, duracion_ml = reg_ml.ejecutar(
            "clasificar_intencion", {"texto": texto}
        )

        if error_ml:
            paso_ml = {
                "paso": 0,
                "nombre": "clasificar_intencion",
                "argumentos": {"texto": texto},
                "es_error": True,
                "duracion_ms": duracion_ml,
                "resumen_resultado": contenido_ml[:160],
            }
            traza = self._construir_traza(
                id_ejecucion=id_ejecucion,
                sesion_id=sesion_id,
                rol=rol,
                entrada=texto,
                clasificacion_ml=None,
                ruta={
                    "nombre": "error_prediccion",
                    "motivo": "Fallo fail-closed en el servicio de clasificación del primer parcial",
                },
                especialista=None,
                herramientas=[paso_ml],
                decision="error_servicio",
                errores=[contenido_ml],
                respuesta=(
                    "El servicio de clasificación de intenciones no está disponible en este momento. "
                    "Por favor intenta nuevamente en unos minutos."
                ),
                uso_llm=uso_cero,
            )
            self.registro_trazas.guardar(traza)
            return traza

        clasificacion_ml = json.loads(contenido_ml)
        estado_ood = "aceptada" if clasificacion_ml.get("confianza_suficiente") else "rechazada"
        prob_pct = float(clasificacion_ml.get("probabilidad", 0.0)) * 100
        paso_ml = {
            "paso": 0,
            "nombre": "clasificar_intencion",
            "argumentos": {"texto": texto},
            "es_error": False,
            "duracion_ms": duracion_ml,
            "resumen_resultado": (
                f"{clasificacion_ml.get('intencion')} ({prob_pct:.1f}%, OOD={estado_ood})"
            ),
        }
        herramientas = [paso_ml]

        # Paso 1: Patrón 07 · Router determinista
        sesion_actual = self._obtener_sesion(sesion_id)
        ruta = self.enrutador.decidir(clasificacion_ml, rol, sesion_actual)
        ruta_dict = {"nombre": ruta.nombre, "motivo": ruta.motivo}

        # Paso 2: Ejecución según ruta
        if ruta.nombre == "fuera_de_alcance":
            respuesta = (
                "Tu consulta está fuera del alcance de la tienda. Puedo ayudarte con disponibilidad "
                "de prendas, precios, tallas, recomendaciones, políticas de envíos/devoluciones y "
                "reportes administrativos autorizados."
            )
            decision = "fuera_de_alcance"
            errores: list[str] = []
            uso_llm = uso_cero
            especialista_nombre: str | None = None
            campos_faltantes: list[str] = []

        elif ruta.nombre == "conversacional":
            respuesta = self._respuesta_conversacional(str(clasificacion_ml.get("intencion", "saludo")))
            decision = "responder"
            errores = []
            uso_llm = uso_cero
            especialista_nombre = None
            campos_faltantes = []

        elif ruta.nombre == "denegado_rol":
            respuesta = (
                "Esta consulta requiere privilegios de administrador autenticados. En modo cliente "
                "solo puedes consultar catálogo, tallas, precios y políticas de la tienda."
            )
            decision = "denegado_rol"
            errores = []
            uso_llm = uso_cero
            especialista_nombre = None
            campos_faltantes = []

        else:
            especialista_nombre = ruta.nombre
            if ruta.nombre == "especialista_admin":
                sistema = SISTEMA_ADMIN
                reg_esp = registro_admin()
            else:
                sistema = SISTEMA_CLIENTE
                reg_esp = registro_cliente()

            try:
                cliente = self._crear_cliente(especialista_nombre)
                especialista = Especialista(
                    nombre=especialista_nombre,
                    sistema=sistema,
                    registro=reg_esp,
                    cliente=cliente,
                    max_vueltas=self.config.max_vueltas,
                    max_herramientas=self.config.max_herramientas,
                )
                resultado = especialista.atender(
                    texto,
                    clasificacion_ml,
                    sesion=sesion_actual,
                    paso_inicial=1,
                )
                herramientas.extend(resultado.pasos_herramientas)
                respuesta = resultado.respuesta
                decision = resultado.decision
                errores = resultado.errores
                uso_llm = resultado.uso_llm or uso_cero
                campos_faltantes = resultado.campos_faltantes
            except Exception as exc:
                msg_err = f"Error al consultar el modelo de lenguaje ({type(exc).__name__}): {exc}"
                respuesta = (
                    "El servicio de razonamiento del agente no está disponible en este momento. "
                    "Verifica la configuración de GEMINI_API_KEY o intenta nuevamente más tarde."
                )
                decision = "error_servicio"
                errores = [msg_err]
                uso_llm = uso_cero
                campos_faltantes = []

        # Paso 3: Actualizar sesión y persistir traza JSONL
        esperando_dato = self._actualizar_sesion(
            sesion_id,
            texto=texto,
            respuesta=respuesta,
            ruta_nombre=ruta.nombre,
            decision=decision,
            campos_faltantes=campos_faltantes,
        )

        traza = self._construir_traza(
            id_ejecucion=id_ejecucion,
            sesion_id=sesion_id,
            rol=rol,
            entrada=texto,
            clasificacion_ml=clasificacion_ml,
            ruta=ruta_dict,
            especialista=especialista_nombre,
            herramientas=herramientas,
            decision=decision,
            errores=errores,
            respuesta=respuesta,
            uso_llm=uso_llm,
            esperando_dato=esperando_dato,
            campos_faltantes=campos_faltantes,
        )
        self.registro_trazas.guardar(traza)
        return traza
