"""Création d'un serveur à partir de fichiers existants : envoyés depuis le PC, ou déjà présents sur la machine.

Depuis le PC : les fichiers (ou une archive .zip / .tar.gz) sont d'abord déposés dans une zone d'attente du volume
du panel, puis copiés dans un nouveau volume Docker `mc-data-<nom>`.
Dossier de la machine : le serveur utilise le dossier choisi directement.
"""
from __future__ import annotations

import base64
import os
import re
import shutil
import tarfile
import time
import uuid
import zipfile
from pathlib import Path

from docker.errors import APIError, ContainerError, NotFound
from docker.types import Mount
from pydantic import ValidationError

from . import mcversion
from .backups import Backups
from .dockerops import SERVER_IMAGE, Manager, PanelError
from .files import FileManager
from .models import ServerSpec

UPLOAD_DIR = Path(os.environ.get("PANEL_DATA_DIR", "./data")) / "uploads"
MAX_TOTAL = int(os.environ.get("PANEL_MAX_IMPORT_MB", "8192")) * 1024 * 1024
MAX_FILES = 100_000
SESSION_TTL = 24 * 3600
ARCHIVE_SUFFIXES = (".zip", ".tar.gz", ".tgz", ".tar")
# Dossiers de la machine que l'on peut parcourir (jamais /etc, /proc, etc.).
BROWSE_ROOTS = ("/home", "/srv", "/opt", "/root", "/mnt", "/media", "/var/lib/docker/volumes")

_ID_RE = re.compile(r"^[0-9a-f]{32}$")
# Indices (chemins relatifs à la racine du serveur) pour deviner le type.
TYPE_MARKERS = (
    ("NEOFORGE", ("libraries/net/neoforged",)),
    ("FORGE", ("libraries/net/minecraftforge",)),
    ("QUILT", (".quilt",)),
    ("FABRIC", (".fabric", "fabric-server-launch.jar", "fabric-server-launcher.properties")),
    ("PURPUR", ("purpur.yml",)),
    ("PAPER", ("config/paper-global.yml", "paper.yml", "paper-global.yml")),
    ("SPIGOT", ("spigot.yml",)),
)


def guess_type(exists) -> str:
    """`exists(chemin_relatif) -> bool`."""
    for server_type, markers in TYPE_MARKERS:
        if any(exists(m) for m in markers):
            return server_type
    return "VANILLA"


def detect_version(root: Path, kind: str) -> str | None:
    """Version d'un dossier envoyé : level.dat, puis version_history.json, puis le journal."""
    def read(path: Path, limit: int) -> bytes:
        if not path.is_file() or path.is_symlink():
            return b""
        with open(path, "rb") as handle:
            return handle.read(limit)

    text = lambda p: read(p, 2_000_000).decode("utf-8", errors="replace")   # noqa: E731
    world = root if kind == "world" else root / mcversion.level_name(text(root / "server.properties"))
    return (mcversion.from_level_dat(read(world / "level.dat", mcversion.MAX_LEVEL_DAT))
            or mcversion.from_history(text(root / "version_history.json"))
            or mcversion.from_log(text(root / "logs" / "latest.log")))


class Uploads:
    def __init__(self, manager: Manager, backups: Backups, root: Path = UPLOAD_DIR):
        self.m = manager
        self.backups = backups
        self.root = Path(root)
        self._totals: dict[str, tuple[int, int]] = {}      # session -> (octets, fichiers) reçus

    def totals(self, session: str) -> tuple[int, int]:
        return self._totals.get(session, (0, 0))

    def account(self, session: str, size: int) -> None:
        used, count = self.totals(session)
        self._totals[session] = (used + size, count + 1)

    # ------------------------------------------------------------------ zone d'attente
    def _dir(self, session: str) -> Path:
        if not _ID_RE.match(session):
            raise PanelError(400, "Identifiant d'envoi invalide.")
        path = self.root / session
        if not path.is_dir():
            raise PanelError(404, "Envoi introuvable (expiré ou annulé).")
        return path

    def start(self) -> str:
        self.purge()
        session = uuid.uuid4().hex
        (self.root / session / "files").mkdir(parents=True)
        return session

    def purge(self) -> None:
        if not self.root.is_dir():
            return
        for entry in self.root.iterdir():
            if entry.is_dir() and time.time() - entry.stat().st_mtime > SESSION_TTL:
                shutil.rmtree(entry, ignore_errors=True)

    def cancel(self, session: str) -> None:
        shutil.rmtree(self._dir(session), ignore_errors=True)

    def target(self, session: str, rel: str) -> Path:
        """Chemin sûr où écrire un fichier envoyé."""
        rel = FileManager.clean(rel.replace("\\", "/"))
        if not rel:
            raise PanelError(400, "Chemin de fichier requis.")
        base = self._dir(session) / "files"
        path = base / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def usage(self, session: str) -> tuple[int, int]:
        total = count = 0
        for folder, _, names in os.walk(self._dir(session) / "files"):
            for name in names:
                total += os.path.getsize(os.path.join(folder, name))
                count += 1
        return total, count

    # ------------------------------------------------------------------ archives
    def _extract(self, archive: Path, dest: Path) -> None:
        try:
            if archive.name.lower().endswith(".zip"):
                with zipfile.ZipFile(archive) as zf:
                    infos = zf.infolist()
                    if len(infos) > MAX_FILES or sum(i.file_size for i in infos) > MAX_TOTAL:
                        raise PanelError(413, "Archive trop volumineuse.")
                    for info in infos:
                        name = info.filename.replace("\\", "/")
                        if info.is_dir() or (info.external_attr >> 16) & 0o170000 == 0o120000:   # dossiers, liens
                            continue
                        out = dest / FileManager.clean(name)
                        out.parent.mkdir(parents=True, exist_ok=True)
                        with zf.open(info) as src, open(out, "wb") as dst:
                            shutil.copyfileobj(src, dst)
            else:
                with tarfile.open(archive) as tf:
                    members = tf.getmembers()
                    if len(members) > MAX_FILES or sum(m.size for m in members) > MAX_TOTAL:
                        raise PanelError(413, "Archive trop volumineuse.")
                    tf.extractall(dest, members=[m for m in members if m.isfile() or m.isdir()], filter="data")
        except (zipfile.BadZipFile, tarfile.TarError, RuntimeError, OSError) as exc:
            raise PanelError(400, f"Archive illisible : {exc}") from exc

    @staticmethod
    def find_root(files: Path) -> tuple[Path, str]:
        """Dossier du serveur dans ce qui a été envoyé, et type de contenu (« server » ou « world »)."""
        folders = [files]
        while folders:
            level, folders = folders, []
            for folder in level:                     # le moins profond d'abord
                if (folder / "server.properties").is_file():
                    return folder, "server"
                folders += sorted(p for p in folder.iterdir() if p.is_dir())
        current = files
        while True:                                  # pas de server.properties : monde seul ?
            if (current / "level.dat").is_file():
                return current, "world"
            children = list(current.iterdir())
            if len(children) == 1 and children[0].is_dir():
                current = children[0]
                continue
            raise PanelError(400, "Ni « server.properties » ni « level.dat » trouvés : ce n'est pas un dossier de serveur "
                                  "ou de monde Minecraft.")

    def analyze(self, session: str) -> dict:
        base = self._dir(session)
        files = base / "files"
        content = list(files.iterdir())
        if not content:
            raise PanelError(400, "Aucun fichier reçu.")
        if len(content) == 1 and content[0].is_file() and content[0].name.lower().endswith(ARCHIVE_SUFFIXES):
            archive = base / content[0].name
            content[0].replace(archive)
            self._extract(archive, files)
            archive.unlink()
        root, kind = self.find_root(files)
        version = detect_version(root, kind)
        total, count = self.usage(session)
        return {"kind": kind, "type": guess_type(lambda p: (root / p).exists()), "version": version,
                "size": total, "files": count, "root": str(root.relative_to(files)).replace("\\", "/")}

    # ------------------------------------------------------------------ création du serveur
    def _spec(self, name: str, server_type: str, version: str, memory: str, eula: bool, **data) -> ServerSpec:
        if not eula:
            raise PanelError(400, "Tu dois accepter l'EULA Minecraft.")
        try:
            return ServerSpec(name=name, memory=memory or "2G",
                              env={"EULA": "TRUE", "TYPE": server_type, "VERSION": version.strip() or "LATEST"}, **data)
        except ValidationError as exc:
            first = exc.errors()[0]
            raise PanelError(400, f"{'.'.join(str(p) for p in first['loc'])} : {first['msg']}") from exc

    def _check_new(self, spec: ServerSpec) -> None:
        self.m.check_route_conflicts(spec)
        try:
            self.m.client.containers.get(self.m.cname(spec.name))
            raise PanelError(409, f"Un serveur nommé « {spec.name} » existe déjà.")
        except NotFound:
            pass

    def finish(self, session: str, name: str, server_type: str, version: str, memory: str,
               eula: bool, start: bool = False) -> dict:
        base = self._dir(session)
        root, kind = self.find_root(base / "files")
        spec = self._spec(name, server_type, version, memory, eula)
        self._check_new(spec)
        volume = f"mc-data-{spec.name}"
        try:
            self.m.client.volumes.get(volume)
            raise PanelError(409, f"Le volume « {volume} » contient déjà des données : choisis un autre nom.")
        except NotFound:
            pass
        panel_mount = self.backups._backup_mount()
        self.m.ensure_image(SERVER_IMAGE, spec.image_tag)

        # Un monde seul est placé dans /data/world ; un serveur complet à la racine de /data.
        destination = "/data/world" if kind == "world" else "/data"
        relative = root.relative_to(self.root).as_posix()           # <session>/files/...
        self.m.client.volumes.create(volume)
        try:
            self.m.client.containers.run(
                image=f"{SERVER_IMAGE}:{spec.image_tag}",
                entrypoint=["sh", "-c", 'mkdir -p "$2" && cp -a "$1"/. "$2"/', "sh",
                            f"/backups/uploads/{relative}", destination],
                mounts=[panel_mount, Mount(target="/data", source=volume, type="volume")],
                network_mode="none", user="0", remove=True)
            self.m.create_server(spec, start=start)
        except (ContainerError, APIError, PanelError) as exc:
            try:
                self.m.client.volumes.get(volume).remove()     # volume créé à l'instant : on ne laisse pas de reste
            except (NotFound, APIError):
                pass
            if isinstance(exc, PanelError):
                raise
            raise PanelError(500, f"Import impossible : {getattr(exc, 'explanation', None) or exc}") from exc
        shutil.rmtree(base, ignore_errors=True)
        return {"ok": True, "name": spec.name, "started": start}

    # ------------------------------------------------------------------ dossiers de la machine
    @staticmethod
    def check_host_path(path: str) -> str:
        path = "/" + FileManager.clean(path)
        if not any(path == r or path.startswith(r + "/") for r in BROWSE_ROOTS):
            raise PanelError(400, "Dossier non autorisé. Dossiers possibles : " + ", ".join(BROWSE_ROOTS))
        return path

    def browse(self, path: str) -> dict:
        if not path or path == "/":
            return {"path": "", "dirs": list(BROWSE_ROOTS), "server": None, "jars": []}
        path = self.check_host_path(path)
        me = self.m._self_container()
        if me is None:
            raise PanelError(501, "Parcourir les dossiers nécessite que le panel tourne via docker compose.")
        markers = [m for _, group in TYPE_MARKERS for m in group] + ["server.properties", "level.dat"]
        script = ('for d in /browse/*/ /browse/.[!.]*/; do [ -d "$d" ] && printf "D\\t%s\\n" "$(basename "$d")"; done; '
                  'for f in /browse/*.jar; do [ -f "$f" ] && printf "J\\t%s\\t%s\\n" "$(wc -c < "$f")" "$(basename "$f")"; done; '
                  'for m in "$@"; do [ -e "/browse/$m" ] && printf "M\\t%s\\n" "$m"; done; '
                  '[ -f /browse/logs/latest.log ] && grep -h "Starting minecraft server version" /browse/logs/latest.log | tail -n 1 '
                  '| sed "s/^/V\\t/"; '
                  '[ -f /browse/version_history.json ] && printf "H\\t%s\\n" "$(head -c 4000 /browse/version_history.json | tr -d "\\n")"; '
                  # level.dat du monde (nom lu dans server.properties), en base64 sur une seule ligne
                  'w=$(sed -n "s/^level-name=//p" /browse/server.properties 2>/dev/null | tr -d "\\r" | head -n 1); '
                  'case "$w" in ""|*/*|.|..) w=world;; esac; l="/browse/$w/level.dat"; [ -f /browse/level.dat ] && l=/browse/level.dat; '
                  '[ -f "$l" ] && printf "L\\t%s\\n" "$(head -c 4194304 "$l" | base64 | tr -d "\\n")"; true')
        try:
            out = self.m.client.containers.run(
                image=me.attrs["Image"], entrypoint=["sh", "-c", script, "sh", *markers],
                mounts=[Mount(target="/browse", source=path, type="bind", read_only=True)],
                network_mode="none", user="0", remove=True)
        except (ContainerError, APIError) as exc:
            raise PanelError(404, f"Dossier inaccessible : {path}") from exc
        dirs, found, jars = [], set(), []
        versions: dict[str, str | None] = {}
        for line in out.decode("utf-8", errors="replace").splitlines():
            tag, _, value = line.partition("\t")
            if tag == "D":
                dirs.append(value)
            elif tag == "M":
                found.add(value)
            elif tag == "J":
                size, _, jar = value.partition("\t")
                if jar and size.strip().isdigit():
                    jars.append({"name": jar, "size": int(size)})
            elif tag == "V":
                versions["log"] = mcversion.from_log(value)
            elif tag == "H":
                versions["history"] = mcversion.from_history(value)
            elif tag == "L":
                try:
                    versions["level"] = mcversion.from_level_dat(base64.b64decode(value))
                except ValueError:
                    pass
        version = versions.get("level") or versions.get("history") or versions.get("log")
        server = None
        if "server.properties" in found:
            server = {"type": guess_type(found.__contains__), "version": version}
        return {"path": path, "parent": "" if path in BROWSE_ROOTS else path.rsplit("/", 1)[0],
                "dirs": sorted(dirs, key=str.lower), "server": server,
                "jars": sorted(jars, key=lambda j: j["name"].lower()),
                "world": "level.dat" in found}

    def from_folder(self, path: str, name: str, server_type: str, version: str, memory: str,
                    eula: bool, start: bool = False) -> dict:
        path = self.check_host_path(path)
        if path in BROWSE_ROOTS:
            raise PanelError(400, "Choisis le dossier du serveur lui-même, pas un dossier système.")
        if not self.browse(path)["server"]:
            raise PanelError(400, "Ce dossier ne contient pas de « server.properties » : ce n'est pas un dossier de serveur.")
        spec = self._spec(name, server_type, version, memory, eula, data_path=path)
        self._check_new(spec)
        for other in self.m.list_servers():
            if other["spec"].get("data_path") == path:
                raise PanelError(409, f"Le serveur « {other['name']} » utilise déjà ce dossier.")
        self.m.create_server(spec, start=start)
        return {"ok": True, "name": spec.name, "started": start}
