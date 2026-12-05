# Proyecto Final — Agente IA para Tienda de Ropa (`Atelier Andino / Aura Boutique`)

Evolución del proyecto integrador del Primer Parcial (**`Proyecto_Topicos v1.0.0`**, commit `d6bd349`, etiqueta `base-primer-parcial`) hacia un **Agente de Inteligencia Artificial** con Google Gemini (`google-genai >= 3.5.0`, Interactions API), manteniendo intacto el clasificador ML/OOD de 14 intenciones y todas las vistas y endpoints originales.

---

## Arquitectura del Agente (2 Patrones Seleccionados)

1. **`01 · Tool Use` (`backend/agente/herramientas.py` + `backend/agente/especialista.py`):**
   - Expone el clasificador NLP/ML + detector OOD del primer parcial (`clasificar_intencion`) sin fallback heurístico silencioso (fail-closed).
   - Provee 6 herramientas de negocio y control sobre la base real (`productos`, `ventas`, `tienda`):
     - **Cliente:** `buscar_productos`, `consultar_politica`, `pedir_informacion`.
     - **Admin:** `obtener_reporte_admin`, `consultar_valor_inventario`, `consultar_productos_sin_rotacion`, `pedir_informacion`.
2. **`07 · Router y Especialistas` (`backend/agente/enrutador.py` + `backend/agente/orquestador.py`):**
   - Enruta deterministamente según intención, masa Top-3/entidades en consultas compuestas, detector OOD, rol autenticado y continuidad de sesión (`esperando_dato`):
     - `especialista_cliente` y `especialista_admin` (con listas blancas físicas de herramientas).
     - `conversacional`, `fuera_de_alcance` y `denegado_rol` resueltas sin consumo de LLM.
3. **Seguridad Admin en 3 capas:** verificación en backend del header `X-Admin-Token` contra `AGENTE_ADMIN_TOKEN` (`hmac.compare_digest`), guardia en el Router (`denegado_rol`) y aislamiento físico de herramientas por especialista.

---

## Estructura Relevante

```text
Proyecto_Final/
├── backend/
│   ├── agente/                     # Núcleo del agente (config, LLM, 7 tools, router, especialista, trazas)
│   ├── api/
│   │   ├── main.py                 # API FastAPI (conserva /predict, /chat, /metrics, /reportes, /inventario)
│   │   ├── schemas_agente.py       # Esquemas Pydantic para /agente/*
│   │   └── routes/agente.py        # Endpoints /agente/mensaje, /agente/admin/verificar, /agente/trazas*, /agente/estado
│   ├── tests/
│   │   └── test_agente_escenarios.py  # Suite automatizada sin red (C1..C6, 422, 403, topes)
│   └── .env.example                # Plantilla de variables de entorno
├── database/
│   └── seed_demo.py                # Semilla determinista (Atelier Andino: 12 SKUs, 15 ventas)
├── frontend/
│   └── src/components/
│       ├── AgenteView.jsx          # Pestaña [Agente IA] (Cliente vs Admin con PIN, presets, continuidad)
│       └── AgenteTrazaPanel.jsx    # Panel de observabilidad en vivo e historial JSONL
└── docs/
    ├── INFORME_TECNICO_AGENTE.md   # Informe técnico completo y matriz de pruebas
    └── evidencias/C1.json..C6.json # Evidencias reproducibles
```

---

## Configuración y Ejecución Local (Windows / PowerShell)

### 1. Variables de entorno (`backend/.env`)
Copia `backend/.env.example` a `backend/.env` y agrega tu clave real de Google AI Studio:

```env
GEMINI_API_KEY=tu_api_key_real_de_google_ai_studio
GEMINI_MODELO=gemini-3.5-flash-lite
GEMINI_THINKING_LEVEL=minimal
AGENTE_ADMIN_TOKEN=admin-aura-2026
AGENTE_MAX_VUELTAS=4
AGENTE_MAX_HERRAMIENTAS=6
AGENTE_MAX_TOKENS=384
SIMULAR_FALLO_PREDICCION=0
```

> **Optimización de costo y tokens:** el agente usa por defecto `gemini-3.5-flash-lite` con `GEMINI_THINKING_LEVEL=minimal`, `AGENTE_MAX_TOKENS=384`, prompts compactos, serialización JSON sin espacios y filtrado de entidades nulas. También puedes cambiar `GEMINI_MODELO` a `gemini-3.1-flash-lite` (alternativa Flash-Lite aún más ligera) o `gemini-3.8-flash` / `gemini-4-hydrogen` si requieres mayor razonamiento.

### 2. Backend (Python 3.11+)
```powershell
cd Proyecto_Final\backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m src.models.train
.\.venv\Scripts\python.exe ..\database\seed_demo.py
.\.venv\Scripts\python.exe -m uvicorn api.main:app --reload
```

- Swagger / OpenAPI: `http://localhost:8000/docs`
- Nuevos endpoints del agente:
  - `POST /agente/mensaje`
  - `POST /agente/admin/verificar`
  - `GET /agente/trazas?limite=20`
  - `GET /agente/trazas/{id_ejecucion}`
  - `GET /agente/estado`

### 3. Frontend React (`http://localhost:5173`)
```powershell
cd Proyecto_Final\frontend
npm install
npm run dev
```

Abre `http://localhost:5173` y selecciona la pestaña **`[Agente IA]`** (para activar el **Modo Administrador**, ingresa la clave `admin-aura-2026` o la configurada en `AGENTE_ADMIN_TOKEN`).

---

## Pruebas y Generación de Evidencias

```powershell
cd Proyecto_Final\backend

# 1) Suite automatizada del agente sin red (C1..C6, seguridad, validación y topes)
.\.venv\Scripts\python.exe -m pytest tests/test_agente_escenarios.py -v

# 2) Generar evidencias C1..C6 con Google Gemini real (requiere GEMINI_API_KEY en backend/.env)
.\.venv\Scripts\python.exe -m agente.demo_pruebas

# 3) Modo sin clave API (usa ClienteGuion para turnos LLM de C1-C3; ML, OOD y BD reales)
.\.venv\Scripts\python.exe -m agente.demo_pruebas --simulado
```
