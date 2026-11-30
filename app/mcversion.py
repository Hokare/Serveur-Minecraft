"""Détection de la version de Minecraft d'un serveur ou d'un monde existant.

Sources, de la plus fiable à la moins fiable :
1. `level.dat` du monde (version qui l'a enregistré en dernier, Minecraft 1.9 et plus) ;
2. `version_history.json` (Paper et dérivés) ;
3. le journal du serveur (« Starting minecraft server version … »).
"""
from __future__ import annotations

import gzip
import io
import re
import struct
import zlib

MAX_LEVEL_DAT = 4 * 1024 * 1024
MAX_NBT = 32 * 1024 * 1024
_LOG_RE = re.compile(r"Starting minecraft server version (\S+)")
_HISTORY_RE = re.compile(r"\(MC: ([0-9][0-9A-Za-z.\-]*)\)")
_NAME_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z .\-]{0,39}$")

_FIXED = {1: 1, 2: 2, 3: 4, 4: 8, 5: 4, 6: 8}          # byte, short, int, long, float, double
_ARRAYS = {7: 1, 11: 4, 12: 8}                          # byte[], int[], long[]


def _read(stream: io.BytesIO, size: int) -> bytes:
    data = stream.read(size)
    if len(data) != size:
        raise ValueError("NBT tronqué")
    return data


def _length(stream: io.BytesIO) -> int:
    size = struct.unpack(">i", _read(stream, 4))[0]
    if size < 0 or size > MAX_NBT:
        raise ValueError("longueur NBT invalide")
    return size


def _string(stream: io.BytesIO) -> str:
    return _read(stream, struct.unpack(">H", _read(stream, 2))[0]).decode("utf-8", errors="replace")


def _payload(stream: io.BytesIO, tag: int, depth: int = 0):
    """Lit une valeur NBT ; seuls les composés et les chaînes sont conservés."""
    if depth > 64:
        raise ValueError("NBT trop profond")
    if tag in _FIXED:
        _read(stream, _FIXED[tag])
    elif tag in _ARRAYS:
        _read(stream, _length(stream) * _ARRAYS[tag])
    elif tag == 8:
        return _string(stream)
    elif tag == 9:
        inner = _read(stream, 1)[0]
        for _ in range(_length(stream)):
            _payload(stream, inner, depth + 1)
    elif tag == 10:
        compound = {}
        while True:
            child = _read(stream, 1)[0]
            if child == 0:
                return compound
            name = _string(stream)
            compound[name] = _payload(stream, child, depth + 1)
    else:
        raise ValueError(f"type NBT inconnu : {tag}")
    return None


def from_level_dat(raw: bytes) -> str | None:
    """Data.Version.Name d'un level.dat compressé, ou None."""
    if not raw or len(raw) > MAX_LEVEL_DAT:
        return None
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as handle:
            data = handle.read(MAX_NBT)
        stream = io.BytesIO(data)
        if _read(stream, 1)[0] != 10:
            return None
        _string(stream)
        name = _payload(stream, 10)["Data"]["Version"]["Name"]
    except (OSError, EOFError, zlib.error, ValueError, KeyError, TypeError, struct.error):
        return None
    return name if isinstance(name, str) and _NAME_RE.match(name) else None


def from_history(text: str) -> str | None:
    found = _HISTORY_RE.findall(text or "")
    return found[-1] if found else None


def from_log(text: str) -> str | None:
    found = _LOG_RE.findall(text or "")
    return found[-1] if found else None


def level_name(server_properties: str) -> str:
    """Nom du dossier du monde d'après server.properties (« world » par défaut)."""
    for line in (server_properties or "").splitlines():
        if line.startswith("level-name="):
            name = line.split("=", 1)[1].strip()
            if name and "/" not in name and "\\" not in name and name not in (".", ".."):
                return name
    return "world"
