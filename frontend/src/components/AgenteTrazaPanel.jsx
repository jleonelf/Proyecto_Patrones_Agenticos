import React, { useState } from 'react'

function claseBadgeRuta(rutaNombre) {
  switch (rutaNombre) {
    case 'especialista_cliente':
      return 'badge-cliente'
    case 'especialista_admin':
      return 'badge-admin'
    case 'conversacional':
      return 'badge-conv'
    case 'fuera_de_alcance':
      return 'badge-ood'
    case 'denegado_rol':
      return 'badge-denegado'
    case 'error_prediccion':
      return 'badge-error'
    default:
      return 'badge-conv'
  }
}

function claseBadgeDecision(decision) {
  switch (decision) {
    case 'responder':
      return 'badge-ok'
    case 'pedir_informacion':
      return 'badge-pedir'
    case 'fuera_de_alcance':
      return 'badge-ood'
    case 'denegado_rol':
      return 'badge-denegado'
    case 'error_servicio':
    case 'tope_alcanzado':
      return 'badge-error'
    default:
      return 'badge-conv'
  }
}

export default function AgenteTrazaPanel({
  traza,
  historialTrazas = [],
  onSeleccionarTraza,
  onRefrescarHistorial,
}) {
  const [mostrarTop3, setMostrarTop3] = useState(false)
  const [pasosExpandidos, setPasosExpandidos] = useState({})
  const [copiado, setCopiado] = useState(false)

  function togglePaso(pasoNum) {
    setPasosExpandidos((prev) => ({ ...prev, [pasoNum]: !prev[pasoNum] }))
  }

  async function copiarId() {
    if (!traza?.id_ejecucion) return
    try {
      await navigator.clipboard.writeText(traza.id_ejecucion)
      setCopiado(true)
      setTimeout(() => setCopiado(false), 1800)
    } catch {
      setCopiado(false)
    }
  }

  const ml = traza?.clasificacion_ml || null
  const probPct = ml ? Math.round(Number(ml.probabilidad || 0) * 1000) / 10 : 0
  const entidadesActivas = ml?.entidades
    ? Object.entries(ml.entidades).filter(([, valor]) => valor !== null && valor !== '')
    : []

  return (
    <section className="agente-panel">
      <div className="agente-panel-header">
        <div>
          <span className="agente-specialist-badge">Observabilidad en Vivo</span>
          <h2 className="agente-title">Traza Agéntica y Decisiones</h2>
        </div>
        {onRefrescarHistorial && (
          <button
            type="button"
            className="agente-btn-ghost"
            onClick={onRefrescarHistorial}
          >
            Actualizar historial
          </button>
        )}
      </div>

      <div className="traza-body">
        {/* Historial interactivo de ejecuciones */}
        <div className="traza-history-bar">
          <span style={{ fontSize: '0.78rem', fontWeight: 700, color: 'var(--text-muted)' }}>
            Historial ({historialTrazas.length}):
          </span>
          <select
            className="traza-history-select"
            value={traza?.id_ejecucion || ''}
            onChange={(e) => onSeleccionarTraza && onSeleccionarTraza(e.target.value)}
            aria-label="Seleccionar traza histórica"
          >
            {historialTrazas.length === 0 && <option value="">Sin ejecuciones registradas</option>}
            {historialTrazas.map((item) => (
              <option key={item.id_ejecucion} value={item.id_ejecucion}>
                {item.id_ejecucion} · [{item.ruta?.nombre || 'ruta'}] · {(item.entrada || '').slice(0, 38)}
              </option>
            ))}
          </select>
        </div>

        {!traza ? (
          <div className="traza-block">
            <p style={{ fontSize: '0.88rem', color: 'var(--text-muted)' }}>
              Envía una consulta o selecciona un caso rápido para inspeccionar paso a paso la
              clasificación ML/OOD, el enrutamiento (Patrón 07) y las herramientas ejecutadas
              (Patrón 01).
            </p>
          </div>
        ) : (
          <>
            {/* 1. Clasificador ML (1er Parcial) */}
            <div className="traza-block">
              <div className="traza-block-title">
                <span>1 · Clasificador ML + OOD (1er Parcial)</span>
                {ml && (
                  <span className={`semantic-badge ${ml.confianza_suficiente ? 'badge-ok' : 'badge-ood'}`}>
                    {ml.confianza_suficiente ? 'OOD: Aceptada' : 'OOD: Rechazada'}
                  </span>
                )}
              </div>

              {ml ? (
                <>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                    <span style={{ fontWeight: 700, fontSize: '0.92rem' }}>
                      Intención: <code>{ml.intencion}</code>
                    </span>
                    <span className="font-mono" style={{ fontSize: '0.84rem', fontWeight: 700 }}>
                      {probPct.toFixed(1)}%
                    </span>
                  </div>
                  <div className="prob-bar-track">
                    <div className="prob-bar-fill" style={{ width: `${Math.min(100, probPct)}%` }} />
                  </div>

                  {entidadesActivas.length > 0 && (
                    <div className="entities-row">
                      {entidadesActivas.map(([clave, valor]) => (
                        <span key={clave} className="entity-tag">
                          {clave}: {String(valor)}
                        </span>
                      ))}
                    </div>
                  )}

                  {Array.isArray(ml.top3) && ml.top3.length > 0 && (
                    <div>
                      <button
                        type="button"
                        className="agente-btn-ghost"
                        style={{ padding: '4px 10px', fontSize: '0.74rem' }}
                        onClick={() => setMostrarTop3((prev) => !prev)}
                      >
                        {mostrarTop3 ? 'Ocultar Top-3' : 'Ver Top-3 predicciones'}
                      </button>
                      {mostrarTop3 && (
                        <pre className="tool-json-pre" style={{ marginTop: 6 }}>
                          {ml.top3
                            .map((t, idx) => `${idx + 1}. ${t.intencion}: ${(t.probabilidad * 100).toFixed(1)}%`)
                            .join('\n')}
                        </pre>
                      )}
                    </div>
                  )}
                </>
              ) : (
                <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>
                  No se emitió clasificación ML (bloqueo previo o fallo del servicio).
                </p>
              )}
            </div>

            {/* 2. Router y Especialistas (Patrón 07) */}
            <div className="traza-block">
              <div className="traza-block-title">
                <span>2 · Router y Especialistas (Patrón 07)</span>
                <span className={`semantic-badge ${claseBadgeRuta(traza.ruta?.nombre)}`}>
                  {traza.ruta?.nombre || 'sin_ruta'}
                </span>
              </div>
              <p style={{ fontSize: '0.84rem', color: 'var(--text-body)' }}>
                {traza.ruta?.motivo || 'Sin motivo registrado.'}
              </p>
            </div>

            {/* 3. Tool Use (Patrón 01) */}
            <div className="traza-block">
              <div className="traza-block-title">
                <span>3 · Tool Use Ejecutado (Patrón 01)</span>
                <span>{traza.herramientas?.length || 0} paso(s)</span>
              </div>

              {(!traza.herramientas || traza.herramientas.length === 0) ? (
                <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>
                  Sin herramientas ejecutadas en esta solicitud.
                </p>
              ) : (
                traza.herramientas.map((h) => {
                  const abierto = Boolean(pasosExpandidos[h.paso])
                  return (
                    <div key={`${h.paso}-${h.nombre}`} className="tool-card">
                      <button
                        type="button"
                        className="tool-card-toggle"
                        onClick={() => togglePaso(h.paso)}
                      >
                        <span>
                          <strong>#{h.paso}</strong> <code>{h.nombre}</code>
                        </span>
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                          <span className="font-mono" style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                            {h.duracion_ms} ms
                          </span>
                          <span className={`semantic-badge ${h.es_error ? 'badge-error' : 'badge-ok'}`}>
                            {h.es_error ? 'Error' : 'OK'}
                          </span>
                        </span>
                      </button>
                      {abierto && (
                        <div className="tool-card-body">
                          <div>
                            <strong>Argumentos:</strong>
                            <pre className="tool-json-pre">
                              {JSON.stringify(h.argumentos || {}, null, 2)}
                            </pre>
                          </div>
                          <div>
                            <strong>Resumen:</strong> {h.resumen_resultado}
                          </div>
                        </div>
                      )}
                    </div>
                  )
                })
              )}
            </div>

            {/* 4. Decisión, Uso LLM y Registro */}
            <div className="traza-block">
              <div className="traza-block-title">
                <span>4 · Decisión, Uso LLM y Registro</span>
                <span className={`semantic-badge ${claseBadgeDecision(traza.decision)}`}>
                  {traza.decision}
                </span>
              </div>

              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, fontSize: '0.8rem', color: 'var(--text-body)' }}>
                <span>Modelo: <code>{traza.uso_llm?.modelo || '-'}</code></span>
                <span>Llamadas LLM: <strong>{traza.uso_llm?.llamadas ?? 0}</strong></span>
                <span>
                  Tokens: <strong>{traza.uso_llm?.tokens_entrada ?? 0}</strong> in /{' '}
                  <strong>{traza.uso_llm?.tokens_salida ?? 0}</strong> out
                </span>
              </div>

              {Array.isArray(traza.errores) && traza.errores.length > 0 && (
                <div
                  style={{
                    padding: '8px 10px',
                    borderRadius: 8,
                    background: '#fef2f2',
                    border: '1px solid #fecaca',
                    fontSize: '0.78rem',
                    color: '#991b1b',
                  }}
                >
                  <strong>Errores registrados:</strong>
                  <ul style={{ marginLeft: 16, marginTop: 4 }}>
                    {traza.errores.map((err, i) => (
                      <li key={i}>{err}</li>
                    ))}
                  </ul>
                </div>
              )}

              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                <span className="font-mono" style={{ fontSize: '0.76rem', color: 'var(--text-muted)' }}>
                  ID: {traza.id_ejecucion}
                </span>
                <button type="button" className="agente-btn-ghost" onClick={copiarId}>
                  {copiado ? 'ID copiado' : 'Copiar id_ejecucion'}
                </button>
              </div>
            </div>
          </>
        )}
      </div>
    </section>
  )
}
