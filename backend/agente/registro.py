"""Persistencia y consulta de trazas auditables del agente en formato JSONL."""

from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any


class RegistroTrazas:
    """Lee y escribe ejecuciones del agente en un archivo JSONL UTF-8."""

    def __init__(self, ruta_archivo: Path) -> None:
        self.ruta_archivo = Path(ruta_archivo)
        self._lock = threading.Lock()

    @staticmethod
    def generar_id() -> str:
        """Genera un identificador único ordenable por fecha y hora."""
        ahora = datetime.now().strftime("%Y%m%d-%H%M%S")
        sufijo = uuid.uuid4().hex[:4]
        return f"ag-{ahora}-{sufijo}"

    def guardar(self, traza: dict[str, Any]) -> None:
        """Agrega una ejecución completa como una línea JSON en disco."""
        linea = json.dumps(traza, ensure_ascii=False, default=str)
        with self._lock:
            self.ruta_archivo.parent.mkdir(parents=True, exist_ok=True)
            with self.ruta_archivo.open("a", encoding="utf-8") as archivo:
                archivo.write(linea + "\n")

    def _leer_todas(self) -> list[dict[str, Any]]:
        if not self.ruta_archivo.is_file():
            return []
        trazas: list[dict[str, Any]] = []
        with self._lock:
            with self.ruta_archivo.open("r", encoding="utf-8") as archivo:
                for linea in archivo:
                    limpia = linea.strip()
                    if not limpia:
                        continue
                    try:
                        trazas.append(json.loads(limpia))
                    except json.JSONDecodeError:
                        continue
        return trazas

    def listar(self, limite: int = 20) -> list[dict[str, Any]]:
        """Retorna las últimas `limite` trazas en orden descendente (más reciente primero)."""
        if limite <= 0:
            return []
        trazas = self._leer_todas()
        return list(reversed(trazas[-limite:]))

    def obtener(self, id_ejecucion: str) -> dict[str, Any] | None:
        """Busca una traza exacta por su `id_ejecucion`."""
        for traza in reversed(self._leer_todas()):
            if traza.get("id_ejecucion") == id_ejecucion:
                return traza
        return None

    def contar(self) -> int:
        """Cantidad de registros válidos almacenados."""
        return len(self._leer_todas())
