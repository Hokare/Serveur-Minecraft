"""Réglages du panel stockés dans `<PANEL_DATA_DIR>/settings.json` (ex. clé API CurseForge).

Les secrets ne sont jamais renvoyés par l'API : seulement le fait qu'ils sont configurés.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path

log = logging.getLogger("mc-panel.settings")


class PanelSettings:
    def __init__(self, data_dir: Path):
        self.path = Path(data_dir) / "settings.json"
        self._lock = threading.Lock()
        try:
            self._data = json.loads(self.path.read_text())
            if not isinstance(self._data, dict):
                self._data = {}
        except (OSError, ValueError):
            self._data = {}

    def get(self, key: str) -> str | None:
        value = self._data.get(key)
        return value if isinstance(value, str) and value else None

    def set(self, key: str, value: str | None) -> None:
        with self._lock:
            if value:
                self._data[key] = value
            else:
                self._data.pop(key, None)
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps(self._data))
                try:
                    os.chmod(tmp, 0o600)
                except OSError:
                    pass
                os.replace(tmp, self.path)
            except OSError as exc:
                log.warning("Impossible d'enregistrer les réglages (%s) : ils seront perdus au redémarrage.", exc)
