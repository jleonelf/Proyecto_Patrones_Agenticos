"""Configuración central del Agente IA cargada desde variables de entorno (.env)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

RAIZ_BACKEND = Path(__file__).resolve().parent.parent


def _leer_entero(nombre: str, defecto: int) -> int:
    """Lee un entero positivo desde el entorno usando un valor por defecto seguro."""
    valor = os.getenv(nombre, "").strip()
    if not valor:
        return defecto
    try:
        parsed = int(valor)
        return parsed if parsed > 0 else defecto
    except ValueError:
        return defecto


@dataclass
class ConfigAgente:
    """Parámetros de ejecución, límites y seguridad del agente."""

    api_key: str
    modelo: str
    thinking_level: str
    admin_token: str
    max_vueltas: int
    max_herramientas: int
    max_tokens: int
    simular_fallo_prediccion: bool
    ruta_trazas: Path
    version_proyecto_base: str = "d6bd349"
    version_agente: str = "1.0.0"


def cargar_config_agente() -> ConfigAgente:
    """Carga el archivo backend/.env (si existe) y devuelve la configuración vigente."""
    ruta_env = RAIZ_BACKEND / ".env"
    if ruta_env.is_file():
        load_dotenv(ruta_env, override=False)

    ruta_trazas_env = os.getenv("AGENTE_RUTA_TRAZAS", "").strip()
    ruta_trazas = Path(ruta_trazas_env) if ruta_trazas_env else RAIZ_BACKEND / "logs" / "agente_trazas.jsonl"

    thinking_env = os.getenv("GEMINI_THINKING_LEVEL")
    thinking_level = "minimal" if thinking_env is None else thinking_env.strip().lower()

    return ConfigAgente(
        api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        modelo=os.getenv("GEMINI_MODELO", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite",
        thinking_level=thinking_level,
        admin_token=os.getenv("AGENTE_ADMIN_TOKEN", "admin-aura-2026").strip() or "admin-aura-2026",
        max_vueltas=_leer_entero("AGENTE_MAX_VUELTAS", 4),
        max_herramientas=_leer_entero("AGENTE_MAX_HERRAMIENTAS", 6),
        max_tokens=_leer_entero("AGENTE_MAX_TOKENS", 384),
        simular_fallo_prediccion=os.getenv("SIMULAR_FALLO_PREDICCION", "0").strip() == "1",
        ruta_trazas=ruta_trazas,
    )
