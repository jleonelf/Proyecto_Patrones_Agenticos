"""Patrón 07 · Router y Especialistas: enrutamiento determinista sobre intenciones, OOD, rol y sesión."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

INTENCIONES_CLIENTE = {
    "consultar_stock",
    "consultar_precio",
    "consultar_tallas",
    "recomendar_productos",
    "envios",
    "devoluciones",
    "horarios_ubicacion",
    "metodos_pago",
}

INTENCIONES_ADMIN = {
    "reporte_ventas",
    "productos_mas_vendidos",
    "stock_bajo",
    "ventas_por_categoria",
}

INTENCIONES_CONVERSACIONALES = {"saludo", "despedida"}


@dataclass(frozen=True)
class Ruta:
    """Decisión estructurada del Router indicando especialista/ruta y su motivo."""

    nombre: str
    motivo: str


class Enrutador:
    """Router determinista que decide la ruta sin llamadas al LLM."""

    def decidir(
        self,
        clasificacion_ml: dict[str, Any],
        rol: str,
        sesion: dict[str, Any] | None = None,
    ) -> Ruta:
        intencion = str(clasificacion_ml.get("intencion", "no_entendido"))
        probabilidad = float(clasificacion_ml.get("probabilidad", 0.0))
        confianza_suficiente = bool(clasificacion_ml.get("confianza_suficiente", False))

        # 1. Continuidad de sesión tras solicitud de información (PF-08)
        if sesion and sesion.get("esperando_dato"):
            ultimo = sesion.get("ultimo_especialista")
            if ultimo in {"especialista_cliente", "especialista_admin"}:
                cambio_fuerte_opuesto = False
                if confianza_suficiente and probabilidad >= 0.80:
                    if intencion in INTENCIONES_CONVERSACIONALES:
                        cambio_fuerte_opuesto = True
                    elif ultimo == "especialista_cliente" and intencion in INTENCIONES_ADMIN:
                        cambio_fuerte_opuesto = True
                    elif ultimo == "especialista_admin" and intencion in INTENCIONES_CLIENTE:
                        cambio_fuerte_opuesto = True

                if not cambio_fuerte_opuesto:
                    if ultimo == "especialista_admin" and rol != "admin":
                        return Ruta(
                            nombre="denegado_rol",
                            motivo="Intento de continuar sesión administrativa sin rol 'admin'",
                        )
                    return Ruta(
                        nombre=ultimo,
                        motivo="Continuidad de sesión tras solicitud de información",
                    )

        # 2. Evaluación compuesta para consultas multi-intención cuando MSP estricta marca OOD
        if not confianza_suficiente or intencion == "no_entendido":
            intencion_det = str(clasificacion_ml.get("intencion_detectada", ""))
            top3 = clasificacion_ml.get("top3") or []
            entidades = clasificacion_ml.get("entidades") or {}
            prob_cliente_top3 = sum(
                float(t.get("probabilidad", 0.0))
                for t in top3
                if t.get("intencion") in INTENCIONES_CLIENTE
            )
            prob_admin_top3 = sum(
                float(t.get("probabilidad", 0.0))
                for t in top3
                if t.get("intencion") in INTENCIONES_ADMIN
            )
            tiene_entidad_prenda = any(
                bool(entidades.get(k)) for k in ("producto", "categoria", "talla", "color")
            )

            if intencion_det in INTENCIONES_ADMIN and (
                prob_admin_top3 >= 0.65 or probabilidad >= 0.65
            ):
                if rol == "admin":
                    return Ruta(
                        nombre="especialista_admin",
                        motivo=(
                            f"Consulta administrativa compuesta aceptada por el Router "
                            f"(intención base '{intencion_det}', prob={probabilidad:.1%}, "
                            f"masa admin top-3={prob_admin_top3:.1%})"
                        ),
                    )
                return Ruta(
                    nombre="denegado_rol",
                    motivo="Intención administrativa bloqueada para rol cliente",
                )

            if intencion_det in INTENCIONES_CLIENTE and (
                prob_cliente_top3 >= 0.70 or (probabilidad >= 0.40 and tiene_entidad_prenda)
            ):
                return Ruta(
                    nombre="especialista_cliente",
                    motivo=(
                        f"Consulta compuesta de cliente aceptada por el Router "
                        f"(intención base '{intencion_det}', prob={probabilidad:.1%}, "
                        f"masa cliente top-3={prob_cliente_top3:.1%})"
                    ),
                )

            return Ruta(
                nombre="fuera_de_alcance",
                motivo="Consulta rechazada por el detector OOD del primer parcial (fuera de dominio)",
            )

        # 3. Rutas conversacionales resueltas sin LLM
        if intencion in INTENCIONES_CONVERSACIONALES:
            return Ruta(
                nombre="conversacional",
                motivo=f"Intención conversacional '{intencion}' resuelta de forma determinista sin LLM",
            )

        # 4. Control de rol en código para intenciones administrativas
        if intencion in INTENCIONES_ADMIN:
            if rol == "admin":
                return Ruta(
                    nombre="especialista_admin",
                    motivo=f"Intención administrativa '{intencion}' autorizada para rol 'admin'",
                )
            return Ruta(
                nombre="denegado_rol",
                motivo="Intención administrativa bloqueada para rol cliente",
            )

        # 5. Atención al cliente
        if intencion in INTENCIONES_CLIENTE:
            return Ruta(
                nombre="especialista_cliente",
                motivo=f"Intención '{intencion}' aceptada por detector OOD para rol '{rol}'",
            )

        # 6. Respaldo seguro
        return Ruta(
            nombre="fuera_de_alcance",
            motivo=f"Intención no mapeada en el dominio: '{intencion}'",
        )
