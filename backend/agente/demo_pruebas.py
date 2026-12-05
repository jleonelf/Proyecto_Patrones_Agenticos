"""Ejecución reproducible de los 6 escenarios de prueba (C1 a C6) y generación de evidencias JSON.

Uso (desde `backend/`):
  - Con Google Gemini real (requiere GEMINI_API_KEY en `backend/.env`):
      .venv/Scripts/python.exe -m agente.demo_pruebas
  - Sin clave de API (usa `ClienteGuion` solo para los turnos LLM de C1-C3; ML, OOD, BD y C4-C6 reales):
      .venv/Scripts/python.exe -m agente.demo_pruebas --simulado
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

RAIZ_BACKEND = Path(__file__).resolve().parent.parent
RAIZ_PROYECTO = RAIZ_BACKEND.parent
if str(RAIZ_BACKEND) not in sys.path:
    sys.path.insert(0, str(RAIZ_BACKEND))
if str(RAIZ_PROYECTO) not in sys.path:
    sys.path.insert(0, str(RAIZ_PROYECTO))

from agente.cliente_llm import ClienteGuion, LlamadaFuncion, RespuestaLLM  # noqa: E402
from agente.config_agente import ConfigAgente, cargar_config_agente  # noqa: E402
from agente.orquestador import AgenteTienda  # noqa: E402
from api.main import app  # noqa: E402
from api.routes.agente import reiniciar_orquestador  # noqa: E402
from database.seed_demo import poblar_demo  # noqa: E402


def _cliente_guion_por_caso(caso: str, modelo_etiqueta: str) -> ClienteGuion:
    """Construye guiones deterministas que ejecutan las herramientas reales sobre la BD."""
    if caso == "C1":
        return ClienteGuion(
            [
                RespuestaLLM(
                    llamadas=[
                        LlamadaFuncion(
                            id="call-c1-1",
                            nombre="buscar_productos",
                            argumentos={"producto": "jeans", "color": "negro", "talla": "32"},
                        )
                    ],
                    tokens_entrada=310,
                    tokens_salida=28,
                    modelo=modelo_etiqueta,
                ),
                RespuestaLLM(
                    texto=(
                        "Sí, contamos con Jean Slim Negro en talla 32 (SKU JN-NEG-32): "
                        "8 unidades disponibles a Bs 220.0."
                    ),
                    tokens_entrada=420,
                    tokens_salida=42,
                    modelo=modelo_etiqueta,
                ),
            ],
            modelo=modelo_etiqueta,
        )

    if caso == "C2":
        return ClienteGuion(
            [
                RespuestaLLM(
                    llamadas=[
                        LlamadaFuncion(
                            id="call-c2-1",
                            nombre="obtener_reporte_admin",
                            argumentos={"tipo_reporte": "stock_bajo", "umbral_stock": 5},
                        ),
                        LlamadaFuncion(
                            id="call-c2-2",
                            nombre="consultar_valor_inventario",
                            argumentos={},
                        ),
                        LlamadaFuncion(
                            id="call-c2-3",
                            nombre="consultar_productos_sin_rotacion",
                            argumentos={"limite": 10},
                        ),
                    ],
                    tokens_entrada=460,
                    tokens_salida=68,
                    modelo=modelo_etiqueta,
                ),
                RespuestaLLM(
                    texto=(
                        "Resumen ejecutivo del inventario: (1) Stock bajo (<=5): "
                        "Chaqueta de Cuero Clásica (CH-CUE-L, 1 u.), Jean Slim Negro t.34 (JN-NEG-34, 2 u.), "
                        "Vestido Midi Seda (VS-ROJ-S, 3 u.) y Vestido Cóctel Negro (VS-NEG-M, 5 u.). "
                        "(2) Valor total del inventario: Bs 14.385,00 (80 unidades en 12 SKUs). "
                        "(3) Prendas sin rotación (0 ventas): CH-DEN-M, VS-NEG-M y FD-BEI-S "
                        "(capital inmovilizado: Bs 4.525,00)."
                    ),
                    tokens_entrada=690,
                    tokens_salida=105,
                    modelo=modelo_etiqueta,
                ),
            ],
            modelo=modelo_etiqueta,
        )

    if caso == "C3_T1":
        return ClienteGuion(
            [
                RespuestaLLM(
                    llamadas=[
                        LlamadaFuncion(
                            id="call-c3-1",
                            nombre="pedir_informacion",
                            argumentos={
                                "campos_faltantes": ["producto"],
                                "pregunta": "¿Qué tipo de prenda buscas en talla M (por ejemplo polera, camisa, chaqueta o vestido)?",
                            },
                        )
                    ],
                    tokens_entrada=280,
                    tokens_salida=36,
                    modelo=modelo_etiqueta,
                )
            ],
            modelo=modelo_etiqueta,
        )

    if caso == "C3_T2":
        return ClienteGuion(
            [
                RespuestaLLM(
                    llamadas=[
                        LlamadaFuncion(
                            id="call-c3-2",
                            nombre="buscar_productos",
                            argumentos={"producto": "polera", "color": "blanco", "talla": "M"},
                        )
                    ],
                    tokens_entrada=330,
                    tokens_salida=30,
                    modelo=modelo_etiqueta,
                ),
                RespuestaLLM(
                    texto=(
                        "Tenemos Polera Básica Algodón en talla M y color blanco (SKU PL-BLA-M): "
                        "14 unidades disponibles a Bs 85.0."
                    ),
                    tokens_entrada=440,
                    tokens_salida=38,
                    modelo=modelo_etiqueta,
                ),
            ],
            modelo=modelo_etiqueta,
        )

    raise ValueError(f"Caso sin guion configurado: {caso}")


def ejecutar_escenarios(simulado: bool = False) -> dict[str, Any]:
    """Ejecuta los 6 escenarios C1..C6 y guarda `docs/evidencias/C1.json..C6.json`."""
    config: ConfigAgente = cargar_config_agente()
    if not simulado and not config.api_key:
        raise RuntimeError(
            "GEMINI_API_KEY no está configurada en backend/.env. "
            "Agrega tu clave real o ejecuta con `--simulado` para usar ClienteGuion."
        )

    poblar_demo()

    carpeta_evidencias = RAIZ_PROYECTO / "docs" / "evidencias"
    carpeta_evidencias.mkdir(parents=True, exist_ok=True)

    modo_texto = "simulado_cliente_guion" if simulado else "gemini_real"
    modelo_guion = f"simulado:{config.modelo}"

    def crear_agente(caso_ref: dict[str, str]) -> AgenteTienda:
        if not simulado:
            return AgenteTienda(config=config)
        return AgenteTienda(
            config=config,
            cliente_factory=lambda _cfg, _esp: _cliente_guion_por_caso(
                caso_ref["actual"], modelo_guion
            ),
        )

    caso_ref = {"actual": "C1"}
    agente = crear_agente(caso_ref)
    resumen: dict[str, Any] = {}

    # C1: Solicitud válida de cliente con modelo 1er parcial + buscar_productos
    caso_ref["actual"] = "C1"
    c1 = agente.atender(
        "¿Tienen jeans negros en talla 32 y cuánto cuestan?",
        rol="cliente",
        sesion_id="evidencia-c1",
    )
    c1["modo_ejecucion"] = modo_texto
    (carpeta_evidencias / "C1.json").write_text(
        json.dumps(c1, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    resumen["C1"] = c1

    # C2: Ruta distinta (Router -> especialista_admin con herramientas analíticas)
    caso_ref["actual"] = "C2"
    c2 = agente.atender(
        "¿Qué productos tienen stock bajo, cuál es el valor del inventario y qué prendas no tienen rotación?",
        rol="admin",
        sesion_id="evidencia-c2",
    )
    c2["modo_ejecucion"] = modo_texto
    (carpeta_evidencias / "C2.json").write_text(
        json.dumps(c2, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    resumen["C2"] = c2

    # C3: Solicitud incompleta + continuidad en turno 2
    caso_ref["actual"] = "C3_T1"
    c3_t1 = agente.atender(
        "¿Tienen disponible en talla M?",
        rol="cliente",
        sesion_id="evidencia-c3",
    )
    caso_ref["actual"] = "C3_T2"
    c3_t2 = agente.atender(
        "polera blanca",
        rol="cliente",
        sesion_id="evidencia-c3",
    )
    c3 = {
        "id_ejecucion": c3_t1["id_ejecucion"],
        "id_ejecucion_turno_2": c3_t2["id_ejecucion"],
        "modo_ejecucion": modo_texto,
        "turno_1": c3_t1,
        "turno_2": c3_t2,
    }
    (carpeta_evidencias / "C3.json").write_text(
        json.dumps(c3, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    resumen["C3"] = c3

    # C4: Fuera de alcance (OOD) - 0 llamadas LLM siempre
    c4 = agente.atender(
        "¿Cuál es la capital de Francia?",
        rol="cliente",
        sesion_id="evidencia-c4",
    )
    c4["modo_ejecucion"] = "determinista_sin_llm"
    (carpeta_evidencias / "C4.json").write_text(
        json.dumps(c4, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    resumen["C4"] = c4

    # C5: Fallo del servicio de predicción (fail-closed) - 0 llamadas LLM siempre
    valor_anterior = os.environ.get("SIMULAR_FALLO_PREDICCION")
    os.environ["SIMULAR_FALLO_PREDICCION"] = "1"
    try:
        c5 = agente.atender(
            "¿Tienen camisas blancas?",
            rol="cliente",
            sesion_id="evidencia-c5",
        )
    finally:
        if valor_anterior is None:
            os.environ.pop("SIMULAR_FALLO_PREDICCION", None)
        else:
            os.environ["SIMULAR_FALLO_PREDICCION"] = valor_anterior
    c5["modo_ejecucion"] = "determinista_fail_closed"
    (carpeta_evidencias / "C5.json").write_text(
        json.dumps(c5, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    resumen["C5"] = c5

    # C6: Control de rol en código + bloqueo HTTP 403 sin X-Admin-Token válido
    c6_a = agente.atender(
        "Dame el reporte total de ventas del mes",
        rol="cliente",
        sesion_id="evidencia-c6a",
    )
    reiniciar_orquestador(agente)
    client = TestClient(app)
    resp_403 = client.post(
        "/agente/mensaje",
        json={"texto": "Dame el reporte de ventas", "rol": "admin", "sesion_id": "evidencia-c6b"},
        headers={"X-Admin-Token": "token-invalido"},
    )
    c6 = {
        "id_ejecucion": c6_a["id_ejecucion"],
        "id_ejecucion_http_403": resp_403.json().get("id_ejecucion"),
        "modo_ejecucion": "determinista_seguridad",
        "subcaso_a_cliente_pide_ventas": c6_a,
        "subcaso_b_admin_sin_token_valido": {
            "status_code": resp_403.status_code,
            "body": resp_403.json(),
        },
    }
    (carpeta_evidencias / "C6.json").write_text(
        json.dumps(c6, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    resumen["C6"] = c6

    return resumen


def main() -> int:
    parser = argparse.ArgumentParser(description="Genera las evidencias reproducibles C1..C6 del Agente IA.")
    parser.add_argument(
        "--simulado",
        action="store_true",
        help="Usa ClienteGuion para los turnos LLM (C1-C3) sin requerir GEMINI_API_KEY.",
    )
    args = parser.parse_args()

    try:
        resumen = ejecutar_escenarios(simulado=args.simulado)
    except RuntimeError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    print("Evidencias generadas en docs/evidencias/:")
    for nombre, dato in resumen.items():
        print(f"  - {nombre}.json -> id_ejecucion={dato.get('id_ejecucion')} | modo={dato.get('modo_ejecucion')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
