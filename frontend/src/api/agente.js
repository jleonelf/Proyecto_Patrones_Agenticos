const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'

/**
 * Envía una consulta al Agente IA (`POST /agente/mensaje`).
 * Solo adjunta `X-Admin-Token` cuando `rol === 'admin'` y existe token autenticado.
 */
export async function enviarMensajeAgente(texto, rol = 'cliente', sesionId = null, adminToken = null) {
  const headers = { 'Content-Type': 'application/json' }
  if (rol === 'admin' && adminToken) {
    headers['X-Admin-Token'] = adminToken
  }

  const response = await fetch(`${API_BASE_URL}/agente/mensaje`, {
    method: 'POST',
    headers,
    body: JSON.stringify({ texto, rol, sesion_id: sesionId }),
  })

  const data = await response.json().catch(() => ({}))
  return {
    ok: response.ok,
    status: response.status,
    data,
  }
}

/**
 * Valida la clave de administrador en el backend (`POST /agente/admin/verificar`).
 */
export async function verificarTokenAdmin(token) {
  const response = await fetch(`${API_BASE_URL}/agente/admin/verificar`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-Admin-Token': token,
    },
    body: JSON.stringify({ token }),
  })

  const data = await response.json().catch(() => ({}))
  return {
    ok: response.ok,
    status: response.status,
    autorizado: Boolean(data.autorizado),
    mensaje: data.mensaje || data.detalle || 'No se pudo verificar la clave.',
  }
}

/**
 * Consulta el diagnóstico en vivo de los componentes del agente (`GET /agente/estado`).
 */
export async function obtenerEstadoAgente() {
  const response = await fetch(`${API_BASE_URL}/agente/estado`)
  if (!response.ok) {
    throw new Error('No se pudo obtener el estado del Agente IA.')
  }
  return response.json()
}

/**
 * Lista las ejecuciones recientes registradas en JSONL (`GET /agente/trazas`).
 */
export async function listarTrazasAgente(limite = 10) {
  const response = await fetch(`${API_BASE_URL}/agente/trazas?limite=${limite}`)
  if (!response.ok) {
    throw new Error('No se pudo cargar el historial de trazas.')
  }
  return response.json()
}

/**
 * Recupera una traza específica por su `id_ejecucion` (`GET /agente/trazas/{id}`).
 */
export async function obtenerTrazaAgente(idEjecucion) {
  const response = await fetch(`${API_BASE_URL}/agente/trazas/${encodeURIComponent(idEjecucion)}`)
  if (!response.ok) {
    throw new Error(`No se pudo cargar la traza ${idEjecucion}.`)
  }
  return response.json()
}
