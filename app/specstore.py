"""Mises à jour de la configuration d'un serveur sans le recréer.

La configuration d'origine est dans un label du conteneur, qui ne peut pas changer tant que le conteneur existe.
Les mises à jour découvertes sur un serveur en marche (version réelle, /op, server.properties…) sont gardées ici,
dans `<PANEL_DATA_DIR>/specs/<nom>.json`, liées à l'identifiant du conteneur : dès que le panel recrée le serveur
(nouvel identifiant), la configuration du nouveau label redevient la référence.
"""
from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path

_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,30}$")


class SpecStore:
    def __init__(self, data_dir: Path):
        self.dir = Path(data_dir) / "specs"
        self._lock = threading.Lock()

    def _path(self, name: str) -> Path | None:
        return self.dir / f"{name}.json" if _NAME_RE.match(name or "") else None

    def _read(self, name: str) -> dict:
        path = self._path(name)
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path else {}
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def get(self, name: str, container_id: str) -> dict:
        """Mises à jour connues pour CE conteneur (vide s'il a été recréé depuis)."""
        data = self._read(name)
        return data if data.get("container") == container_id else {}

    def put(self, name: str, container_id: str, *, spec: dict | None = None, resolved: dict | None = None) -> None:
        path = self._path(name)
        if path is None:
            return
        with self._lock:
            data = self.get(name, container_id) or {"container": container_id}
            if spec is not None:
                data["spec"] = spec
            if resolved is not None:
                data["resolved"] = resolved
            try:
                self.dir.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, path)
            except OSError:
                pass

    def drop(self, name: str) -> None:
        path = self._path(name)
        if path is not None:
            try:
                path.unlink()
            except OSError:
                pass
