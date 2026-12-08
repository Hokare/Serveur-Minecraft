"""API FastAPI du panel Minecraft."""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import system
from .auth import AuthStore
from .backups import Backups
from .files import FileManager
from .importer import Importer
from .dockerops import ROUTER_IMAGE, SERVER_IMAGE, Manager, PanelError
from .models import (AccountUpdate, BackupNote, CommandBody, CurseForgeKey, FileCreate, FileRename, FileWrite, FolderImportBody,
                     HostJarsBody, ImportBody, JarUrlBody, NewImportBody, PlayerBody, RouterSpec, ServerSpec)
from .monitor import ROUTER_KEY, Monitor, host_stats
from .settings import PanelSettings
from .specstore import SpecStore
from .sync import ServerSync
from .uploads import MAX_FILES, MAX_TOTAL, Uploads

log = logging.getLogger("mc-panel")

STATIC_DIR = Path(__file__).parent / "static"

auth = AuthStore(
    Path(os.environ.get("PANEL_DATA_DIR", "./data")),
    default_user=os.environ.get("PANEL_USER", "admin"),
    initial_password=os.environ.get("PANEL_PASSWORD", ""),
)
manager = Manager()
settings = PanelSettings(Path(os.environ.get("PANEL_DATA_DIR", "./data")))


def _secret_env(spec: ServerSpec) -> dict[str, str]:
    key = settings.get("cf_api_key")
    if spec.env.get("TYPE", "").upper() == "AUTO_CURSEFORGE" and key and "CF_API_KEY" not in spec.env:
        return {"CF_API_KEY": key}
    return {}


manager.secret_env = _secret_env
spec_store = SpecStore(Path(os.environ.get("PANEL_DATA_DIR", "./data")))
manager.spec_store = spec_store
server_sync = ServerSync(manager, spec_store)
monitor = Monitor(manager)
backups = Backups(manager)
fsm = FileManager(manager)
importer = Importer(manager)
uploads = Uploads(manager, backups)


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        manager.cleanup_updater()      # supprime l'updater terminé d'une mise à jour précédente
    except Exception:  # noqa: BLE001 - Docker peut être indisponible au démarrage
        pass
    monitor.start()
    server_sync.start()
    yield
    server_sync.stop()
    monitor.stop()


app = FastAPI(title="MC Panel", lifespan=lifespan)


# --------------------------------------------------------------------------- sécurité
@app.middleware("http")
async def security(request: Request, call_next):
    if not auth.check(request.headers.get("authorization", "")):
        return JSONResponse({"detail": "Authentification requise"}, status_code=401,
                            headers={"WWW-Authenticate": 'Basic realm="MC Panel"'})
    # Anti-CSRF : un en-tête personnalisé force une requête « preflight » cross-origin.
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("x-requested-with") != "mc-panel":
        return JSONResponse({"detail": "En-tête X-Requested-With manquant"}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-cache"      # l'interface se met à jour sans vider le cache
    return response


@app.exception_handler(PanelError)
async def panel_error(_: Request, exc: PanelError):
    return JSONResponse({"detail": exc.message}, status_code=exc.status)


# --------------------------------------------------------------------------- vue d'ensemble
def _with_stats(server: dict) -> dict:
    server["stats"] = monitor.latest(server["name"])
    return server


@app.get("/api/overview")
def overview():
    if not manager.available():
        return {"docker": {"ok": False, "error": "Docker injoignable (socket /var/run/docker.sock ?)"},
                "host": host_stats(), "servers": [], "router": None, "default_password": auth.default_password}
    router = manager.get_router()
    router["stats"] = monitor.latest(ROUTER_KEY)
    return {
        "docker": manager.info(),
        "host": host_stats(),
        "servers": [_with_stats(s) for s in manager.list_servers()],
        "router": router,
        "default_password": auth.default_password,
    }


# --------------------------------------------------------------------------- serveurs
@app.post("/api/servers", status_code=201)
def create_server(spec: ServerSpec):
    return manager.create_server(spec)


@app.get("/api/servers/{name}")
def get_server(name: str):
    return _with_stats(manager.get_server(name))


@app.put("/api/servers/{name}")
def update_server(name: str, spec: ServerSpec):
    return manager.update_server(name, spec)


@app.delete("/api/servers/{name}")
def delete_server(name: str, remove_data: bool = False):
    manager.delete_server(name, remove_data)
    return {"ok": True}


@app.get("/api/servers/{name}/logs")
def server_logs(name: str, tail: int = 300):
    return {"logs": manager.logs(name, tail)}


@app.post("/api/servers/{name}/command")
def server_command(name: str, body: CommandBody):
    return {"output": manager.command(name, body.command)}


@app.get("/api/servers/{name}/fs/list")
def fs_list(name: str, path: str = ""):
    return {"path": fsm.clean(path), "entries": fsm.list(name, path)}


@app.get("/api/servers/{name}/fs/read")
def fs_read(name: str, path: str):
    return fsm.read(name, path)


@app.put("/api/servers/{name}/fs/write")
def fs_write(name: str, body: FileWrite):
    fsm.write(name, body.path, body.content)
    return {"ok": True}


@app.post("/api/servers/{name}/fs/create")
def fs_create(name: str, body: FileCreate):
    fsm.create(name, body.path, body.kind)
    return {"ok": True}


@app.post("/api/servers/{name}/fs/rename")
def fs_rename(name: str, body: FileRename):
    fsm.rename(name, body.path, body.new_name)
    return {"ok": True}


@app.delete("/api/servers/{name}/fs")
def fs_delete(name: str, path: str):
    fsm.delete(name, path)
    return {"ok": True}


@app.put("/api/servers/{name}/fs/upload")
async def fs_upload(name: str, filename: str, request: Request, path: str = ""):
    if int(request.headers.get("content-length") or 0) > MAX_UPLOAD:
        raise PanelError(413, f"Fichier trop gros (limite {MAX_UPLOAD // 1024 // 1024} Mo).")
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > MAX_UPLOAD:
            raise PanelError(413, f"Fichier trop gros (limite {MAX_UPLOAD // 1024 // 1024} Mo).")
    await run_in_threadpool(fsm.upload, name, path, filename, bytes(data))
    return {"ok": True}


@app.get("/api/servers/{name}/fs/download")
def fs_download(name: str, path: str):
    data, filename = fsm.download(name, path)
    return Response(data, media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{filename.replace(chr(34), "")}"'})


@app.get("/api/servers/{name}/backups")
def backups_status(name: str):
    return backups.status(name)


@app.post("/api/servers/{name}/backups")
def backups_create(name: str, reason: str = "manuelle", note: str = Query(default="", max_length=500)):
    return backups.start_create(name, reason, note)


@app.put("/api/servers/{name}/backups/{filename}/note")
def backups_note(name: str, filename: str, body: BackupNote):
    return {"note": backups.set_note(name, filename, body.note)}


@app.get("/api/servers/{name}/backups/{filename}")
def backups_download(name: str, filename: str):
    path = backups.path(name, filename)
    return FileResponse(path, filename=filename, media_type="application/gzip")


@app.delete("/api/servers/{name}/backups/{filename}")
def backups_delete(name: str, filename: str):
    backups.delete(name, filename)
    return {"ok": True}


@app.post("/api/servers/{name}/backups/{filename}/restore")
def backups_restore(name: str, filename: str):
    return backups.start_restore(name, filename)


MAX_UPLOAD = int(os.environ.get("PANEL_MAX_UPLOAD_MB", "128")) * 1024 * 1024


@app.get("/api/servers/{name}/files/{kind}")
def list_files(name: str, kind: str):
    return {"files": manager.list_files(name, kind)}


@app.put("/api/servers/{name}/files/{kind}")
async def upload_file(name: str, kind: str, filename: str, request: Request):
    """Envoi d'un .jar : le fichier est le corps brut de la requête (pas de multipart)."""
    if int(request.headers.get("content-length") or 0) > MAX_UPLOAD:
        raise PanelError(413, f"Fichier trop gros (limite {MAX_UPLOAD // 1024 // 1024} Mo).")
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > MAX_UPLOAD:
            raise PanelError(413, f"Fichier trop gros (limite {MAX_UPLOAD // 1024 // 1024} Mo).")
    await run_in_threadpool(manager.upload_file, name, kind, filename, bytes(data))
    return {"ok": True}


@app.post("/api/servers/{name}/files/{kind}/url")
def download_jar(name: str, kind: str, body: JarUrlBody):
    return {"name": manager.download_file(name, kind, body.url, body.filename, MAX_UPLOAD)}


@app.post("/api/servers/{name}/files/{kind}/host")
def import_host_jars(name: str, kind: str, body: HostJarsBody):
    paths = [uploads.check_host_path(p) for p in body.paths]   # tout est validé avant la moindre copie
    return {"imported": [manager.import_host_jar(name, kind, p) for p in paths]}


@app.delete("/api/servers/{name}/files/{kind}")
def delete_file(name: str, kind: str, filename: str):
    manager.delete_file(name, kind, filename)
    return {"ok": True}


@app.post("/api/servers/{name}/sync")
def sync_server(name: str):
    """Reprend tout de suite dans les paramètres ce qui a changé sur le serveur (après /op, /whitelist…)."""
    return {"changed": server_sync.sync(name)}


@app.get("/api/servers/{name}/banned")
def banned(name: str):
    return {"players": manager.banned_players(name)}


@app.post("/api/servers/{name}/ban")
def ban_player(name: str, body: PlayerBody):
    manager.ban(name, body.player)
    return {"players": manager.banned_players(name)}


@app.post("/api/servers/{name}/pardon")
def pardon_player(name: str, body: PlayerBody):
    manager.ban(name, body.player, pardon=True)
    return {"players": manager.banned_players(name)}


@app.get("/api/servers/{name}/stats")
def server_stats(name: str):
    return {"points": monitor.history(name)}


# À déclarer en dernier : cette route générique capturerait sinon /command, /ban, /pardon.
@app.post("/api/servers/{name}/{action}")
def server_action(name: str, action: str):
    return manager.action(name, action)


# --------------------------------------------------------------------------- import de serveurs existants
@app.get("/api/import/candidates")
def import_candidates():
    return {"candidates": importer.candidates()}


@app.post("/api/import")
def import_server(body: ImportBody):
    return importer.run(body.id, body.name, body.version, body.eula, body.start)


@app.post("/api/import/upload")
def upload_start():
    return {"id": uploads.start()}


@app.put("/api/import/upload/{session}/file")
async def upload_file_part(session: str, path: str, request: Request):
    """Un fichier envoyé depuis le PC (corps brut), écrit au fil de l'eau sur le disque."""
    target = await run_in_threadpool(uploads.target, session, path)
    used, count = uploads.totals(session)
    limit = MAX_TOTAL - used
    if count >= MAX_FILES:
        raise PanelError(413, "Trop de fichiers.")
    written = 0
    try:
        with open(target, "wb") as handle:
            async for chunk in request.stream():
                written += len(chunk)
                if written > limit:
                    raise PanelError(413, f"Import trop gros (limite {MAX_TOTAL // 1024 // 1024} Mo).")
                handle.write(chunk)
    except OSError as exc:
        raise PanelError(500, f"Écriture impossible (disque plein ?) : {exc}") from exc
    uploads.account(session, written)
    return {"ok": True}


@app.post("/api/import/upload/{session}/analyze")
def upload_analyze(session: str):
    return uploads.analyze(session)


@app.post("/api/import/upload/{session}/finish")
def upload_finish(session: str, body: NewImportBody):
    return uploads.finish(session, body.name, body.type, body.version, body.memory, body.eula, body.start)


@app.delete("/api/import/upload/{session}")
def upload_cancel(session: str):
    uploads.cancel(session)
    return {"ok": True}


@app.get("/api/import/browse")
def import_browse(path: str = ""):
    return uploads.browse(path)


@app.post("/api/import/folder")
def import_folder(body: FolderImportBody):
    return uploads.from_folder(body.path, body.name, body.type, body.version, body.memory, body.eula, body.start)


# --------------------------------------------------------------------------- routeur
@app.get("/api/router")
def get_router():
    router = manager.get_router()
    router["stats"] = monitor.latest(ROUTER_KEY)
    router["live_routes"] = manager.router_routes()
    return router


@app.put("/api/router")
def put_router(spec: RouterSpec):
    return manager.apply_router(spec)


@app.post("/api/router/{action}")
def router_action(action: str):
    return manager.router_action(action)


@app.delete("/api/router")
def delete_router():
    manager.delete_router()
    return {"ok": True}


@app.get("/api/router/logs")
def router_logs(tail: int = 200):
    return {"logs": manager.router_logs(tail)}


@app.get("/api/router/stats")
def router_stats():
    return {"points": monitor.history(ROUTER_KEY)}


# --------------------------------------------------------------------------- images
@app.get("/api/images")
def images():
    return {"images": manager.list_images()}


@app.post("/api/images/pull")
def pull_image(kind: str, tag: str = "latest"):
    repo = {"server": SERVER_IMAGE, "router": ROUTER_IMAGE}.get(kind)
    if repo is None:
        raise PanelError(400, "kind doit valoir server ou router")
    ServerSpec.model_validate({"name": "x", "image_tag": tag})   # réutilise la validation du tag
    manager.pull(repo, tag)
    return {"ok": True}


# --------------------------------------------------------------------------- clé API CurseForge
@app.get("/api/settings/curseforge")
def curseforge_status():
    return {"configured": settings.get("cf_api_key") is not None}


@app.put("/api/settings/curseforge")
def curseforge_set(body: CurseForgeKey):
    settings.set("cf_api_key", body.api_key.strip() or None)
    return {"configured": settings.get("cf_api_key") is not None}


# --------------------------------------------------------------------------- compte et mise à jour
@app.get("/api/account")
def account():
    return {"username": auth.user}


@app.post("/api/account")
def update_account(body: AccountUpdate):
    try:
        auth.update_credentials(body.current_password, body.new_username, body.new_password)
    except ValueError as exc:
        raise PanelError(400, str(exc)) from exc
    return {"ok": True, "username": auth.user}


@app.get("/api/system")
def system_info():
    return system.info(manager)


@app.post("/api/system/update")
def system_update():
    return system.start_update(manager)


@app.get("/api/system/update")
def system_update_status():
    return manager.updater_status()


app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
