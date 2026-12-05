# Informe Técnico — Agente de Inteligencia Artificial para Tienda de Ropa

> **Estado:** Implementado y verificado en `Proyecto_Final`  
> **Modelo LLM por defecto:** `gemini-3.5-flash-lite` (`GEMINI_THINKING_LEVEL=minimal`, `AGENTE_MAX_TOKENS=384`) — alternativa ligera configurable: `gemini-3.1-flash-lite`.  
> **Nota de ejecución LLM:** Los escenarios deterministas (`C4`, `C5`, `C6`), la clasificación ML/OOD (`modelo.joblib` + `ood_detector.joblib`) y todas las consultas SQL/negocio se ejecutaron sobre el sistema real. Los turnos de lenguaje natural (`C1`, `C2`, `C3`) se validaron con el adaptador sin red `ClienteGuion` (`modo_ejecucion: "simulado_cliente_guion"`) al no encontrarse configurada una clave `GEMINI_API_KEY` en el entorno; la integración productiva con Google Gemini (`ClienteGemini` sobre `google-genai >= 3.5.0`, Interactions API) queda lista para activarse agregando la clave en `backend/.env`.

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
Evolucionar el asistente de clasificación de intenciones del primer parcial hacia un **agente de inteligencia artificial** capaz de razonar sobre solicitudes compuestas o incompletas del dominio de una tienda de ropa (*Atelier Andino*), aprovechando el **servicio real de clasificación NLP/ML y detección fuera de dominio (OOD)** existente junto con la base de datos de inventario, ventas y políticas, minimizando costo y consumo de tokens.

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
| **7. Router y Especialistas** | `backend/agente/enrutador.py` | Usa la intención predicha, la masa de probabilidad Top-3 y entidades para consultas compuestas, el detector OOD, el rol y la continuidad de sesión para derivar hacia `especialista_cliente` o `especialista_admin`, o resolver sin LLM (`0` tokens) las rutas `conversacional`, `fuera_de_alcance` y `denegado_rol`. |

### 4.1 Optimización de Costo y Consumo de Tokens
- **Modelo Flash-Lite:** configurado `gemini-3.5-flash-lite` por defecto (con soporte configurable en `.env` para `gemini-3.1-flash-lite` como opción aún más ligera).
- **Razonamiento mínimo (`thinking_level="minimal"`):** reduce drásticamente los *thought tokens* de salida en tareas acotadas de *Tool Use*.
- **Tope de salida (`AGENTE_MAX_TOKENS=384`):** acota la respuesta final del especialista para mantener respuestas concisas.
- **Prompts y payload compactos:** instrucciones de sistema breves, omisión de entidades nulas en el contexto ML, límite de los últimos 2 turnos (máx. 120 chars) y serialización JSON sin espacios (`separators=(",", ":")`) en los `function_result`.
- **Cero tokens en rutas deterministas:** `conversacional`, `fuera_de_alcance`, `denegado_rol` y `error_prediccion` se resuelven sin invocar al LLM.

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

1. **Autenticación en backend (`X-Admin-Token`):** el servidor valida el header `X-Admin-Token` contra `AGENTE_ADMIN_TOKEN` (`.env`) con `hmac.compare_digest`. Todo intento sin token válido devuelve HTTP `403` y queda registrado en `backend/logs/agente_trazas.jsonl`.
2. **Validación Pydantic y control en el Router:** texto obligatorio entre 3 y 500 caracteres, `rol ∈ {"cliente", "admin"}`, argumentos estrictos en `Herramienta` y bloqueo determinista en código (`denegado_rol`) si un cliente pide reportes administrativos.
3. **Aislamiento físico de herramientas:** `registro_cliente()` no incluye herramientas administrativas, impidiendo fugas de datos incluso ante intentos de *prompt injection*.
4. **Límites de ejecución:** tope de `max_vueltas=4`, `max_herramientas=6` y `max_tokens=384`; persistencia íntegra en `backend/logs/agente_trazas.jsonl`.

---

## 7. Matriz de Pruebas Reproducibles (Semilla `database/seed_demo.py`)

Base demo cargada con `seed_demo.py`: tienda `"Atelier Andino"`, `12` SKUs (`80` unidades, valor total `Bs 14.385,00`), `15` ventas en noviembre 2026 (`Bs 4.490,00` en ingresos) y `3` SKUs sin rotación (`CH-DEN-M`, `VS-NEG-M`, `FD-BEI-S`, capital inmovilizado `Bs 4.525,00`).

| # | Escenario exigido | Entrada y rol | Resultado observado | Registro y evidencia |
|---|---|---|---|---|
| **C1** | Solicitud válida que utiliza el modelo del 1er parcial | `"¿Tienen jeans negros en talla 32 y cuánto cuestan?"` (`cliente`) | `clasificar_intencion` detectó `consultar_precio` (42.9%, masa cliente top-3 = 87.2%) y entidades `{talla: "32", color: "negro", categoria: "jeans"}`; Router derivó a `especialista_cliente`; `buscar_productos` devolvió `JN-NEG-32` (8 u. a Bs 220.0). *(Turno LLM con `ClienteGuion`)* | `ag-20261205-191240-b164` (`docs/evidencias/C1.json`) |
| **C2** | Solicitud válida que activa una ruta distinta (efecto Router) | `"¿Qué productos tienen stock bajo, cuál es el valor del inventario y qué prendas no tienen rotación?"` (`admin` + `X-Admin-Token`) | `clasificar_intencion` detectó `stock_bajo` (78.0%); Router derivó a `especialista_admin`; ejecutó `obtener_reporte_admin(stock_bajo)` (4 SKUs ≤ 5), `consultar_valor_inventario()` (Bs 14.385,00 / 80 u.) y `consultar_productos_sin_rotacion()` (3 prendas / Bs 4.525,00). *(Turno LLM con `ClienteGuion`)* | `ag-20261205-191241-d9a4` (`docs/evidencias/C2.json`) |
| **C3** | Solicitud incompleta que exige pedir información adicional + continuidad | Turno 1: `"¿Tienen disponible en talla M?"` (`cliente`) → Turno 2: `"polera blanca"` | Turno 1: `consultar_tallas` (93.0%, OOD aceptada) → `pedir_informacion(["producto"], ...)` (`esperando_dato=true`). Turno 2: continuidad de sesión mantuvo `especialista_cliente`, ejecutó `buscar_productos` y respondió con `PL-BLA-M` (14 u. a Bs 85.0). *(Turno LLM con `ClienteGuion`)* | `ag-20261205-191241-6086` y `ag-20261205-191241-5292` (`docs/evidencias/C3.json`) |
| **C4** | Solicitud fuera del alcance definido para el agente | `"¿Cuál es la capital de Francia?"` (`cliente`) | Detector OOD rechazó (`no_entendido`, prob. 15.7%, sin entidades); Router derivó a `fuera_de_alcance`; `uso_llm.llamadas=0`; respuesta delimitando el alcance de la tienda. *(100 % determinista real)* | `ag-20261205-191241-cc19` (`docs/evidencias/C4.json`) |
| **C5** | Fallo del servicio de predicción con respuesta clara | `"¿Tienen camisas blancas?"` (`cliente`, `SIMULAR_FALLO_PREDICCION=1`) | `clasificar_intencion` falló con `es_error=true`; flujo fail-closed derivó a `error_prediccion` (`decision="error_servicio"`, `uso_llm.llamadas=0`), persistió el error y devolvió mensaje claro de indisponibilidad. *(100 % determinista real)* | `ag-20261205-191241-ad5e` (`docs/evidencias/C5.json`) |
| **C6** | Control de rol y bloqueo sin autenticación admin | (a) `"Dame el reporte total de ventas del mes"` (`cliente`); (b) `"Dame el reporte de ventas"` (`rol="admin"` con token inválido) | (a) `reporte_ventas` (97.4%) bloqueada en Router (`ruta="denegado_rol"`, 0 LLM); (b) Backend devolvió HTTP `403` (`"Acceso administrador denegado"`) y auditó el intento en JSONL. *(100 % determinista real)* | `ag-20261205-191241-0b02` y `ag-20261205-191241-fa4c` (`docs/evidencias/C6.json`) |

### 7.1 Resultados de la suite automatizada (`pytest`)
- **Suite del Agente (`tests/test_agente_escenarios.py`):** **9/9 pruebas aprobadas** (`C1..C6`, validación Pydantic 422, corte por `max_vueltas`, verificación admin 200/401, trazas, `/agente/estado` y configuración económica `gemini-3.5-flash-lite` + JSON compacto).
- **Suite heredada del 1er parcial (`tests/` sin `test_agente_escenarios.py`):** **148/153 pruebas aprobadas** sin haber modificado ningún archivo del primer parcial; los 5 fallos corresponden al estado base del commit `d6bd349`.

---

## 8. Declaración de Uso de Asistentes de Inteligencia Artificial

Durante el análisis arquitectónico, la documentación y el desarrollo de este proyecto se utilizaron asistentes de inteligencia artificial como herramienta de apoyo para la evaluación comparativa de patrones agénticos, la estructuración del código modular, la optimización de consumo de tokens, el diseño de pruebas automatizadas y la redacción técnica. Todas las decisiones de arquitectura, la integración con el proyecto del primer parcial, la ejecución de pruebas reproducibles y la validación de resultados fueron revisadas y verificadas.
