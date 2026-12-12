"""Game icons (VivloToolkit's icon cache, same sources and layout).

    item/<item_id>        item_icon_00032.png
    chara/<chara_id>      chr_icon_1001.png
    card/<card_id>        the trained (outfit) icon of an uma card
    support/<card_id>     support_card_s_30028.png
    supportart/<card_id>  tex_support_card_30028.png (full 3:4 card art)
    skill/<icon_id>       utx_ico_skill_10011.png (local only)

Local first: uma-tools' extracted icon set (UMA_TOOLS_ICONS, default
~/Documents/Projects/uma-tools-master/icons), then VivloToolkit's own cache if
it is installed next door, then GameTora's image mirror -- fetched once and
cached under server/admin_ui/cache/icons/. A miss is remembered too.
"""

from __future__ import annotations

import functools
import io
import json
import os
import struct
import threading
import urllib.error
import urllib.request
from pathlib import Path

CACHE = Path(__file__).resolve().parent / "cache" / "icons"
VIVLO_CACHE = Path.home() / "Documents/VivloBot/cache/icons"
LOCAL = Path(os.environ.get("UMA_TOOLS_ICONS", Path.home() / "Documents/Projects/uma-tools-master/icons"))
REMOTE = "https://gametora.com/images/umamusume/"
KINDS = ("item", "chara", "card", "support", "supportart", "skill")
_locks: dict[str, threading.Lock] = {}
_guard = threading.Lock()

# Same SQLite3MC / XOR keys as tools/extract_race_assets.py for reading the
# user's own Persistent/meta + dat/ textures directly.
_JP_META_KEY = "9c2bab97bcf8c0c4f1a9ea7881a213f6c9ebf9d8d4c6a8e43ce5a259bde7e9fd"
_DB_BASE = bytes([0xF1, 0x70, 0xCE, 0xA4, 0xDF, 0xCE, 0xA3, 0xE1, 0xA5, 0xD8, 0xC7, 0x0B, 0xD1])
_GLOBAL_DB = bytes([0x36, 0x23, 0x6B, 0x4C, 0x2A, 0x39, 0x21, 0x75, 0x52, 0x26, 0x32, 0x76, 0x25, 0x50, 0x3F, 0x35,
                    0x5D, 0x77, 0x58, 0x6D, 0x40, 0x71, 0x38, 0x5E, 0x4C, 0x31, 0x28, 0x74, 0x29, 0x59, 0x37, 0x24, 0x53])
_GLOBAL_META_KEY = bytes(b ^ _DB_BASE[i % 13] for i, b in enumerate(_GLOBAL_DB)).hex()
_BUNDLE_BASE_KEYS = bytes([0x53, 0x2B, 0x46, 0x31, 0xE4, 0xA7, 0xB9, 0x47, 0x3E, 0x7C, 0xFB])


def _persistent_dir() -> Path | None:
    meta_env = os.environ.get("UMA_ASSET_META_PATH")
    if meta_env:
        p = Path(meta_env).expanduser().parent
        if (p / "meta").is_file():
            return p
    mdb_env = os.environ.get("MASTER_MDB_PATH")
    if mdb_env:
        p = Path(mdb_env).expanduser().parent.parent
        if (p / "meta").is_file():
            return p
    for cand in (
        Path(r"C:\Umamusume\umamusume_Data\Persistent"),
        Path.home() / "AppData/LocalLow/Cygames/umamusume",
    ):
        if (cand / "meta").is_file():
            return cand
    return None


@functools.lru_cache(maxsize=1)
def _meta_icon_index() -> tuple[Path | None, dict[str, tuple[str, int]]]:
    """Index icon bundle paths from Persistent/meta once (basename -> (hash, key))."""
    persistent = _persistent_dir()
    if persistent is None:
        return None, {}
    meta = persistent / "meta"
    try:
        import apsw
    except Exception:
        return None, {}
    region = os.environ.get("UMA_REGION", "jp").strip().lower()
    keys = (_GLOBAL_META_KEY, _JP_META_KEY) if region == "global" else (_JP_META_KEY, _GLOBAL_META_KEY)
    conn = None
    try:
        for hexkey in keys:
            try:
                conn = apsw.Connection(str(meta), flags=apsw.SQLITE_OPEN_READONLY)
                conn.execute(f"PRAGMA hexkey='{hexkey}'")
                conn.execute("SELECT 1 FROM a LIMIT 1").fetchone()
                break
            except Exception:
                if conn is not None:
                    conn.close()
                    conn = None
        if conn is None:
            return None, {}
        index: dict[str, tuple[str, int]] = {}
        rows = conn.execute(
            "SELECT n, h, e FROM a WHERE l > 0 AND ("
            "n LIKE '%item_icon_%' OR n LIKE '%chr_icon_%' OR "
            "n LIKE '%support_card_s_%' OR n LIKE '%tex_support_card_%' OR "
            "n LIKE '%utx_ico_skill_%')"
        )
        for name, digest, key in rows:
            base = name.rsplit("/", 1)[-1].lower()
            index.setdefault(base, (digest, int(key or 0)))
        return persistent, index
    except Exception:
        return None, {}
    finally:
        if conn is not None:
            conn.close()


def _asset_names(kind: str, ident: int) -> list[str]:
    if kind == "item":
        return [f"item_icon_{ident:05d}", f"item_icon_{ident}"]
    if kind == "chara":
        return [f"chr_icon_{ident}"]
    if kind == "card":
        cid = ident // 100
        return [f"chr_icon_{cid}_{ident}_01", f"chr_icon_{cid}_{ident}_02", f"chr_icon_{cid}"]
    if kind == "support":
        return [f"support_card_s_{ident}"]
    if kind == "supportart":
        return [f"tex_support_card_{ident}", f"support_card_s_{ident}"]
    if kind == "skill":
        return [f"utx_ico_skill_{ident}"]
    return []


def _extract_local_icon(kind: str, ident: int) -> bytes | None:
    """Decrypt and decode the icon PNG directly from the game's Persistent/dat."""
    persistent, index = _meta_icon_index()
    if persistent is None or not index:
        return None
    hit = next((index[n] for n in _asset_names(kind, ident) if n in index), None)
    if hit is None:
        return None
    digest, key = hit
    dat = persistent / "dat" / digest[:2] / digest
    if not dat.is_file():
        return None
    try:
        import UnityPy
        raw = dat.read_bytes()
        if key:
            key_bytes = struct.pack("<q", key)
            xor = bytes(b ^ k for b in _BUNDLE_BASE_KEYS for k in key_bytes)
            raw = raw[:256] + bytes(b ^ xor[i % 88] for i, b in enumerate(raw[256:], 256))
        env = UnityPy.load(raw)
        objs = list(env.objects)
        for want in ("Texture2D", "Sprite"):
            for obj in objs:
                if obj.type.name != want:
                    continue
                img = obj.read().image
                if img is None:
                    continue
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                return buf.getvalue()
    except Exception:
        return None
    return None


@functools.lru_cache(maxsize=1)
def _card_icons() -> dict:
    try:
        return json.loads((LOCAL.parent / "icons.json").read_text())
    except (OSError, ValueError):
        return {}


def _sources(kind: str, ident: int) -> list:
    if kind == "item":
        return [f"{REMOTE}items/item_icon_{ident:05d}.png"]
    if kind == "chara":
        return [LOCAL / "chara" / f"chr_icon_{ident}.png", f"{REMOTE}characters/icons/chr_icon_{ident}.png"]
    if kind == "card":
        names = _card_icons().get(str(ident))
        local = [LOCAL / "chara" / f"{names[0]}.png"] if isinstance(names, list) and names else []
        return local + [f"{REMOTE}characters/icons/chr_icon_{ident // 100}_{ident}_01.png"] + _sources("chara", ident // 100)
    if kind == "skill":
        return [LOCAL / "skill" / f"utx_ico_skill_{ident}.png", f"{REMOTE}skill_icons/utx_ico_skill_{ident}.png"]
    if kind == "support":
        return [LOCAL / "support" / f"support_card_s_{ident}.png", f"{REMOTE}supports/support_card_s_{ident}.png"]
    if kind == "supportart":
        return [f"{REMOTE}supports/tex_support_card_{ident}.png"] + _sources("support", ident)
    return []


def _fetch(url: str) -> bytes | None | bool:
    """The PNG, None when the source definitely has no icon, or False when the
    fetch failed for a reason worth retrying later (offline, timeout, 5xx)."""
    req = urllib.request.Request(url, headers={"User-Agent": "UmaPS Admin Panel (personal icon cache)"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            body = r.read()
            return body if body[:4] == b"\x89PNG" else None
    except urllib.error.HTTPError as e:
        return None if e.code in (403, 404, 410) else False
    except Exception:  # noqa: BLE001 - offline / timeout: try again next time
        return False


def get(kind: str, ident: int) -> bytes | None:
    if kind not in KINDS:
        return None
    cached = CACHE / kind / f"{ident}.png"
    if cached.is_file():
        return cached.read_bytes()
    theirs = VIVLO_CACHE / kind / f"{ident}.png"
    if theirs.is_file():
        return theirs.read_bytes()
    miss = cached.with_suffix(".miss2")
    if miss.exists():
        return None
    with _guard:
        lock = _locks.setdefault(f"{kind}/{ident}", threading.Lock())
    with lock:
        if cached.is_file():
            return cached.read_bytes()
        # 1. Try extracting the real texture directly from the local game files.
        body = _extract_local_icon(kind, ident)
        if body:
            cached.parent.mkdir(parents=True, exist_ok=True)
            cached.write_bytes(body)
            return body
        # 2. Fall back to local icon packs and GameTora mirror.
        transient = False
        for src in _sources(kind, ident):
            if isinstance(src, Path):
                if src.is_file():
                    return src.read_bytes()
                continue
            body = _fetch(src)
            if body:
                cached.parent.mkdir(parents=True, exist_ok=True)
                cached.write_bytes(body)
                return body
            transient |= body is False
        if not transient:      # remember only a definite miss
            miss.parent.mkdir(parents=True, exist_ok=True)
            miss.touch()
        return None
