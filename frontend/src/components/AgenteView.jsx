import React, { useEffect, useState } from 'react'
import '../assets/agente.css'
import {
  enviarMensajeAgente,
  listarTrazasAgente,
  obtenerEstadoAgente,
  obtenerTrazaAgente,
  verificarTokenAdmin,
} from '../api/agente.js'
import AgenteTrazaPanel from './AgenteTrazaPanel.jsx'

const STORAGE_ADMIN_TOKEN = 'aura_agente_admin_token'

const PRESETS_CLIENTE = [
  { label: 'C1 · Jeans talla 32 y precio', texto: '¿Tienen jeans negros en talla 32 y cuánto cuestan?' },
  { label: 'Políticas de envío', texto: '¿Cuáles son las políticas de envíos y devoluciones?' },
  { label: 'C3 · Consulta incompleta', texto: '¿Tienen disponible en talla M?' },
  { label: 'C4 · Fuera de alcance (OOD)', texto: '¿Cuál es la capital de Francia?' },
  { label: 'C6 · Intentar reporte admin', texto: 'Dame el reporte total de ventas del mes' },
]

const PRESETS_ADMIN = [
  {
    label: 'C2 · Diagnóstico integral',
    texto: '¿Qué productos tienen stock bajo, cuál es el valor del inventario y qué prendas no tienen rotación?',
  },
  { label: 'Ventas por categoría y fecha', texto: 'Muéstrame el reporte de ventas por categoría y por fecha' },
  { label: 'Top más vendidos', texto: '¿Cuáles son los productos más vendidos?' },
  { label: 'Solicitud admin ambigua', texto: 'Necesito un reporte' },
]

function nuevoSesionId() {
  return `web-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`
}

export default function AgenteView() {
  const [rol, setRol] = useState('cliente')
  const [adminToken, setAdminToken] = useState(() => sessionStorage.getItem(STORAGE_ADMIN_TOKEN) || '')
  const [mostrarAuthAdmin, setMostrarAuthAdmin] = useState(false)
  const [tokenInput, setTokenInput] = useState('')
  const [errorAuth, setErrorAuth] = useState('')
  const [verificandoAuth, setVerificandoAuth] = useState(false)

  const [sesionId, setSesionId] = useState(nuevoSesionId)
  const [texto, setTexto] = useState('')
  const [mensajes, setMensajes] = useState([])
  const [esperandoDato, setEsperandoDato] = useState(false)
  const [camposFaltantes, setCamposFaltantes] = useState([])
  const [procesando, setProcesando] = useState(false)

  const [estadoAgente, setEstadoAgente] = useState(null)
  const [trazaActiva, setTrazaActiva] = useState(null)
  const [historialTrazas, setHistorialTrazas] = useState([])

  async function cargarDiagnosticoYHistorial() {
    try {
      const [estado, hist] = await Promise.all([
        obtenerEstadoAgente(),
        listarTrazasAgente(15),
      ])
      setEstadoAgente(estado)
      setHistorialTrazas(hist.trazas || [])
    } catch {
      // Si el backend está apagado, la barra muestra estado offline
    }
  }

  useEffect(() => {
    cargarDiagnosticoYHistorial()
  }, [])

  function seleccionarModoCliente() {
    setRol('cliente')
    setMostrarAuthAdmin(false)
    setErrorAuth('')
  }

  function seleccionarModoAdmin() {
    if (adminToken) {
      setRol('admin')
      setMostrarAuthAdmin(false)
      return
    }
    setMostrarAuthAdmin(true)
    setErrorAuth('')
  }

  async function manejarVerificarAdmin(e) {
    e.preventDefault()
    if (!tokenInput.trim()) {
      setErrorAuth('Ingresa la clave de administrador.')
      return
    }
    setVerificandoAuth(true)
    setErrorAuth('')
    try {
      const res = await verificarTokenAdmin(tokenInput.trim())
      if (res.autorizado) {
        sessionStorage.setItem(STORAGE_ADMIN_TOKEN, tokenInput.trim())
        setAdminToken(tokenInput.trim())
        setRol('admin')
        setMostrarAuthAdmin(false)
        setTokenInput('')
      } else {
        setErrorAuth(res.mensaje || 'Clave de administrador incorrecta.')
      }
    } catch {
      setErrorAuth('No se pudo contactar al backend para verificar la clave.')
    } finally {
      setVerificandoAuth(false)
    }
  }

  function cerrarSesionAdmin() {
    sessionStorage.removeItem(STORAGE_ADMIN_TOKEN)
    setAdminToken('')
    setRol('cliente')
    setMostrarAuthAdmin(false)
  }

  function iniciarNuevaSesion() {
    setSesionId(nuevoSesionId())
    setMensajes([])
    setEsperandoDato(false)
    setCamposFaltantes([])
    setTrazaActiva(null)
  }

  async function enviarConsulta(textoAEnviar) {
    const limpio = (textoAEnviar ?? texto).trim()
    if (limpio.length < 3 || limpio.length > 500 || procesando) return

    setProcesando(true)
    setMensajes((prev) => [...prev, { tipo: 'user', texto: limpio, rol }])
    if (textoAEnviar === undefined) {
      setTexto('')
    }

    try {
      const resp = await enviarMensajeAgente(
        limpio,
        rol,
        sesionId,
        rol === 'admin' ? adminToken : null,
      )

      if (!resp.ok) {
        const detalle = resp.data?.detalle || 'No se pudo procesar la consulta.'
        setMensajes((prev) => [
          ...prev,
          {
            tipo: 'assistant',
            texto: detalle,
            ruta: resp.data?.ruta?.nombre || 'denegado_rol',
            decision: resp.data?.decision || 'denegado_rol',
            id_ejecucion: resp.data?.id_ejecucion,
          },
        ])
        if (resp.data?.id_ejecucion) {
          const t = await obtenerTrazaAgente(resp.data.id_ejecucion).catch(() => null)
          if (t) setTrazaActiva(t)
        }
        await cargarDiagnosticoYHistorial()
        return
      }

      const traza = resp.data
      setTrazaActiva(traza)
      setEsperandoDato(Boolean(traza.esperando_dato))
      setCamposFaltantes(traza.campos_faltantes || [])

      setMensajes((prev) => [
        ...prev,
        {
          tipo: 'assistant',
          texto: traza.respuesta,
          ruta: traza.ruta?.nombre,
          decision: traza.decision,
          id_ejecucion: traza.id_ejecucion,
        },
      ])
      await cargarDiagnosticoYHistorial()
    } catch {
      setMensajes((prev) => [
        ...prev,
        {
          tipo: 'assistant',
          texto: 'No fue posible conectar con el servidor FastAPI en http://localhost:8000.',
          ruta: 'error_conexion',
          decision: 'error_servicio',
        },
      ])
    } finally {
      setProcesando(false)
    }
  }

  async function seleccionarTrazaHistorial(idEjecucion) {
    if (!idEjecucion) return
    try {
      const traza = await obtenerTrazaAgente(idEjecucion)
      setTrazaActiva(traza)
    } catch {
      // Ignorar si no existe
    }
  }

  const longitudValida = texto.trim().length >= 3 && texto.trim().length <= 500
  const presets = rol === 'admin' ? PRESETS_ADMIN : PRESETS_CLIENTE

  return (
    <div className={`agente-workspace ${rol === 'admin' ? 'role-admin' : 'role-cliente'}`}>
      {/* Barra de diagnóstico en vivo */}
      <div className="agente-status-bar">
        <div className="agente-status-pills">
          <span className={`status-pill ${estadoAgente?.modelo_ml_disponible ? 'is-ok' : 'is-warn'}`}>
            <span className="status-pill-dot" />
            Modelo ML (14 clases)
          </span>
          <span className={`status-pill ${estadoAgente?.ood_disponible ? 'is-ok' : 'is-warn'}`}>
            <span className="status-pill-dot" />
            Detector OOD
          </span>
          <span className={`status-pill ${estadoAgente?.llm_configurado ? 'is-ok' : 'is-warn'}`}>
            <span className="status-pill-dot" />
            {estadoAgente?.llm_configurado
              ? `Gemini LLM (${estadoAgente.modelo_llm})`
              : 'Gemini LLM (sin GEMINI_API_KEY)'}
          </span>
          <span className={`status-pill ${estadoAgente?.tienda_cargada ? 'is-ok' : 'is-warn'}`}>
            <span className="status-pill-dot" />
            Base de Datos {estadoAgente?.tienda_cargada ? 'Activa' : 'Sin datos'}
          </span>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <span className="font-mono" style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
            Sesión: {sesionId}
          </span>
          <button type="button" className="agente-btn-ghost" onClick={iniciarNuevaSesion}>
            Nueva sesión
          </button>
        </div>
      </div>

      {/* Layout 2 columnas: Interacción (izquierda) + Traza (derecha) */}
      <div className="agente-grid">
        <section className="agente-panel">
          <div className="agente-panel-header">
            <div>
              <span className="agente-specialist-badge">
                {rol === 'admin' ? 'Especialista Admin · Analítica' : 'Especialista Cliente · Catálogo'}
              </span>
              <h2 className="agente-title">
                {rol === 'admin' ? 'Analista Ejecutivo IA' : 'Concierge de Compras IA'}
              </h2>
            </div>

            <div className="role-switch-group">
              <button
                type="button"
                className={`role-switch-btn ${rol === 'cliente' ? 'active' : ''}`}
                onClick={seleccionarModoCliente}
              >
                Modo Cliente
              </button>
              <button
                type="button"
                className={`role-switch-btn ${rol === 'admin' ? 'active' : ''}`}
                onClick={seleccionarModoAdmin}
              >
                Modo Administrador
              </button>
              {adminToken && (
                <button
                  type="button"
                  className="agente-btn-ghost"
                  onClick={cerrarSesionAdmin}
                  title="Cerrar sesión administrativa"
                >
                  Cerrar sesión admin
                </button>
              )}
            </div>
          </div>

          <div className="agente-tools-strip">
            <strong>Herramientas activas:</strong>
            {rol === 'admin' ? (
              <>
                <span className="tool-chip-mini">obtener_reporte_admin</span>
                <span className="tool-chip-mini">consultar_valor_inventario</span>
                <span className="tool-chip-mini">consultar_productos_sin_rotacion</span>
                <span className="tool-chip-mini">pedir_informacion</span>
              </>
            ) : (
              <>
                <span className="tool-chip-mini">buscar_productos</span>
                <span className="tool-chip-mini">consultar_politica</span>
                <span className="tool-chip-mini">pedir_informacion</span>
              </>
            )}
          </div>

          {mostrarAuthAdmin && (
            <form className="admin-auth-drawer" onSubmit={manejarVerificarAdmin}>
              <input
                type="password"
                className="admin-auth-input"
                placeholder="Clave de administrador (AGENTE_ADMIN_TOKEN)"
                value={tokenInput}
                onChange={(e) => setTokenInput(e.target.value)}
              />
              <button type="submit" className="agente-btn-primary" disabled={verificandoAuth}>
                {verificandoAuth ? 'Verificando...' : 'Activar Admin'}
              </button>
              <button
                type="button"
                className="agente-btn-ghost"
                onClick={() => setMostrarAuthAdmin(false)}
              >
                Cancelar
              </button>
              {errorAuth && <div className="admin-auth-error">{errorAuth}</div>}
            </form>
          )}

          {/* Presets rápidos por rol */}
          <div className="agente-presets">
            {presets.map((p) => (
              <button
                key={p.label}
                type="button"
                className="preset-chip"
                onClick={() => enviarConsulta(p.texto)}
                disabled={procesando}
              >
                {p.label}
              </button>
            ))}
          </div>

          {/* Banner de continuidad de sesión */}
          {esperandoDato && (
            <div className="clarification-banner">
              <span>
                Esperando aclaración en esta sesión — tu siguiente respuesta continuará con el mismo
                especialista.
              </span>
              {camposFaltantes.length > 0 && (
                <div className="missing-fields-list">
                  {camposFaltantes.map((campo) => (
                    <span key={campo} className="missing-field-chip">
                      falta: {campo}
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Mensajes */}
          <div className="agente-chat-log">
            {mensajes.length === 0 && (
              <div className="agente-msg assistant">
                Hola, soy el Agente IA de Atelier Andino. Selecciona un caso rápido arriba o escribe
                una consulta para ver en vivo el clasificador del 1er parcial, el Router y el uso de
                herramientas sobre la base de datos.
              </div>
            )}

            {mensajes.map((m, idx) => (
              <div key={idx} className={`agente-msg ${m.tipo}`}>
                <div>{m.texto}</div>
                {m.tipo === 'assistant' && (m.ruta || m.decision) && (
                  <div className="agente-msg-meta">
                    {m.ruta && <span className="semantic-badge badge-conv">Ruta: {m.ruta}</span>}
                    {m.decision && <span className="semantic-badge badge-ok">Decisión: {m.decision}</span>}
                    {m.id_ejecucion && (
                      <span className="font-mono" style={{ color: 'var(--text-muted)' }}>
                        {m.id_ejecucion}
                      </span>
                    )}
                  </div>
                )}
              </div>
            ))}

            {procesando && (
              <div className="agente-processing">
                Ejecutando clasificar_intencion (ML + OOD) → Router → Especialista...
              </div>
            )}
          </div>

          {/* Composer */}
          <form
            className="agente-composer"
            onSubmit={(e) => {
              e.preventDefault()
              enviarConsulta()
            }}
          >
            <div className="agente-input-row">
              <textarea
                className="agente-textarea"
                placeholder={
                  esperandoDato
                    ? 'Escribe el dato solicitado (ej. polera blanca)...'
                    : 'Escribe una consulta de prueba (3 a 500 caracteres)...'
                }
                value={texto}
                onChange={(e) => setTexto(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault()
                    enviarConsulta()
                  }
                }}
              />
              <button
                type="submit"
                className="agente-btn-primary"
                disabled={!longitudValida || procesando}
              >
                Enviar
              </button>
            </div>
            <div className="agente-composer-footer">
              <span>Enter para enviar · Shift+Enter para salto de línea</span>
              <span className={`char-counter ${texto.trim().length > 500 ? 'invalid' : ''}`}>
                {texto.trim().length} / 500 caracteres (mín. 3)
              </span>
            </div>
          </form>
        </section>

        {/* Columna derecha: panel de traza */}
        <AgenteTrazaPanel
          traza={trazaActiva}
          historialTrazas={historialTrazas}
          onSeleccionarTraza={seleccionarTrazaHistorial}
          onRefrescarHistorial={cargarDiagnosticoYHistorial}
        />
      </div>
    </div>
  )
}
