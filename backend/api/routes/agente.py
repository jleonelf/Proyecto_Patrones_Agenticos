"""Rutas REST FastAPI para el Agente IA (`/agente/*`) con autenticación admin en backend."""

from __future__ import annotations

import hmac
import threading
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, Header, Query
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from agente.config_agente import ConfigAgente, cargar_config_agente
from agente.orquestador import AgenteTienda
from api.schemas_agente import (
    AdminVerificarRequest,
    AgenteEstadoResponse,
    AgenteMensajeRequest,
    AgenteMensajeResponse,
)
from src.config import config as config_yaml
from src.data.conexion import tienda_cargada

RAIZ_BACKEND = Path(__file__).resolve().parent.parent.parent

router = APIRouter(prefix="/agente", tags=["Agente IA"])

_LOCK_ORQUESTADOR = threading.Lock()
_ORQUESTADOR: Optional[AgenteTienda] = None


def obtener_orquestador() -> AgenteTienda:
    """Devuelve la instancia compartida de `AgenteTienda`."""
    global _ORQUESTADOR
    with _LOCK_ORQUESTADOR:
        if _ORQUESTADOR is None:
            _ORQUESTADOR = AgenteTienda(config=cargar_config_agente())
        return _ORQUESTADOR


def reiniciar_orquestador(
    nuevo_orquestador: Optional[AgenteTienda] = None,
) -> AgenteTienda:
    """Reemplaza o reinicia el orquestador (útil para inyección en pruebas sin red)."""
    global _ORQUESTADOR
    with _LOCK_ORQUESTADOR:
        _ORQUESTADOR = nuevo_orquestador or AgenteTienda(config=cargar_config_agente())
        return _ORQUESTADOR


def verificar_token_admin(
    token_recibido: Optional[str],
    config_agente: Optional[ConfigAgente] = None,
) -> bool:
    """Valida `X-Admin-Token` usando comparación de tiempo constante."""
    cfg = config_agente or cargar_config_agente()
    esperado = cfg.admin_token
    if not token_recibido or not esperado:
        return False
    return hmac.compare_digest(
        token_recibido.strip().encode("utf-8"),
        esperado.encode("utf-8"),
    )


@router.post(
    "/admin/verificar",
    summary="Verifica la credencial de administrador",
)
async def verificar_admin(
    solicitud: Optional[AdminVerificarRequest] = Body(default=None),
    x_admin_token: Optional[str] = Header(default=None, alias="X-Admin-Token"),
):
    """Valida la clave de administrador sin exponer tablas de usuarios."""
    token = x_admin_token or (solicitud.token if solicitud else None)
    if verificar_token_admin(token):
        return {"autorizado": True, "mensaje": "Acceso administrador verificado."}
    return JSONResponse(
        status_code=401,
        content={
            "autorizado": False,
            "error": "No autorizado",
            "detalle": "Clave de administrador incorrecta.",
        },
    )


@router.post(
    "/mensaje",
    response_model=AgenteMensajeResponse,
    summary="Envía una consulta al Agente IA",
)
async def enviar_mensaje_agente(
    solicitud: AgenteMensajeRequest,
    x_admin_token: Optional[str] = Header(default=None, alias="X-Admin-Token"),
):
    """Ejecuta el flujo completo del agente respetando el aislamiento Cliente/Admin."""
    orquestador = obtener_orquestador()

    if solicitud.rol == "admin" and not verificar_token_admin(x_admin_token, orquestador.config):
        traza_denegada = await run_in_threadpool(
            orquestador.registrar_acceso_denegado,
            solicitud.texto,
            solicitud.sesion_id,
            "Acceso administrador sin X-Admin-Token válido",
        )
        return JSONResponse(
            status_code=403,
            content={
                "error": "Acceso denegado",
                "detalle": "Acceso administrador denegado: se requiere un token X-Admin-Token válido.",
                "id_ejecucion": traza_denegada["id_ejecucion"],
                "ruta": traza_denegada["ruta"],
                "decision": traza_denegada["decision"],
            },
        )

    rol_efectivo = "admin" if solicitud.rol == "admin" else "cliente"
    traza = await run_in_threadpool(
        orquestador.atender,
        solicitud.texto,
        rol_efectivo,
        solicitud.sesion_id,
    )
    return traza


@router.get(
    "/trazas",
    summary="Lista las ejecuciones recientes del agente",
)
async def listar_trazas(
    limite: int = Query(default=20, ge=1, le=100),
) -> Dict[str, Any]:
    """Devuelve las últimas trazas guardadas en `agente_trazas.jsonl`."""
    orquestador = obtener_orquestador()
    trazas = orquestador.registro_trazas.listar(limite=limite)
    return {"total": len(trazas), "trazas": trazas}


@router.get(
    "/trazas/{id_ejecucion}",
    summary="Obtiene la traza completa de una ejecución",
)
async def obtener_traza(id_ejecucion: str):
    """Recupera el registro JSON íntegro de una ejecución por su `id_ejecucion`."""
    orquestador = obtener_orquestador()
    traza = orquestador.registro_trazas.obtener(id_ejecucion)
    if traza is None:
        return JSONResponse(
            status_code=404,
            content={
                "error": "No encontrado",
                "detalle": f"No se encontró la traza de ejecución '{id_ejecucion}'.",
            },
        )
    return traza


@router.get(
    "/estado",
    response_model=AgenteEstadoResponse,
    summary="Diagnóstico de disponibilidad del agente",
)
async def estado_agente() -> AgenteEstadoResponse:
    """Informa en tiempo real el estado de Gemini, modelo ML, detector OOD y BD."""
    orquestador = obtener_orquestador()
    cfg = cargar_config_agente()

    ruta_modelo_rel = config_yaml.get("artifacts", {}).get("model_path", "artifacts/modelo.joblib")
    ruta_ood_rel = config_yaml.get("artifacts", {}).get(
        "ood_detector_path", "artifacts/ood_detector.joblib"
    )

    modelo_ml_ok = (RAIZ_BACKEND / ruta_modelo_rel).is_file()
    ood_ok = (RAIZ_BACKEND / ruta_ood_rel).is_file()

    return AgenteEstadoResponse(
        llm_configurado=bool(cfg.api_key),
        modelo_llm=cfg.modelo,
        modelo_ml_disponible=modelo_ml_ok,
        ood_disponible=ood_ok,
        tienda_cargada=tienda_cargada(),
        admin_auth_activa=bool(cfg.admin_token),
        total_trazas=orquestador.registro_trazas.contar(),
    )
