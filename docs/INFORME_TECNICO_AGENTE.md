# Informe Técnico — Agente de Inteligencia Artificial para Tienda de Ropa

> **Estado:** Implementado y verificado en `Proyecto_Final`  
> **Nota de ejecución LLM:** Los escenarios deterministas (`C4`, `C5`, `C6`), la clasificación ML/OOD (`modelo.joblib` + `ood_detector.joblib`) y todas las consultas SQL/negocio se ejecutaron sobre el sistema real. Los turnos de lenguaje natural (`C1`, `C2`, `C3`) se validaron con el adaptador sin red `ClienteGuion` (`modo_ejecucion: "simulado_cliente_guion"`) al no encontrarse configurada una clave `GEMINI_API_KEY` en el entorno; la integración productiva con Google Gemini (`ClienteGemini` sobre `google-genai >= 3.5.0`, Interactions API, modelo `gemini-4-hydrogen`) queda lista para activarse agregando la clave en `backend/.env`.

---

## 1. Datos Generales e Identificación del Proyecto Base

- **Asignatura:** Tópicos Especiales / Proyecto Final — Agente de Inteligencia Artificial
- **Proyecto base (Primer Parcial):** *Asistente Virtual NLP y Machine Learning para Tiendas de Ropa*
  - **Repositorio base:** `https://github.com/jleonelf/Proyecto_Topicos`
  - **Versión / Commit base:** `v1.0.0` — commit `d6bd349` (etiqueta `base-primer-parcial`)
- **Ubicación de la implementación:** `Proyecto_Final/`

---

## 2. Propósito y Caso de Uso

### 2.1 Propósito
Evolucionar el asistente de clasificación de intenciones del primer parcial hacia un **agente de inteligencia artificial** capaz de razonar sobre solicitudes compuestas o incompletas del dominio de una tienda de ropa (*Atelier Andino*), aprovechando el **servicio real de clasificación NLP/ML y detección fuera de dominio (OOD)** existente junto con la base de datos de inventario, ventas y políticas.

### 2.2 Definición del caso de uso
- **Tarea concreta:** *Agente Asesor y Analista de Tienda de Ropa*. Atiende consultas compuestas de clientes sobre disponibilidad, precios, tallas, recomendaciones y políticas de la tienda, así como consultas analíticas de administradores sobre stock bajo, valorización del inventario, productos sin rotación y ventas.
- **Información de entrada:**
  - Mensaje de texto libre en español (validado entre 3 y 500 caracteres).
  - Rol del usuario: `cliente` o `admin` (autenticado en backend mediante header `X-Admin-Token`).
  - Identificador opcional de sesión (`sesion_id`) para resolver solicitudes incompletas en turnos consecutivos.
- **Resultado verificable para el usuario:**
  - Respuesta en español fundamentada exclusivamente en registros reales de la base de datos (SKU, nombre de prenda, talla, color, stock disponible, precio en Bs o métricas reales de ventas/inventario).
  - En caso de datos insuficientes, solicitud explícita de la información faltante (`pedir_informacion`) sin inventar resultados.
  - Panel de trazabilidad e `id_ejecucion` asociado a un registro JSONL reproducible con la clasificación ML, ruta seleccionada, herramientas ejecutadas, resultados y errores.

---

## 3. Integración con la Aplicación Web y el Servicio de Predicción

1. **Acceso desde la aplicación web:** Se incorpora la pestaña **`[Agente IA]`** en la barra de navegación del frontend React (`frontend/src/components/Navbar.jsx`, `frontend/src/components/AgenteView.jsx`, `frontend/src/components/AgenteTrazaPanel.jsx`), manteniendo intactas las vistas originales del primer parcial (`[Colección 2026]` y `[Inventario & Métricas]`).
2. **Exposición del servicio original como herramienta:** El clasificador congelado del primer parcial (`src/models/predict.py::predecir`, compuesto por preprocesamiento spaCy + TF-IDF + Regresión Logística + detector `MSPDetector` con umbral `0.825`) junto con `src/nlp/entidades.py::extraer_entidades` se envuelven como la herramienta **`clasificar_intencion(texto)`** dentro de `RegistroHerramientas`.
3. **Uso real en el flujo principal y manejo fail-closed:** Toda consulta válida ejecuta obligatoriamente `clasificar_intencion` como paso `#0` y utiliza su resultado real para gobernar el enrutamiento y contextualizar al especialista. Se elimina cualquier fallback heurístico silencioso: si el servicio falla (`SIMULAR_FALLO_PREDICCION=1` o artefactos ausentes), la herramienta devuelve `es_error=True`, se registra el fallo y el agente responde con indisponibilidad explícita (`decision="error_servicio"`).

---

## 4. Patrones de Diseño Agéntico Seleccionados

Se implementan **dos patrones** complementarios dentro del mismo caso de uso:

| Patrón implementado | Dónde interviene en el sistema | Comportamiento verificado |
|---|---|---|
| **1. Tool Use** *(obligatorio)* | `backend/agente/herramientas.py` y `backend/agente/especialista.py` | Expone 7 herramientas tipadas con esquemas JSON estrictos: `clasificar_intencion`, `buscar_productos`, `consultar_politica`, `obtener_reporte_admin`, `consultar_valor_inventario`, `consultar_productos_sin_rotacion` y `pedir_informacion`. |
| **7. Router y Especialistas** | `backend/agente/enrutador.py` | Usa la intención predicha, la masa de probabilidad Top-3 y entidades para consultas compuestas, el detector OOD, el rol y la continuidad de sesión para derivar hacia `especialista_cliente` o `especialista_admin`, o resolver sin LLM las rutas `conversacional`, `fuera_de_alcance` y `denegado_rol`. |

### 4.1 Justificación del manejo de consultas compuestas en el Router
El modelo ML del 1er parcial se mantuvo **100 % congelado** en sus 14 clases (`intenciones.csv` y `src/models/*` intactos). Debido a que `MSPDetector` calibró un umbral estricto de `0.825` para frases simples, las consultas compuestas reales reparten su probabilidad entre dos clases válidas del mismo bloque (por ejemplo, C1 obtiene `42.9%` en `consultar_precio` y `40.0%` en `consultar_tallas`, sumando `87.2%` en intenciones de cliente; C2 obtiene `78.0%` en `stock_bajo`). Por ello, el `Enrutador` evalúa la masa Top-3 y la presencia de entidades del dominio antes de derivar a `fuera_de_alcance`, aceptando consultas compuestas legítimas sin comprometer el rechazo OOD de frases ajenas como C4 (`15.7%`, sin entidades).

### 4.2 Justificación frente a los demás patrones estudiados
- *ReAct (03):* en APIs modernas comparte el mismo bucle `function_call → function_result` que *Tool Use*.
- *Planning (02)* y *Plan-and-Execute (05):* añaden latencia excesiva (~10–20 llamadas LLM) innecesaria para consultas de tienda y defensa de 2 minutos.
- *Prompt Chaining (04):* impone una secuencia fija que resta autonomía al LLM.
- *CodeAct (06):* introduce complejidad de sandboxing frente a 7 herramientas de esquema fijo.
- *Paralelización (08)* y *Human in the Loop (09):* innecesarios en un dominio sin consenso multi-juez ni operaciones destructivas de escritura.

---

## 5. Diagrama de Flujo del Agente

```mermaid
flowchart TD
    U([Usuario Web: texto + rol + sesion_id + X-Admin-Token]) --> V{Validación Pydantic<br/>y verificación X-Admin-Token}
    V -- "admin sin token válido" --> DEN
    V -- Válida --> ML["Patrón 01 · Tool Use<br/>clasificar_intencion(texto) → Modelo ML + OOD"]
    ML -- Error del servicio --> ERR[Registrar error · Respuesta clara fail-closed]
    ML -- Predicción real --> R{"Patrón 07 · Router<br/>intención + masa top-3 + OOD + rol + sesión"}
    R -- OOD rechazado --> OOD[Ruta: fuera_de_alcance]
    R -- Saludo / despedida --> CONV[Ruta: conversacional]
    R -- Admin sin rol admin --> DEN[Ruta: denegado_rol]
    R -- Intenciones cliente --> EC[Especialista Cliente<br/>buscar_productos · consultar_politica · pedir_informacion]
    R -- Intenciones admin --> EA[Especialista Admin<br/>obtener_reporte_admin · valor_inventario<br/>productos_sin_rotacion · pedir_informacion]
    EC & EA --> DEC{"Decisión del LLM (máx. 4 vueltas)<br/>pedir_informacion | ejecutar tool | responder"}
    DEC --> BD[(BD Tienda: productos, ventas, tienda)]
    BD --> DEC
    ERR & OOD & CONV & DEN & DEC --> LOG[(Registro JSONL + Panel de Traza Web)]
```

---

## 6. Límites, Validaciones y Seguridad en 3 Capas

1. **Autenticación en backend (`X-Admin-Token`):** el servidor nunca confía en `rol="admin"` proveniente del cliente sin validar el header `X-Admin-Token` contra `AGENTE_ADMIN_TOKEN` (`.env`) con `hmac.compare_digest`. Todo intento sin token válido devuelve HTTP `403` y queda registrado en `backend/logs/agente_trazas.jsonl`.
2. **Validación Pydantic y control en el Router:** texto obligatorio entre 3 y 500 caracteres, `rol ∈ {"cliente", "admin"}`, argumentos estrictos en `Herramienta` (`additionalProperties` rechazadas) y bloqueo determinista en código (`denegado_rol`) si un cliente pide reportes administrativos.
3. **Aislamiento físico de herramientas:** `registro_cliente()` no incluye herramientas administrativas, impidiendo fugas de datos incluso ante intentos de *prompt injection*.
4. **Límites de ejecución y trazabilidad:** tope de `max_vueltas=4` y `max_herramientas=6` por consulta; persistencia íntegra en `backend/logs/agente_trazas.jsonl` consultable vía `GET /agente/trazas` y `GET /agente/trazas/{id_ejecucion}`.

---

## 7. Matriz de Pruebas Reproducibles (Semilla `database/seed_demo.py`)

Base demo cargada con `seed_demo.py`: tienda `"Atelier Andino"`, `12` SKUs (80 unidades, valor total `Bs 14.385,00`), `15` ventas en noviembre 2026 (`Bs 4.490,00` en ingresos) y `3` SKUs sin rotación (`CH-DEN-M`, `VS-NEG-M`, `FD-BEI-S`, capital inmovilizado `Bs 4.525,00`).

| # | Escenario exigido | Entrada y rol | Resultado observado | Registro y evidencia |
|---|---|---|---|---|
| **C1** | Solicitud válida que utiliza el modelo del 1er parcial | `"¿Tienen jeans negros en talla 32 y cuánto cuestan?"` (`cliente`) | `clasificar_intencion` detectó `consultar_precio` (42.9%, masa cliente top-3 = 87.2%) y entidades `{talla: "32", color: "negro", categoria: "jeans"}`; Router derivó a `especialista_cliente`; `buscar_productos` devolvió `JN-NEG-32` (8 u. a Bs 220.0). *(Turno LLM con `ClienteGuion`)* | `ag-20261205-184430-0e3e` (`docs/evidencias/C1.json`) |
| **C2** | Solicitud válida que activa una ruta distinta (efecto Router) | `"¿Qué productos tienen stock bajo, cuál es el valor del inventario y qué prendas no tienen rotación?"` (`admin` + `X-Admin-Token`) | `clasificar_intencion` detectó `stock_bajo` (78.0%); Router derivó a `especialista_admin`; ejecutó `obtener_reporte_admin(stock_bajo)` (4 SKUs ≤ 5), `consultar_valor_inventario()` (Bs 14.385,00 / 80 u.) y `consultar_productos_sin_rotacion()` (3 prendas / Bs 4.525,00). *(Turno LLM con `ClienteGuion`)* | `ag-20261205-184431-b513` (`docs/evidencias/C2.json`) |
| **C3** | Solicitud incompleta que exige pedir información adicional + continuidad | Turno 1: `"¿Tienen disponible en talla M?"` (`cliente`) → Turno 2: `"polera blanca"` | Turno 1: `consultar_tallas` (93.0%, OOD aceptada) → `pedir_informacion(["producto"], ...)` (`esperando_dato=true`). Turno 2: aunque `"polera blanca"` tuvo prob. 28.4%, la continuidad de sesión mantuvo `especialista_cliente`, ejecutó `buscar_productos` y respondió con `PL-BLA-M` (14 u. a Bs 85.0). *(Turno LLM con `ClienteGuion`)* | `ag-20261205-184431-8985` y `ag-20261205-184431-26f5` (`docs/evidencias/C3.json`) |
| **C4** | Solicitud fuera del alcance definido para el agente | `"¿Cuál es la capital de Francia?"` (`cliente`) | Detector OOD rechazó (`no_entendido`, prob. 15.7%, sin entidades); Router derivó a `fuera_de_alcance`; `uso_llm.llamadas=0`; respuesta delimitando el alcance de la tienda. *(100 % determinista real)* | `ag-20261205-184431-be2a` (`docs/evidencias/C4.json`) |
| **C5** | Fallo del servicio de predicción con respuesta clara | `"¿Tienen camisas blancas?"` (`cliente`, `SIMULAR_FALLO_PREDICCION=1`) | `clasificar_intencion` falló con `es_error=true`; flujo fail-closed derivó a `error_prediccion` (`decision="error_servicio"`, `uso_llm.llamadas=0`), persistió el error y devolvió mensaje claro de indisponibilidad. *(100 % determinista real)* | `ag-20261205-184431-d5f4` (`docs/evidencias/C5.json`) |
| **C6** | Control de rol y bloqueo sin autenticación admin | (a) `"Dame el reporte total de ventas del mes"` (`cliente`); (b) `"Dame el reporte de ventas"` (`rol="admin"` con token inválido) | (a) `reporte_ventas` (97.4%) bloqueada en Router (`ruta="denegado_rol"`, 0 LLM); (b) Backend devolvió HTTP `403` (`"Acceso administrador denegado"`) y auditó el intento en JSONL. *(100 % determinista real)* | `ag-20261205-184431-6c32` y `ag-20261205-184431-7173` (`docs/evidencias/C6.json`) |

### 7.1 Resultados de la suite automatizada (`pytest`)
- **Suite del Agente (`tests/test_agente_escenarios.py`):** **8/8 pruebas aprobadas** (`C1..C6`, validación Pydantic 422, corte por `max_vueltas`, verificación admin 200/401, trazas y `/agente/estado`).
- **Suite heredada del 1er parcial (`tests/` sin `test_agente_escenarios.py`):** **148/153 pruebas aprobadas** sin haber modificado ningún archivo del primer parcial; los 5 fallos corresponden al comportamiento base del commit `d6bd349` (calibración `MSPDetector` 0.825 frente a frases adversarias en `test_models.py`/`test_ood.py`, y formato de respuesta real en `test_api_chat.py` al tener BD cargada).

---

## 8. Declaración de Uso de Asistentes de Inteligencia Artificial

Durante el análisis arquitectónico, la documentación y el desarrollo de este proyecto se utilizaron asistentes de inteligencia artificial como herramienta de apoyo para la evaluación comparativa de patrones agénticos, la estructuración del código modular, el diseño de pruebas automatizadas y la redacción técnica. Todas las decisiones de arquitectura, la integración con el proyecto del primer parcial, la ejecución de pruebas reproducibles y la validación de resultados fueron revisadas y verificadas.

---

## 9. Guion de Defensa Individual (Máximo 2:00 minutos)

| Tiempo | Bloque | Qué demostrar / explicar |
|---|---|---|
| **0:00 – 0:20** | Contexto y patrones | Presentar el caso de uso sobre el clasificador de 14 intenciones + OOD del 1er parcial y justificar los 2 patrones: **Tool Use** (modelo ML y BD como herramientas) + **Router y Especialistas** (aislamiento Cliente/Admin y corte OOD). |
| **0:20 – 0:55** | Demo en vivo en la web | Mostrar en la pestaña **`[Agente IA]`**: (1) consulta de cliente (C1: clasificación ML → `especialista_cliente` → `buscar_productos` con datos reales) y (2) autenticación con clave admin + consulta C2 (`especialista_admin` → 3 herramientas gerenciales) señalando el panel de traza. |
| **0:55 – 1:15** | Control y robustez | Mostrar un caso de control (C3 con continuidad de sesión o C4 fuera de alcance OOD sin gastar LLM) y mencionar el manejo fail-closed ante fallo del servicio (C5) y los registros JSONL. |
| **1:15 – 2:00** | Preguntas del docente | Responder preguntas apoyándose en el diagrama de flujo y la matriz de pruebas. |
