"""Adaptador del proveedor LLM (Google Gemini Interactions API) y doble de pruebas sin red."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from google import genai

from agente.config_agente import ConfigAgente


@dataclass
class LlamadaFuncion:
    """Representa una solicitud de herramienta devuelta por el modelo LLM."""

    id: str
    nombre: str
    argumentos: dict[str, Any] = field(default_factory=dict)


@dataclass
class RespuestaLLM:
    """Respuesta normalizada de un turno LLM independiente del proveedor."""

    texto: str = ""
    llamadas: list[LlamadaFuncion] = field(default_factory=list)
    interaction_id: str | None = None
    tokens_entrada: int = 0
    tokens_salida: int = 0
    modelo: str = ""


@dataclass
class UsoLLM:
    """Acumulador de llamadas y tokens consumidos durante una ejecución."""

    modelo: str = ""
    llamadas: int = 0
    tokens_entrada: int = 0
    tokens_salida: int = 0

    def registrar(self, modelo: str, tokens_entrada: int, tokens_salida: int) -> None:
        if modelo:
            self.modelo = modelo
        self.llamadas += 1
        self.tokens_entrada += max(0, int(tokens_entrada))
        self.tokens_salida += max(0, int(tokens_salida))

    def a_dict(self) -> dict[str, Any]:
        return {
            "modelo": self.modelo,
            "llamadas": self.llamadas,
            "tokens_entrada": self.tokens_entrada,
            "tokens_salida": self.tokens_salida,
        }


class ClienteGemini:
    """Cliente real de Google Gemini mediante `google-genai` Interactions API."""

    def __init__(self, config: ConfigAgente) -> None:
        self.config = config
        self.uso = UsoLLM(modelo=config.modelo)
        self._client = genai.Client(api_key=config.api_key) if config.api_key else None

    def completar(
        self,
        entrada: str | list[dict[str, Any]],
        *,
        sistema: str,
        herramientas: list[dict[str, Any]],
        previous_interaction_id: str | None = None,
    ) -> RespuestaLLM:
        if self._client is None:
            raise RuntimeError(
                "GEMINI_API_KEY no está configurada en backend/.env ni en las variables de entorno."
            )

        generation_config: dict[str, Any] = {"max_output_tokens": self.config.max_tokens}
        if self.config.thinking_level:
            generation_config["thinking_level"] = self.config.thinking_level

        kwargs: dict[str, Any] = {
            "model": self.config.modelo,
            "input": entrada,
            "system_instruction": sistema,
            "generation_config": generation_config,
        }
        if herramientas:
            kwargs["tools"] = herramientas
        if previous_interaction_id:
            kwargs["previous_interaction_id"] = previous_interaction_id

        interaction = self._client.interactions.create(**kwargs)

        llamadas: list[LlamadaFuncion] = []
        for step in getattr(interaction, "steps", None) or []:
            if getattr(step, "type", None) == "function_call":
                llamadas.append(
                    LlamadaFuncion(
                        id=str(getattr(step, "id", "")),
                        nombre=str(getattr(step, "name", "")),
                        argumentos=dict(getattr(step, "arguments", None) or {}),
                    )
                )

        texto = (getattr(interaction, "output_text", None) or "").strip()
        usage = getattr(interaction, "usage", None)
        t_in = int(
            getattr(usage, "total_input_tokens", None)
            or getattr(usage, "input_tokens", None)
            or 0
        )
        t_out = int(
            getattr(usage, "total_output_tokens", None)
            or getattr(usage, "output_tokens", None)
            or 0
        )
        self.uso.registrar(self.config.modelo, t_in, t_out)

        return RespuestaLLM(
            texto=texto,
            llamadas=llamadas,
            interaction_id=getattr(interaction, "id", None),
            tokens_entrada=t_in,
            tokens_salida=t_out,
            modelo=self.config.modelo,
        )


class ClienteGuion:
    """Doble de pruebas determinista sin red que implementa la misma interfaz que ClienteGemini."""

    def __init__(
        self,
        respuestas: list[RespuestaLLM],
        modelo: str = "guion-test",
    ) -> None:
        self._respuestas = list(respuestas)
        self._indice = 0
        self.modelo = modelo
        self.uso = UsoLLM(modelo=modelo)
        self.llamadas: list[dict[str, Any]] = []

    def completar(
        self,
        entrada: str | list[dict[str, Any]],
        *,
        sistema: str,
        herramientas: list[dict[str, Any]],
        previous_interaction_id: str | None = None,
    ) -> RespuestaLLM:
        self.llamadas.append(
            {
                "entrada": entrada,
                "sistema": sistema,
                "herramientas": herramientas,
                "previous_interaction_id": previous_interaction_id,
            }
        )
        if not self._respuestas:
            resp = RespuestaLLM(texto="Sin respuestas configuradas en ClienteGuion.", modelo=self.modelo)
        elif self._indice < len(self._respuestas):
            resp = self._respuestas[self._indice]
            self._indice += 1
        else:
            resp = self._respuestas[-1]

        modelo_resp = resp.modelo or self.modelo
        self.uso.registrar(modelo_resp, resp.tokens_entrada, resp.tokens_salida)
        return RespuestaLLM(
            texto=resp.texto,
            llamadas=list(resp.llamadas),
            interaction_id=resp.interaction_id or f"guion-int-{len(self.llamadas)}",
            tokens_entrada=resp.tokens_entrada,
            tokens_salida=resp.tokens_salida,
            modelo=modelo_resp,
        )
