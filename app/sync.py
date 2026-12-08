"""Garde la configuration du panel à jour avec ce qui se passe réellement sur les serveurs.

- Version : « LATEST » est remplacé par la version réellement installée, une fois le serveur démarré.
- Modpacks : le type de serveur utilisé (Forge, NeoForge, Fabric…) et la version sont retenus pour l'affichage.
- Fichiers : server.properties, ops.json et whitelist.json modifiés par une commande (/op, /whitelist…),
  par l'explorateur de fichiers ou à la main sont repris dans les paramètres.
Les mises à jour sont enregistrées dans le SpecStore, sans recréer ni redémarrer le serveur.
"""
from __future__ import annotations

import json
import logging
import re
import threading

from . import mcversion
from .dockerops import LABEL_KIND, LABEL_NAME, Manager, PanelError
from .importer import Importer
from .models import ServerSpec
from .specstore import SpecStore
from .uploads import TYPE_MARKERS, guess_type

log = logging.getLogger("mc-panel.sync")

INTERVAL = 30
MODPACK_TYPES = ("AUTO_CURSEFORGE", "MODRINTH")
UNPINNED = ("", "LATEST", "SNAPSHOT")

# propriété de server.properties -> (variable de l'image, nature, valeur par défaut du jeu)
PROPERTIES = {
    "motd": ("MOTD", "str", "A Minecraft Server"),
    "max-players": ("MAX_PLAYERS", "str", "20"),
    "difficulty": ("DIFFICULTY", "str", "easy"),
    "gamemode": ("MODE", "str", "survival"),
    "pvp": ("PVP", "bool", "true"),
    "hardcore": ("HARDCORE", "bool", "false"),
    "online-mode": ("ONLINE_MODE", "bool", "true"),
    "allow-nether": ("ALLOW_NETHER", "bool", "true"),
    "allow-flight": ("ALLOW_FLIGHT", "bool", "false"),
    "enable-command-block": ("ENABLE_COMMAND_BLOCK", "bool", "false"),
    "force-gamemode": ("FORCE_GAMEMODE", "bool", "false"),
    "view-distance": ("VIEW_DISTANCE", "str", "10"),
    "simulation-distance": ("SIMULATION_DISTANCE", "str", "10"),
    "spawn-protection": ("SPAWN_PROTECTION", "str", "16"),
    "max-world-size": ("MAX_WORLD_SIZE", "str", "29999984"),
    "level-name": ("LEVEL", "str", "world"),
    "level-seed": ("SEED", "str", ""),
    "enforce-whitelist": ("ENFORCE_WHITELIST", "bool", "false"),
}


def parse_properties(text: str) -> dict[str, str]:
    """Lecture simple d'un fichier .properties Java (séquences \\uXXXX, \\: et \\= comprises)."""
    out = {}
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line[0] in "#!":
            continue
        match = re.match(r"((?:\\.|[^=:\\])*)[=:](.*)$", line)
        if not match:
            continue
        unescape = lambda s: re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)),   # noqa: E731
                                    re.sub(r"\\([:=!# \\])", r"\1", s))
        out[unescape(match.group(1).strip())] = unescape(match.group(2).strip())
    return out


def _names(raw: str) -> list[str] | None:
    """Pseudos d'un ops.json / whitelist.json (None si le fichier est absent ou illisible)."""
    try:
        data = json.loads(raw) if raw.strip() else None
    except ValueError:
        return None
    if not isinstance(data, list):
        return None
    return [e["name"] for e in data if isinstance(e, dict) and isinstance(e.get("name"), str) and e["name"]]


def merge_files(spec: ServerSpec, properties: str, ops: str, whitelist: str) -> ServerSpec:
    """Nouvelle configuration tenant compte des fichiers du serveur (identique si rien n'a changé)."""
    new = spec.model_copy(deep=True)
    env = new.env
    props = parse_properties(properties)
    for prop, (key, kind, default) in PROPERTIES.items():
        if prop not in props:
            continue
        value = props[prop]
        if kind == "bool":
            value = "TRUE" if value.strip().lower() == "true" else "FALSE"
            current, default = env.get(key, "").upper() or None, default.upper()
        else:
            current = env.get(key)
        if current is not None:
            if value != current:
                env[key] = value
        elif value != default and not (key == "MOTD" and "powered by Docker" in value):
            env[key] = value           # réglage changé hors du panel : on le reprend

    if "white-list" in props:
        enabled = props["white-list"].strip().lower() == "true"
        if enabled and new.access_mode != "whitelist":
            new.access_mode = "whitelist"
        elif not enabled and new.access_mode == "whitelist":
            new.access_mode = "none"

    for raw, key in ((ops, "OPS"), (whitelist, "WHITELIST")):
        names = _names(raw)
        if names is None:
            continue
        known = [n.strip() for n in env.get(key, "").split(",") if n.strip()]
        if sorted(n.lower() for n in names) != sorted(n.lower() for n in known):
            if names:
                env[key] = ",".join(names)
            else:
                env.pop(key, None)
    return new


class ServerSync:
    def __init__(self, manager: Manager, store: SpecStore, interval: float = INTERVAL):
        self.m = manager
        self.store = store
        self.interval = interval
        self._stop = threading.Event()
        self._lock = threading.Lock()

    def start(self) -> None:
        threading.Thread(target=self._loop, name="sync", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                if self.m.available():
                    for c in self.m.running_managed():
                        if c.labels.get(LABEL_KIND) == "server":
                            self.sync_container(c)
            except Exception:  # noqa: BLE001 - la boucle ne doit jamais s'arrêter
                log.exception("échec de la synchronisation")

    def sync(self, name: str) -> bool:
        return self.sync_container(self.m._get(name))

    # ------------------------------------------------------------------ un serveur
    def _version_from(self, c, spec: ServerSpec) -> str | None:
        read = lambda p: Importer._read_file(c, p).decode("utf-8", errors="replace")   # noqa: E731
        world = spec.env.get("LEVEL") or mcversion.level_name(read("/data/server.properties"))
        version = mcversion.from_log(read("/data/logs/latest.log"))
        if not version:
            try:
                version = mcversion.from_log(c.logs(tail=5000).decode("utf-8", errors="replace"))
            except Exception:  # noqa: BLE001
                version = None
        return (version or mcversion.from_level_dat(Importer._read_file(c, f"/data/{world}/level.dat"))
                or mcversion.from_history(read("/data/version_history.json")))

    def _loader_from(self, c) -> str:
        markers = [m for _, group in TYPE_MARKERS for m in group]
        script = 'for m in "$@"; do [ -e "/data/$m" ] && echo "$m"; done; true'
        try:
            out = self.m._helper(c, ["sh", "-c", script, "sh", *markers], [])
        except PanelError:
            return ""
        found = set(out.split())
        return guess_type(found.__contains__) if found else ""

    def sync_container(self, c) -> bool:
        """Met à jour la configuration enregistrée de ce conteneur. Renvoie True si elle a changé."""
        with self._lock:
            spec = self.m._spec_of(c)
            if spec is None or c.status != "running":
                return False
            name = c.labels.get(LABEL_NAME, spec.name)
            updates = self.store.get(name, c.id)
            read = lambda p: Importer._read_file(c, p).decode("utf-8", errors="replace")   # noqa: E731
            new = merge_files(spec, read("/data/server.properties"), read("/data/ops.json"), read("/data/whitelist.json"))

            server_type = new.env.get("TYPE", "VANILLA").upper()
            ready = self.m.is_ready(c)
            if ready and server_type in MODPACK_TYPES and not updates.get("resolved"):
                resolved = {"type": self._loader_from(c), "version": self._version_from(c, new) or ""}
                if resolved["type"] or resolved["version"]:
                    self.store.put(name, c.id, resolved=resolved)
            elif ready and server_type not in MODPACK_TYPES and new.env.get("VERSION", "").upper() in UNPINNED:
                version = self._version_from(c, new)
                if version:
                    new.env["VERSION"] = version      # « LATEST » devient la version réellement installée

            if new != spec:
                self.store.put(name, c.id, spec=new.model_dump())
                return True
            return False
