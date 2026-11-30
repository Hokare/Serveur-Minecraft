"""Import de serveurs itzg/minecraft-server créés en dehors du panel.

Le panel recrée un conteneur `mc-<nom>` qui réutilise les mêmes données et les mêmes réglages.
L'ancien conteneur n'est PAS supprimé : il est arrêté, son redémarrage automatique désactivé et renommé,
pour pouvoir revenir en arrière.
"""
from __future__ import annotations

import io
import re
import tarfile

from docker.errors import APIError, ImageNotFound, NotFound
from pydantic import ValidationError

from . import mcversion
from .dockerops import LABEL_MANAGED, SERVER_IMAGE, STOP_TIMEOUT, Manager, PanelError
from .models import SIZE_RE, ServerSpec

IMAGE_NAMES = ("itzg/minecraft-server", "docker.io/itzg/minecraft-server", "ghcr.io/itzg/minecraft-server")
OLD_SUFFIX = "-avant-import"


def _split_image(image: str) -> tuple[str, str]:
    """« itzg/minecraft-server:java21@sha256:… » -> (dépôt, tag)."""
    image = image.split("@", 1)[0]
    last = image.rsplit("/", 1)[-1]
    if ":" in last:
        repo, tag = image.rsplit(":", 1)
        return repo, tag
    return image, "latest"


def _env_dict(entries: list[str] | None) -> dict[str, str]:
    return dict(e.split("=", 1) for e in (entries or []) if "=" in e)


def _suggest_name(container_name: str) -> str:
    name = re.sub(r"[^a-z0-9_-]+", "-", container_name.lower()).strip("-_")
    if name.startswith("mc-"):
        name = name[3:]
    return name[:31] or "serveur"


class Importer:
    def __init__(self, manager: Manager):
        self.m = manager

    # ------------------------------------------------------------------ détection
    def _is_candidate(self, c) -> bool:
        if c.labels.get(LABEL_MANAGED) == "true" or c.name.endswith(OLD_SUFFIX):
            return False
        return _split_image(c.attrs.get("Config", {}).get("Image", ""))[0] in IMAGE_NAMES

    def _get_candidate(self, container_id: str):
        try:
            c = self.m.client.containers.get(container_id)
        except NotFound as exc:
            raise PanelError(404, "Conteneur introuvable.") from exc
        if not self._is_candidate(c):
            raise PanelError(400, "Ce conteneur ne peut pas être importé.")
        return c

    def candidates(self) -> list[dict]:
        out = [self.describe(c) for c in self.m.client.containers.list(all=True) if self._is_candidate(c)]
        return sorted(out, key=lambda d: d["container"].lower())

    def _custom_env(self, c) -> dict[str, str]:
        """Variables définies par l'utilisateur : on retire celles héritées telles quelles de l'image."""
        env = _env_dict(c.attrs.get("Config", {}).get("Env"))
        try:
            image = self.m.client.images.get(c.attrs.get("Image", ""))
            defaults = _env_dict(image.attrs.get("Config", {}).get("Env"))
        except (ImageNotFound, NotFound, APIError):
            defaults = {k: env[k] for k in ("PATH", "JAVA_HOME", "LANG", "LANGUAGE", "LC_ALL", "JAVA_VERSION") if k in env}
        return {k: v for k, v in env.items() if defaults.get(k) != v}

    @staticmethod
    def _read_file(c, path: str) -> bytes:
        """Petit fichier lu dans le conteneur (b'' si absent ou illisible)."""
        try:
            stream, stat = c.get_archive(path)
            if stat.get("mode", 0) & (1 << 31) or stat.get("size", 0) > mcversion.MAX_LEVEL_DAT:
                return b""
            with tarfile.open(fileobj=io.BytesIO(b"".join(stream))) as tar:
                member = tar.next()
                return tar.extractfile(member).read() if member is not None and member.isfile() else b""
        except (APIError, NotFound, AttributeError, tarfile.TarError):
            return b""

    def _detect_version(self, c) -> str | None:
        env = _env_dict(c.attrs.get("Config", {}).get("Env"))
        properties = self._read_file(c, "/data/server.properties").decode("utf-8", errors="replace")
        world = env.get("LEVEL", "").strip() or mcversion.level_name(properties)
        version = (mcversion.from_level_dat(self._read_file(c, f"/data/{world}/level.dat"))
                   or mcversion.from_history(self._read_file(c, "/data/version_history.json").decode("utf-8", errors="replace")))
        if version:
            return version
        try:
            return mcversion.from_log(c.logs().decode("utf-8", errors="replace"))
        except APIError:
            return None

    @staticmethod
    def _data_mount(c) -> dict | None:
        return next((mt for mt in c.attrs.get("Mounts", []) if mt.get("Destination") == "/data"), None)

    def describe(self, c) -> dict:
        env = self._custom_env(c)
        mount = self._data_mount(c)
        host = c.attrs.get("HostConfig", {})
        warnings: list[str] = []
        if mount is None:
            warnings.append("Aucun dossier /data monté : import impossible.")
        extra_mounts = [mt.get("Destination") for mt in c.attrs.get("Mounts", []) if mt.get("Destination") != "/data"]
        if extra_mounts:
            warnings.append("Autres montages non repris : " + ", ".join(extra_mounts))
        extra_ports = [p for p in (host.get("PortBindings") or {}) if p != "25565/tcp"]
        if extra_ports:
            warnings.append("Autres ports publiés non repris : " + ", ".join(extra_ports))
        if c.labels.get("com.docker.compose.project"):
            warnings.append("Géré par docker compose : retire ce service de son docker-compose.yml, sinon il pourrait "
                            "être recréé et utiliser le même monde en même temps.")
        version = env.get("VERSION", "").strip()
        detected = self._detect_version(c)
        if not version or version.upper() == "LATEST":
            if detected:
                version = detected
            else:
                version = "LATEST"
                warnings.append("Version du monde non détectée : indique-la, « LATEST » pourrait convertir le monde.")
        return {
            "id": c.id,
            "container": c.name,
            "name": _suggest_name(c.name),
            "status": c.status,
            "image": c.attrs.get("Config", {}).get("Image", ""),
            "data": (mount or {}).get("Source"),
            "type": env.get("TYPE", "VANILLA"),
            "version": version,
            "memory": env.get("MEMORY", "1G"),
            "eula": env.get("EULA", "").upper() == "TRUE",
            "importable": mount is not None,
            "warnings": warnings,
        }

    # ------------------------------------------------------------------ construction de la configuration
    def build_spec(self, c, name: str, version: str, eula: bool) -> ServerSpec:
        env = self._custom_env(c)
        mount = self._data_mount(c)
        if mount is None:
            raise PanelError(400, "Ce conteneur n'a pas de dossier /data monté.")
        host = c.attrs.get("HostConfig", {})
        memory = env.pop("MEMORY", "1G")
        if not SIZE_RE.match(memory):
            env["MEMORY_ORIGINALE"] = memory
            memory = "2G"
        env["VERSION"] = version.strip() or "LATEST"
        if env.get("EULA", "").upper() != "TRUE":
            if not eula:
                raise PanelError(400, "Tu dois accepter l'EULA Minecraft.")
            env["EULA"] = "TRUE"

        bindings = (host.get("PortBindings") or {}).get("25565/tcp") or []
        port = bindings[0].get("HostPort") if bindings else None
        limit = host.get("Memory") or 0
        cpus = (host.get("NanoCpus") or 0) / 1e9
        restart = (host.get("RestartPolicy") or {}).get("Name") or "no"
        is_volume = mount.get("Type") == "volume"
        try:
            return ServerSpec(
                name=name,
                image_tag=_split_image(c.attrs["Config"]["Image"])[1],
                memory=memory,
                mem_limit=f"{limit // (1024 * 1024)}M" if limit else None,
                cpu_limit=cpus or None,
                hosts=c.labels.get("mc-router.host", "").replace("\n", ","),
                router_default=c.labels.get("mc-router.default", "").lower() in ("true", "1", "yes"),
                host_port=int(port) if port else None,
                # Un volume est repris par son NOM (il reste ainsi « utilisé » et protégé d'un `docker volume prune`).
                data_volume=mount["Name"] if is_volume else None,
                data_path=None if is_volume else mount["Source"],
                restart=restart if restart in ("no", "unless-stopped", "always", "on-failure") else "unless-stopped",
                env=env,
            )
        except ValidationError as exc:
            first = exc.errors()[0]
            raise PanelError(400, f"{'.'.join(str(p) for p in first['loc'])} : {first['msg']}") from exc

    # ------------------------------------------------------------------ import
    def run(self, container_id: str, name: str, version: str, eula: bool = False, start: bool = False) -> dict:
        old = self._get_candidate(container_id)
        spec = self.build_spec(old, name, version, eula)
        self.m.check_route_conflicts(spec)

        original, parked = old.name, f"{old.name}{OLD_SUFFIX}"
        for wanted in {self.m.cname(name), parked} - {original}:
            try:
                self.m.client.containers.get(wanted)
                raise PanelError(409, f"Un conteneur nommé « {wanted} » existe déjà : choisis un autre nom.")
            except NotFound:
                pass

        self.m.ensure_network()
        self.m.ensure_image(SERVER_IMAGE, spec.image_tag)
        was_running = old.status in ("running", "restarting")
        policy = old.attrs.get("HostConfig", {}).get("RestartPolicy") or {"Name": "no"}
        try:
            # Désactiver le redémarrage AVANT d'arrêter : deux serveurs ne doivent jamais écrire le même monde.
            old.update(restart_policy={"Name": "no"})
            if was_running:
                old.stop(timeout=STOP_TIMEOUT)
            old.rename(parked)
            try:
                new = self.m.client.containers.create(**self.m._server_kwargs(spec))
            except APIError:
                old.rename(original)
                old.update(restart_policy=policy)
                if was_running:
                    old.start()
                raise
            if start:
                new.start()
        except APIError as exc:
            raise PanelError(500, exc.explanation or str(exc)) from exc
        return {"ok": True, "name": spec.name, "old_container": parked, "started": start}
