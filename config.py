"""Carga y guardado de ajustes en config.json (v5): perfiles, objetivo y Modo Compromiso."""
import json
import os
import shutil
import sys
from pathlib import Path

# Carpeta donde está la app (o el .exe). Solo se usa para leer recursos y migrar datos viejos.
if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).resolve().parent
else:
    APP_DIR = Path(__file__).resolve().parent


# Los datos de uso (config, stats, caché, sonidos, iconos) viven en la carpeta del usuario.
def _data_dir():
    base = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base) / "Focus"
    return Path.home() / ".focus"


DATA_DIR = _data_dir()
CONFIG_PATH = DATA_DIR / "config.json"


def migrate_legacy(relpath):
    """Mueve un archivo o carpeta antiguo que estaba junto a la app a la carpeta de datos."""
    src = APP_DIR / relpath
    dst = DATA_DIR / relpath
    if dst.exists() or not src.exists() or src == dst:
        return
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
    except OSError:
        pass

FOCUS_OPTIONS = (25, 50)
BREAK_OPTIONS = (5, 10)
PILL_OPACITY_MIN = 0.35

# Límites de los selectores numéricos de la pestaña Tiempos.
LIMITS = {
    "focus_minutes": (1, 240),
    "break_minutes": (1, 120),
    "long_break_minutes": (1, 240),
    "long_break_every": (1, 12),
    "prebreak_seconds": (0, 120),
    "grace_seconds": (1, 60),
    "daily_goal_minutes": (15, 720),
}

LANGUAGES = ("es", "en")
ACCENT_NAMES = ("blue", "violet", "green", "pink", "amber", "cyan")
BACKGROUND_NAMES = ("dark", "pastel")

TAB_ACTIONS = ("close", "switch", "warn")
APP_ACTIONS = ("minimize", "close")
GUARD_MODES = ("blacklist", "whitelist")

# Presets rápidos para la lista negra de Focus Guard.
BLOCK_PRESETS = (
    (
        "Redes Sociales",
        ("facebook.com", "instagram.com", "x.com", "twitter.com", "tiktok.com", "reddit.com", "snapchat.com", "threads.net"),
    ),
    (
        "Shorts/Reels",
        ("youtube.com/shorts", "instagram.com/reels", "facebook.com/reel", "tiktok.com"),
    ),
    (
        "Streaming/Videos",
        ("youtube.com", "netflix.com", "twitch.tv", "disneyplus.com", "primevideo.com", "hulu.com", "max.com", "kick.com"),
    ),
)

# Presets de tiempos: (etiqueta, (enfoque, descanso corto, descanso largo))
TIME_PRESETS = (
    ("25/5", (25, 5, 15)),
    ("50/10", (50, 10, 20)),
    ("90/15", (90, 15, 30)),
)

# Campos que forman un perfil de sesión completo.
PROFILE_KEYS = (
    "focus_minutes",
    "break_minutes",
    "long_break_minutes",
    "long_break_every",
    "prebreak_seconds",
    "grace_seconds",
    "guard_mode",
    "tab_action",
    "app_action",
    "blocked_sites",
    "blocked_apps",
    "whitelist",
)

# Perfiles incluidos por defecto.
DEFAULT_PROFILES = {
    "Estudio Profundo": {
        "focus_minutes": 50,
        "break_minutes": 10,
        "long_break_minutes": 20,
        "long_break_every": 3,
        "prebreak_seconds": 20,
        "grace_seconds": 3,
        "guard_mode": "blacklist",
        "tab_action": "switch",
        "app_action": "minimize",
        "blocked_sites": [
            "facebook.com", "instagram.com", "x.com", "twitter.com", "tiktok.com", "reddit.com",
            "snapchat.com", "threads.net", "youtube.com/shorts", "instagram.com/reels",
            "netflix.com", "twitch.tv", "disneyplus.com", "primevideo.com", "hulu.com",
        ],
        "blocked_apps": [],
        "whitelist": [],
    },
    "Trabajo Normal": {
        "focus_minutes": 25,
        "break_minutes": 5,
        "long_break_minutes": 15,
        "long_break_every": 4,
        "prebreak_seconds": 20,
        "grace_seconds": 3,
        "guard_mode": "blacklist",
        "tab_action": "switch",
        "app_action": "minimize",
        "blocked_sites": ["youtube.com", "instagram.com", "x.com"],
        "blocked_apps": [],
        "whitelist": [],
    },
}

# Perfil "Libre" que traían versiones anteriores; se quita si no se modificó.
_LEGACY_LIBRE_PROFILE = {
    "focus_minutes": 25,
    "break_minutes": 5,
    "long_break_minutes": 15,
    "long_break_every": 4,
    "prebreak_seconds": 20,
    "grace_seconds": 3,
    "guard_mode": "blacklist",
    "tab_action": "warn",
    "app_action": "minimize",
    "blocked_sites": [],
    "blocked_apps": [],
    "whitelist": [],
}

_HOTKEY_MODS = ("Ctrl", "Alt", "Shift", "Win")
_HOTKEY_KEYS = tuple(chr(code) for code in range(ord("A"), ord("Z") + 1)) + tuple(str(d) for d in range(10)) + tuple(
    f"F{n}" for n in range(1, 13)
)

DEFAULTS = {
    "focus_minutes": 25,
    "break_minutes": 5,
    "long_break_minutes": 15,
    "long_break_every": 4,
    "prebreak_seconds": 20,
    "grace_seconds": 3,
    "guard_mode": "blacklist",  # "blacklist" (Lista Negra) | "whitelist" (Lista Blanca)
    "tab_action": "switch",
    "app_action": "minimize",
    "strict_mode": False,  # campo heredado de v1/v2; ya no se usa
    "blocked_sites": ["youtube.com", "instagram.com", "x.com"],
    "blocked_apps": [],
    "whitelist": [],
    "volume": 0.7,
    "muted": False,
    "pill_opacity": 0.9,
    "goal": "",
    "commitment_mode": True,  # Modo Compromiso: bloqueo de pausa + ventanas privadas + salir bloqueado
    "hotkey_start": "Ctrl+Alt+S",
    "hotkey_pill": "Ctrl+Alt+P",
    "active_profile": "Personalizado",
    "dismissed_update": "",
    "language": "es",
    "accent": "blue",
    "background": "dark",
    "daily_goal_minutes": 120,
}


def clean_sites(value):
    """Normaliza URLs, rutas y palabras clave (lista o texto separado por comas).

    Ejemplos: "https://www.YouTube.com/shorts/" -> "youtube.com/shorts",
              "x.com" -> "x.com", "shorts" -> "shorts".
    """
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, (list, tuple)):
        return list(DEFAULTS["blocked_sites"])
    sites = []
    for item in value:
        if not isinstance(item, str):
            continue
        site = item.strip().lower()
        for prefix in ("https://", "http://"):
            if site.startswith(prefix):
                site = site[len(prefix):]
        if site.startswith("www."):
            site = site[4:]
        while "//" in site:
            site = site.replace("//", "/")
        site = site.strip("/").strip(".")
        if site and site not in sites:
            sites.append(site)
    return sites


def clean_apps(value):
    """Normaliza nombres de ejecutables (lista o texto separado por comas)."""
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, (list, tuple)):
        return []
    apps = []
    for item in value:
        if not isinstance(item, str):
            continue
        exe = item.strip().strip('"').lower().replace("\\", "/").rsplit("/", 1)[-1]
        if not exe:
            continue
        if not exe.endswith(".exe"):
            exe += ".exe"
        if exe not in apps:
            apps.append(exe)
    return apps


def clean_hotkey(value, fallback=""):
    """Normaliza un atajo tipo "Ctrl+Alt+S". Devuelve `fallback` si no es válido."""
    if not isinstance(value, str):
        return fallback
    mods = []
    key = ""
    for raw in value.split("+"):
        token = raw.strip()
        if not token:
            continue
        low = token.lower()
        if low in ("ctrl", "control"):
            mod = "Ctrl"
        elif low == "alt":
            mod = "Alt"
        elif low == "shift":
            mod = "Shift"
        elif low in ("win", "meta"):
            mod = "Win"
        else:
            mod = ""
        if mod:
            if mod not in mods:
                mods.append(mod)
            continue
        upper = token.upper()
        if upper not in _HOTKEY_KEYS or key:
            return fallback
        key = upper
    if not key or not any(mod in mods for mod in ("Ctrl", "Alt", "Win")):
        return fallback
    ordered = [mod for mod in _HOTKEY_MODS if mod in mods]
    return "+".join(ordered + [key])


def clean_whitelist(value):
    """Normaliza permitidos: mezcla de páginas/reglas ("scholar.google.com") y ejecutables ("Acrobat.exe")."""
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, (list, tuple)):
        return []
    result = []
    for item in value:
        if not isinstance(item, str):
            continue
        raw = item.strip()
        if not raw:
            continue
        low = raw.lower()
        if low.endswith(".exe") or "\\" in raw:
            cleaned = clean_apps([raw])
        else:
            cleaned = clean_sites([raw])
        for entry in cleaned:
            if entry not in result:
                result.append(entry)
    return result


def _profile_base():
    return {key: DEFAULTS[key] for key in PROFILE_KEYS}


def _clean_profile(raw, fallback=None):
    data = dict(fallback if fallback is not None else _profile_base())
    if isinstance(raw, dict):
        for key in PROFILE_KEYS:
            if key in raw:
                data[key] = raw[key]
    for key in LIMITS:
        data[key] = _clean_int(data.get(key), key)
    data["guard_mode"] = _clean_choice(data.get("guard_mode"), GUARD_MODES, "blacklist")
    data["tab_action"] = _clean_choice(data.get("tab_action"), TAB_ACTIONS, "switch")
    data["app_action"] = _clean_choice(data.get("app_action"), APP_ACTIONS, "minimize")
    data["blocked_sites"] = clean_sites(data.get("blocked_sites"))
    data["blocked_apps"] = clean_apps(data.get("blocked_apps"))
    data["whitelist"] = clean_whitelist(data.get("whitelist")) if data.get("whitelist") else []
    return data


def clean_profiles(value):
    """Usa los perfiles guardados si existen; si no, carga los dos por defecto."""
    profiles = {}
    legacy_libre = _clean_profile(_LEGACY_LIBRE_PROFILE)
    if isinstance(value, dict):
        for name, prof in value.items():
            if not isinstance(name, str) or not name.strip():
                continue
            key = name.strip()[:40]
            cleaned = _clean_profile(prof)
            if key == "Libre" and cleaned == legacy_libre:
                continue
            profiles[key] = cleaned
    if profiles:
        return profiles
    for name, prof in DEFAULT_PROFILES.items():
        profiles[name] = _clean_profile({}, prof)
    return profiles


def capture_profile(cfg):
    """Devuelve un perfil completo con los valores actuales de la configuración."""
    return _clean_profile({key: cfg.get(key) for key in PROFILE_KEYS})


def apply_profile(cfg, name):
    """Copia un perfil guardado sobre la configuración activa. Devuelve True si existe."""
    profiles = cfg.get("profiles") or {}
    if name not in profiles:
        return False
    prof = _clean_profile(profiles[name])
    for key in PROFILE_KEYS:
        cfg[key] = prof[key]
    cfg["active_profile"] = name
    return True


def _clean_int(value, key, fallback=None):
    low, high = LIMITS[key]
    fallback = DEFAULTS[key] if fallback is None else fallback
    try:
        number = int(value)
    except (TypeError, ValueError):
        return fallback
    if number < low or number > high:
        return fallback
    return number


def _clean_unit(value, fallback, low=0.0):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return fallback
    return max(low, min(1.0, number))


def _clean_choice(value, choices, fallback):
    value = str(value or "").strip().lower()
    return value if value in choices else fallback


def load_config():
    migrate_legacy("config.json")
    cfg = dict(DEFAULTS)
    stored = {}
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as fh:
            stored = json.load(fh)
        if isinstance(stored, dict):
            cfg.update({k: v for k, v in stored.items() if k in DEFAULTS})
            if "commitment_mode" in stored or "pause_lock" in stored:
                # v1.4.0 juntó Modo Compromiso y Bloqueo de pausa en una sola opción.
                cfg["commitment_mode"] = bool(stored.get("commitment_mode", False)) or bool(
                    stored.get("pause_lock", False)
                )
    except (OSError, ValueError):
        pass
    for key in LIMITS:
        cfg[key] = _clean_int(cfg.get(key), key)
    cfg["guard_mode"] = _clean_choice(cfg.get("guard_mode"), GUARD_MODES, DEFAULTS["guard_mode"])
    cfg["tab_action"] = _clean_choice(cfg.get("tab_action"), TAB_ACTIONS, DEFAULTS["tab_action"])
    cfg["app_action"] = _clean_choice(cfg.get("app_action"), APP_ACTIONS, DEFAULTS["app_action"])
    cfg["strict_mode"] = bool(cfg.get("strict_mode", False))
    cfg["blocked_sites"] = clean_sites(cfg.get("blocked_sites"))
    cfg["blocked_apps"] = clean_apps(cfg.get("blocked_apps"))
    cfg["whitelist"] = clean_whitelist(cfg.get("whitelist")) if cfg.get("whitelist") else []
    cfg["volume"] = _clean_unit(cfg.get("volume"), DEFAULTS["volume"])
    cfg["muted"] = bool(cfg.get("muted", False))
    cfg["pill_opacity"] = _clean_unit(cfg.get("pill_opacity"), DEFAULTS["pill_opacity"], PILL_OPACITY_MIN)
    cfg["goal"] = str(cfg.get("goal", "") or "").strip()[:120]
    cfg["commitment_mode"] = bool(cfg.get("commitment_mode", True))
    cfg["hotkey_start"] = clean_hotkey(cfg.get("hotkey_start"), DEFAULTS["hotkey_start"])
    cfg["hotkey_pill"] = clean_hotkey(cfg.get("hotkey_pill"), DEFAULTS["hotkey_pill"])
    cfg["profiles"] = clean_profiles(stored.get("profiles") if isinstance(stored, dict) else None)
    active = str(cfg.get("active_profile", "") or "").strip()
    cfg["active_profile"] = active if active in cfg["profiles"] else "Personalizado"
    cfg["dismissed_update"] = str(cfg.get("dismissed_update", "") or "").strip()[:40]
    cfg["language"] = _clean_choice(cfg.get("language"), LANGUAGES, DEFAULTS["language"])
    cfg["accent"] = _clean_choice(cfg.get("accent"), ACCENT_NAMES, DEFAULTS["accent"])
    cfg["background"] = _clean_choice(cfg.get("background"), BACKGROUND_NAMES, DEFAULTS["background"])
    return cfg


def save_config(cfg):
    data = {}
    for key in LIMITS:
        data[key] = _clean_int(cfg.get(key), key)
    data["guard_mode"] = _clean_choice(cfg.get("guard_mode"), GUARD_MODES, DEFAULTS["guard_mode"])
    data["tab_action"] = _clean_choice(cfg.get("tab_action"), TAB_ACTIONS, DEFAULTS["tab_action"])
    data["app_action"] = _clean_choice(cfg.get("app_action"), APP_ACTIONS, DEFAULTS["app_action"])
    data["strict_mode"] = bool(cfg.get("strict_mode", False))
    data["blocked_sites"] = clean_sites(cfg.get("blocked_sites"))
    data["blocked_apps"] = clean_apps(cfg.get("blocked_apps"))
    data["whitelist"] = clean_whitelist(cfg.get("whitelist")) if cfg.get("whitelist") else []
    data["volume"] = _clean_unit(cfg.get("volume"), DEFAULTS["volume"])
    data["muted"] = bool(cfg.get("muted", False))
    data["pill_opacity"] = _clean_unit(cfg.get("pill_opacity"), DEFAULTS["pill_opacity"], PILL_OPACITY_MIN)
    data["goal"] = str(cfg.get("goal", "") or "").strip()[:120]
    data["commitment_mode"] = bool(cfg.get("commitment_mode", True))
    data["hotkey_start"] = clean_hotkey(cfg.get("hotkey_start"), DEFAULTS["hotkey_start"])
    data["hotkey_pill"] = clean_hotkey(cfg.get("hotkey_pill"), DEFAULTS["hotkey_pill"])
    profiles = clean_profiles(cfg.get("profiles"))
    data["profiles"] = profiles
    active = str(cfg.get("active_profile", "") or "").strip()
    data["active_profile"] = active if active in profiles else "Personalizado"
    data["dismissed_update"] = str(cfg.get("dismissed_update", "") or "").strip()[:40]
    data["language"] = _clean_choice(cfg.get("language"), LANGUAGES, DEFAULTS["language"])
    data["accent"] = _clean_choice(cfg.get("accent"), ACCENT_NAMES, DEFAULTS["accent"])
    data["background"] = _clean_choice(cfg.get("background"), BACKGROUND_NAMES, DEFAULTS["background"])
    try:
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        return True
    except OSError:
        return False
