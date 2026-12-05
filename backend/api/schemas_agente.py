"""Esquemas Pydantic de entrada y salida para los endpoints REST `/agente/*`."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator


class AgenteMensajeRequest(BaseModel):
    """Solicitud de consulta al agente IA."""

    texto: str = Field(
        ...,
        description="Consulta en español (entre 3 y 500 caracteres).",
        examples=["¿Tienen jeans negros en talla 32 y cuánto cuestan?"],
    )
    rol: Literal["cliente", "admin"] = Field(
        default="cliente",
        description="Perfil solicitante: 'cliente' o 'admin' (requiere X-Admin-Token válido).",
    )
    sesion_id: Optional[str] = Field(
        default=None,
        max_length=64,
        description="Identificador opcional de sesión para continuidad en aclaraciones.",
    )

    @field_validator("texto")
    @classmethod
    def validar_texto(cls, valor: str) -> str:
        limpio = valor.strip()
        if not limpio or len(limpio) < 3:
            raise ValueError("El texto debe contener al menos 3 caracteres no vacíos.")
        if len(limpio) > 500:
            raise ValueError("El texto excede el límite máximo permitido de 500 caracteres.")
        return limpio


class AdminVerificarRequest(BaseModel):
    """Cuerpo opcional para validar el token administrativo desde la web."""

    token: Optional[str] = Field(default=None, max_length=128)


class PasoHerramientaResponse(BaseModel):
    """Registro individual de una herramienta ejecutada en el flujo."""

    paso: int
    nombre: str
    argumentos: Dict[str, Any] = Field(default_factory=dict)
    es_error: bool = False
    duracion_ms: int = 0
    resumen_resultado: str = ""


class RutaAgenteResponse(BaseModel):
    """Decisión de enrutamiento del Patrón 07 (Router y Especialistas)."""

    nombre: str
    motivo: str


class UsoLLMResponse(BaseModel):
    """Resumen de consumo del proveedor LLM."""

    modelo: str
    llamadas: int = 0
    tokens_entrada: int = 0
    tokens_salida: int = 0


class AgenteMensajeResponse(BaseModel):
    """Respuesta completa estructurada del agente con trazabilidad."""

    id_ejecucion: str
    timestamp: str
    sesion_id: Optional[str] = None
    rol: str
    entrada: str
    clasificacion_ml: Optional[Dict[str, Any]] = None
    ruta: RutaAgenteResponse
    especialista: Optional[str] = None
    herramientas: List[PasoHerramientaResponse] = Field(default_factory=list)
    decision: str
    errores: List[str] = Field(default_factory=list)
    respuesta: str
    esperando_dato: bool = False
    campos_faltantes: List[str] = Field(default_factory=list)
    uso_llm: UsoLLMResponse
    version: Dict[str, str] = Field(default_factory=dict)


class AgenteEstadoResponse(BaseModel):
    """Estado operativo en vivo de los componentes del agente."""

    llm_configurado: bool
    modelo_llm: str
    modelo_ml_disponible: bool
    ood_disponible: bool
    tienda_cargada: bool
    admin_auth_activa: bool
    total_trazas: int = 0
