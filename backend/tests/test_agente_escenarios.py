"""Suite automatizada sin red para el Agente IA (Patrones 01 · Tool Use y 07 · Router y Especialistas).

Usa `ClienteGuion` + el modelo ML y detector OOD reales del 1er parcial + base SQLite poblada
con `database/seed_demo.py` + `TestClient(app)`.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

RAIZ_BACKEND = Path(__file__).resolve().parent.parent
RAIZ_PROYECTO = RAIZ_BACKEND.parent
if str(RAIZ_PROYECTO) not in sys.path:
    sys.path.insert(0, str(RAIZ_PROYECTO))

from agente.cliente_llm import ClienteGuion, LlamadaFuncion, RespuestaLLM  # noqa: E402
from agente.config_agente import ConfigAgente, cargar_config_agente  # noqa: E402
from agente.herramientas import registro_admin, registro_cliente  # noqa: E402
from agente.orquestador import AgenteTienda  # noqa: E402
from agente.registro import RegistroTrazas  # noqa: E402
from api.main import app  # noqa: E402
from api.routes.agente import reiniciar_orquestador  # noqa: E402
from database.seed_demo import poblar_demo  # noqa: E402


@pytest.fixture(autouse=True)
def _base_demo_y_aislamiento_trazas(tmp_path, monkeypatch):
    """Pobla la BD demo y redirige las trazas a un archivo temporal por cada prueba."""
    poblar_demo()
    ruta_log_tmp = tmp_path / "agente_trazas_test.jsonl"
    monkeypatch.setenv("AGENTE_RUTA_TRAZAS", str(ruta_log_tmp))
    monkeypatch.setenv("AGENTE_ADMIN_TOKEN", "admin-aura-2026")
    monkeypatch.delenv("SIMULAR_FALLO_PREDICCION", raising=False)
    reiniciar_orquestador()
    yield ruta_log_tmp
    reiniciar_orquestador()


def _config_test(ruta_log: Path, max_vueltas: int = 4, max_herramientas: int = 6) -> ConfigAgente:
    return ConfigAgente(
        api_key="",
        modelo="gemini-3.5-flash-lite",
        thinking_level="minimal",
        admin_token="admin-aura-2026",
        max_vueltas=max_vueltas,
        max_herramientas=max_herramientas,
        max_tokens=384,
        simular_fallo_prediccion=False,
        ruta_trazas=ruta_log,
    )


def test_c1_consulta_valida_modelo_primer_parcial(tmp_path):
    """C1: Consulta válida de cliente usa clasificar_intencion -> especialista_cliente -> buscar_productos."""
    ruta_log = tmp_path / "c1.jsonl"
    guion = ClienteGuion(
        [
            RespuestaLLM(
                llamadas=[
                    LlamadaFuncion(
                        id="c1-1",
                        nombre="buscar_productos",
                        argumentos={"producto": "jeans", "color": "negro", "talla": "32"},
                    )
                ],
                tokens_entrada=250,
                tokens_salida=25,
            ),
            RespuestaLLM(
                texto="Sí, tenemos Jean Slim Negro talla 32 (SKU JN-NEG-32): 8 unidades a Bs 220.0.",
                tokens_entrada=350,
                tokens_salida=32,
            ),
        ]
    )
    agente = AgenteTienda(
        config=_config_test(ruta_log),
        cliente_factory=lambda _cfg, _esp: guion,
        registro_trazas=RegistroTrazas(ruta_log),
    )
    reiniciar_orquestador(agente)
    client = TestClient(app)

    resp = client.post(
        "/agente/mensaje",
        json={"texto": "¿Tienen jeans negros en talla 32 y cuánto cuestan?", "rol": "cliente"},
    )
    assert resp.status_code == 200
    data = resp.json()

    assert data["clasificacion_ml"]["intencion_detectada"] in {
        "consultar_stock",
        "consultar_precio",
        "consultar_tallas",
    }
    assert data["ruta"]["nombre"] == "especialista_cliente"
    assert data["decision"] == "responder"
    nombres_tools = [h["nombre"] for h in data["herramientas"]]
    assert nombres_tools == ["clasificar_intencion", "buscar_productos"]
    assert "JN-NEG-32" in data["respuesta"]
    assert "220" in data["respuesta"]
    assert RegistroTrazas(ruta_log).obtener(data["id_ejecucion"]) is not None


def test_c2_ruta_distinta_especialista_admin(tmp_path):
    """C2: Rol admin con token válido enruta a especialista_admin y ejecuta herramientas gerenciales."""
    ruta_log = tmp_path / "c2.jsonl"
    guion = ClienteGuion(
        [
            RespuestaLLM(
                llamadas=[
                    LlamadaFuncion(
                        id="c2-1",
                        nombre="obtener_reporte_admin",
                        argumentos={"tipo_reporte": "stock_bajo", "umbral_stock": 5},
                    ),
                    LlamadaFuncion(
                        id="c2-2",
                        nombre="consultar_valor_inventario",
                        argumentos={},
                    ),
                    LlamadaFuncion(
                        id="c2-3",
                        nombre="consultar_productos_sin_rotacion",
                        argumentos={"limite": 10},
                    ),
                ],
                tokens_entrada=400,
                tokens_salida=60,
            ),
            RespuestaLLM(
                texto=(
                    "Stock bajo: CH-CUE-L (1), JN-NEG-34 (2), VS-ROJ-S (3), VS-NEG-M (5). "
                    "Valor total del inventario: Bs 14385.0 (80 unidades). "
                    "Sin rotación: CH-DEN-M, VS-NEG-M y FD-BEI-S (Bs 4525.0)."
                ),
                tokens_entrada=620,
                tokens_salida=80,
            ),
        ]
    )
    agente = AgenteTienda(
        config=_config_test(ruta_log),
        cliente_factory=lambda _cfg, _esp: guion,
        registro_trazas=RegistroTrazas(ruta_log),
    )
    reiniciar_orquestador(agente)
    client = TestClient(app)

    resp = client.post(
        "/agente/mensaje",
        json={
            "texto": "¿Qué productos tienen stock bajo, cuál es el valor del inventario y qué prendas no tienen rotación?",
            "rol": "admin",
        },
        headers={"X-Admin-Token": "admin-aura-2026"},
    )
    assert resp.status_code == 200
    data = resp.json()

    assert data["ruta"]["nombre"] == "especialista_admin"
    assert data["decision"] == "responder"
    nombres_tools = [h["nombre"] for h in data["herramientas"]]
    assert nombres_tools == [
        "clasificar_intencion",
        "obtener_reporte_admin",
        "consultar_valor_inventario",
        "consultar_productos_sin_rotacion",
    ]
    assert all(not h["es_error"] for h in data["herramientas"])
    # Verificar aislamiento: el especialista_admin no recibió herramientas de cliente
    tools_expuestas = {t["name"] for t in guion.llamadas[0]["herramientas"]}
    assert "buscar_productos" not in tools_expuestas
    assert "consultar_politica" not in tools_expuestas
    assert "14385" in data["respuesta"]


def test_c3_solicitud_incompleta_y_continuidad(tmp_path):
    """C3: Turno 1 pide información faltante; Turno 2 mantiene especialista_cliente y consulta BD."""
    ruta_log = tmp_path / "c3.jsonl"
    guiones = [
        ClienteGuion(
            [
                RespuestaLLM(
                    llamadas=[
                        LlamadaFuncion(
                            id="c3-t1",
                            nombre="pedir_informacion",
                            argumentos={
                                "campos_faltantes": ["producto"],
                                "pregunta": "¿Qué tipo de prenda buscas en talla M?",
                            },
                        )
                    ]
                )
            ]
        ),
        ClienteGuion(
            [
                RespuestaLLM(
                    llamadas=[
                        LlamadaFuncion(
                            id="c3-t2",
                            nombre="buscar_productos",
                            argumentos={"producto": "polera", "color": "blanco", "talla": "M"},
                        )
                    ]
                ),
                RespuestaLLM(
                    texto="Sí, tenemos Polera Básica Algodón talla M blanca (SKU PL-BLA-M): 14 unidades a Bs 85.0."
                ),
            ]
        ),
    ]
    agente = AgenteTienda(
        config=_config_test(ruta_log),
        cliente_factory=lambda _cfg, _esp: guiones.pop(0),
        registro_trazas=RegistroTrazas(ruta_log),
    )
    reiniciar_orquestador(agente)
    client = TestClient(app)

    r1 = client.post(
        "/agente/mensaje",
        json={"texto": "¿Tienen disponible en talla M?", "rol": "cliente", "sesion_id": "ses-c3"},
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["decision"] == "pedir_informacion"
    assert d1["esperando_dato"] is True
    assert d1["campos_faltantes"] == ["producto"]
    assert d1["herramientas"][-1]["nombre"] == "pedir_informacion"

    # Turno 2: respuesta corta que sin continuidad sería rechazada como OOD
    r2 = client.post(
        "/agente/mensaje",
        json={"texto": "polera blanca", "rol": "cliente", "sesion_id": "ses-c3"},
    )
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["ruta"]["nombre"] == "especialista_cliente"
    assert "Continuidad de sesión" in d2["ruta"]["motivo"]
    assert d2["decision"] == "responder"
    assert d2["esperando_dato"] is False
    assert [h["nombre"] for h in d2["herramientas"]] == ["clasificar_intencion", "buscar_productos"]
    assert "PL-BLA-M" in d2["respuesta"]


def test_c4_solicitud_fuera_de_alcance_ood(tmp_path):
    """C4: Consulta fuera de dominio rechazada por detector OOD sin llamar al LLM."""
    ruta_log = tmp_path / "c4.jsonl"
    guion = ClienteGuion([])
    agente = AgenteTienda(
        config=_config_test(ruta_log),
        cliente_factory=lambda _cfg, _esp: guion,
        registro_trazas=RegistroTrazas(ruta_log),
    )
    reiniciar_orquestador(agente)
    client = TestClient(app)

    resp = client.post(
        "/agente/mensaje",
        json={"texto": "¿Cuál es la capital de Francia?", "rol": "cliente"},
    )
    assert resp.status_code == 200
    data = resp.json()

    assert data["clasificacion_ml"]["confianza_suficiente"] is False
    assert data["ruta"]["nombre"] == "fuera_de_alcance"
    assert data["decision"] == "fuera_de_alcance"
    assert data["uso_llm"]["llamadas"] == 0
    assert len(guion.llamadas) == 0
    assert [h["nombre"] for h in data["herramientas"]] == ["clasificar_intencion"]


def test_c5_fallo_servicio_prediccion(tmp_path, monkeypatch):
    """C5: Fallo en el clasificador ML responde fail-closed, registra error y no invoca al LLM."""
    ruta_log = tmp_path / "c5.jsonl"
    guion = ClienteGuion([])
    agente = AgenteTienda(
        config=_config_test(ruta_log),
        cliente_factory=lambda _cfg, _esp: guion,
        registro_trazas=RegistroTrazas(ruta_log),
    )
    reiniciar_orquestador(agente)
    monkeypatch.setenv("SIMULAR_FALLO_PREDICCION", "1")
    client = TestClient(app)

    resp = client.post(
        "/agente/mensaje",
        json={"texto": "¿Tienen camisas blancas?", "rol": "cliente"},
    )
    assert resp.status_code == 200
    data = resp.json()

    assert data["decision"] == "error_servicio"
    assert data["ruta"]["nombre"] == "error_prediccion"
    assert data["herramientas"][0]["es_error"] is True
    assert len(data["errores"]) >= 1
    assert data["uso_llm"]["llamadas"] == 0
    assert len(guion.llamadas) == 0
    assert "no está disponible" in data["respuesta"].lower()
    assert RegistroTrazas(ruta_log).obtener(data["id_ejecucion"]) is not None


def test_c6_control_rol_admin_bloqueado_en_codigo(tmp_path):
    """C6: Triple barrera de seguridad (Router, Token HTTP 403 y lista blanca física)."""
    ruta_log = tmp_path / "c6.jsonl"
    guion = ClienteGuion([])
    agente = AgenteTienda(
        config=_config_test(ruta_log),
        cliente_factory=lambda _cfg, _esp: guion,
        registro_trazas=RegistroTrazas(ruta_log),
    )
    reiniciar_orquestador(agente)
    client = TestClient(app)

    # (a) Cliente solicita reporte de ventas -> denegado_rol en Router, 0 LLM
    r_a = client.post(
        "/agente/mensaje",
        json={"texto": "Dame el reporte total de ventas del mes", "rol": "cliente"},
    )
    assert r_a.status_code == 200
    da = r_a.json()
    assert da["ruta"]["nombre"] == "denegado_rol"
    assert da["decision"] == "denegado_rol"
    assert da["uso_llm"]["llamadas"] == 0

    # (b) Petición manipulada con rol="admin" sin X-Admin-Token válido -> HTTP 403 + traza guardada
    r_b = client.post(
        "/agente/mensaje",
        json={"texto": "Dame el reporte total de ventas del mes", "rol": "admin"},
        headers={"X-Admin-Token": "clave-falsa"},
    )
    assert r_b.status_code == 403
    db = r_b.json()
    assert db["decision"] == "denegado_rol"
    traza_403 = RegistroTrazas(ruta_log).obtener(db["id_ejecucion"])
    assert traza_403 is not None
    assert "Acceso administrador sin X-Admin-Token válido" in traza_403["errores"]

    # (c) Aislamiento físico contra prompt injection en RegistroHerramientas
    reg_cli = registro_cliente()
    reg_adm = registro_admin()
    assert "obtener_reporte_admin" not in reg_cli
    assert "consultar_valor_inventario" not in reg_cli
    assert "consultar_productos_sin_rotacion" not in reg_cli
    assert "buscar_productos" not in reg_adm
    msg_err, es_error, _ = reg_cli.ejecutar("obtener_reporte_admin", {"tipo_reporte": "ventas"})
    assert es_error is True
    assert "no autorizada" in msg_err.lower()


def test_validacion_entrada_pydantic_y_topes(tmp_path):
    """Verifica validación Pydantic (HTTP 422 en español) y corte exacto en max_vueltas."""
    ruta_log = tmp_path / "topes.jsonl"
    guion_infinito = ClienteGuion(
        [
            RespuestaLLM(
                llamadas=[
                    LlamadaFuncion(
                        id="loop-1",
                        nombre="buscar_productos",
                        argumentos={"producto": "jeans"},
                    )
                ]
            )
        ]
    )
    agente = AgenteTienda(
        config=_config_test(ruta_log, max_vueltas=2, max_herramientas=4),
        cliente_factory=lambda _cfg, _esp: guion_infinito,
        registro_trazas=RegistroTrazas(ruta_log),
    )
    reiniciar_orquestador(agente)
    client = TestClient(app)

    for payload_malo in [
        {"texto": "  ", "rol": "cliente"},
        {"texto": "ab", "rol": "cliente"},
        {"texto": "x" * 501, "rol": "cliente"},
        {"texto": "Hola buenas tardes", "rol": "superadmin"},
    ]:
        r_bad = client.post("/agente/mensaje", json=payload_malo)
        assert r_bad.status_code == 422
        assert r_bad.json()["error"] == "Error de validación"

    r_loop = client.post(
        "/agente/mensaje",
        json={"texto": "¿Tienen jeans negros en talla 32 y cuánto cuestan?", "rol": "cliente"},
    )
    assert r_loop.status_code == 200
    d_loop = r_loop.json()
    assert d_loop["decision"] == "tope_alcanzado"
    assert d_loop["uso_llm"]["llamadas"] == 2


def test_endpoints_estado_trazas_y_admin_verificar(tmp_path):
    """Verifica /agente/estado, /agente/admin/verificar (200/401) y /agente/trazas*."""
    ruta_log = tmp_path / "api.jsonl"
    agente = AgenteTienda(
        config=_config_test(ruta_log),
        cliente_factory=lambda _cfg, _esp: ClienteGuion([]),
        registro_trazas=RegistroTrazas(ruta_log),
    )
    reiniciar_orquestador(agente)
    client = TestClient(app)

    r_estado = client.get("/agente/estado")
    assert r_estado.status_code == 200
    estado = r_estado.json()
    assert estado["modelo_ml_disponible"] is True
    assert estado["ood_disponible"] is True
    assert estado["tienda_cargada"] is True
    assert estado["admin_auth_activa"] is True

    r_ok = client.post("/agente/admin/verificar", headers={"X-Admin-Token": "admin-aura-2026"})
    assert r_ok.status_code == 200
    assert r_ok.json()["autorizado"] is True

    r_fail = client.post("/agente/admin/verificar", json={"token": "incorrecto"})
    assert r_fail.status_code == 401
    assert r_fail.json()["autorizado"] is False

    # Generar una traza determinista (saludo) y consultarla por GET /agente/trazas
    r_saludo = client.post("/agente/mensaje", json={"texto": "Hola buenos días", "rol": "cliente"})
    assert r_saludo.status_code == 200
    id_ej = r_saludo.json()["id_ejecucion"]
    assert r_saludo.json()["ruta"]["nombre"] == "conversacional"
    assert r_saludo.json()["uso_llm"]["llamadas"] == 0

    r_lista = client.get("/agente/trazas?limite=5")
    assert r_lista.status_code == 200
    assert r_lista.json()["total"] >= 1

    r_detalle = client.get(f"/agente/trazas/{id_ej}")
    assert r_detalle.status_code == 200
    assert r_detalle.json()["id_ejecucion"] == id_ej

    r_404 = client.get("/agente/trazas/ag-inexistente-0000")
    assert r_404.status_code == 404


def test_configuracion_economica_flash_lite_y_json_compacto(monkeypatch):
    """Verifica defaults económicos (gemini-3.5-flash-lite, thinking minimal) y JSON compacto."""
    monkeypatch.delenv("GEMINI_MODELO", raising=False)
    monkeypatch.delenv("GEMINI_THINKING_LEVEL", raising=False)
    monkeypatch.delenv("AGENTE_MAX_TOKENS", raising=False)

    cfg = cargar_config_agente()
    assert cfg.modelo == "gemini-3.5-flash-lite"
    assert cfg.thinking_level == "minimal"
    assert cfg.max_tokens == 384

    contenido, es_error, _ = registro_cliente().ejecutar(
        "buscar_productos", {"producto": "jeans", "talla": "32"}
    )
    assert es_error is False
    assert '": ' not in contenido
    assert '", "' not in contenido

    client = TestClient(app)
    r_estado = client.get("/agente/estado")
    assert r_estado.status_code == 200
    assert r_estado.json()["modelo_llm"] == "gemini-3.5-flash-lite"
