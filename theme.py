"""Color de acento y fondo (negro o pastel) configurables para la interfaz de Focus."""
import re

DEFAULT_ACCENT = "blue"
DEFAULT_BACKGROUND = "dark"

# nombre: (etiqueta en español, color base)
ACCENTS = {
    "blue": ("Azul", "#6c8cff"),
    "violet": ("Violeta", "#a78bfa"),
    "green": ("Verde", "#4ade80"),
    "pink": ("Rosa", "#f472b6"),
    "amber": ("Ámbar", "#fbbf24"),
    "cyan": ("Cian", "#22d3ee"),
}

ACCENT_KEYS = tuple(ACCENTS)

# nombre: etiqueta en español
BACKGROUNDS = {
    "dark": "Negro",
    "pastel": "Pastel",
}

BACKGROUND_KEYS = tuple(BACKGROUNDS)

# Colores de la paleta azul original (la que queda si el acento es "blue" y el fondo "dark").
_BLUE = {
    "accent": "#6c8cff",
    "hover": "#7f9bff",
    "pressed": "#5a7af0",
    "light": "#8ea6ff",
    "pale": "#dfe5ff",
    "soft_text": "#b9c6ff",
    "check_text": "#e3e9ff",
    "chip_bg": "#222a3f",
    "selected_bg": "#232a3d",
    "btn_bg": "#1c2333",
    "btn_border": "#2f3a55",
    "update_text": "#cdd8ff",
    "update_bg": "#141b2e",
}

# Colores neutros del tema oscuro original.
_DARK_BG = {
    "bg": "#16181d",
    "card": "#101217",
    "border": "#2a2f3a",
    "border_card": "#232833",
    "border_input": "#2b303c",
    "border_hover": "#3b4250",
    "scroll_handle": "#2b3242",
    "groove": "#222733",
    "chart_empty": "#1a1e27",
    "text": "#eef1f6",
    "text_menu": "#e6e9f0",
    "card_title": "#dfe4ee",
    "text_soft": "#c3cad8",
    "text_hover": "#c9d1e0",
    "text_muted": "#8b93a3",
    "caption": "#7d8698",
    "text_dim": "#6f7787",
    "pill_text": "#9aa3b5",
    "text_disabled": "#4d5568",
    "bg_alert": "#2b1316",
    "bg_warn": "#241c10",
    "banner_bg": "#2a2113",
    "border_warn_soft": "#5c4517",
    "banner_text": "#ffc45c",
    "alert_text": "#ff8a8d",
    "border_alert": "#ff4d4f",
    "border_warn": "#ffb020",
    "handle_hover": "#ffffff",
}

# Paleta pastel (fondo claro).
_PASTEL_BG = {
    "bg": "#f4f1fa",
    "card": "#fdfbff",
    "border": "#d8d1e6",
    "border_card": "#e6e0f0",
    "border_input": "#d8d1e6",
    "border_hover": "#b9aed4",
    "scroll_handle": "#cfc6e0",
    "groove": "#e8e2f2",
    "chart_empty": "#e9e3f4",
    "text": "#241f33",
    "text_menu": "#241f33",
    "card_title": "#2b2540",
    "text_soft": "#4a4460",
    "text_hover": "#3a3450",
    "text_muted": "#6f6885",
    "caption": "#7a7390",
    "text_dim": "#8a83a0",
    "pill_text": "#6f6885",
    "text_disabled": "#b0a9c2",
    "bg_alert": "#fbe2e5",
    "bg_warn": "#fdf1d6",
    "banner_bg": "#fdf1d6",
    "border_warn_soft": "#e9c877",
    "banner_text": "#8a5a00",
    "alert_text": "#d6363b",
    "border_alert": "#ff4d4f",
    "border_warn": "#ffb020",
}

# Hex original -> rol de la paleta. Se reemplazan dentro de las hojas de estilo.
_ACCENT_TOKENS = {
    "#6c8cff": "accent",
    "#7f9bff": "hover",
    "#5a7af0": "pressed",
    "#8ea6ff": "light",
    "#dfe5ff": "pale",
    "#b9c6ff": "soft_text",
    "#e3e9ff": "check_text",
    "#222a3f": "chip_bg",
    "#232a3d": "selected_bg",
    "#1c2333": "btn_bg",
    "#2f3a55": "btn_border",
    "#cdd8ff": "update_text",
    "#141b2e": "update_bg",
}

_BG_TOKENS = {
    "#16181d": "bg",
    "#101217": "card",
    "#2a2f3a": "border",
    "#232833": "border_card",
    "#2b303c": "border_input",
    "#3b4250": "border_hover",
    "#2b3242": "scroll_handle",
    "#222733": "groove",
    "#1a1e27": "chart_empty",
    "#eef1f6": "text",
    "#e6e9f0": "text_menu",
    "#dfe4ee": "card_title",
    "#c3cad8": "text_soft",
    "#c9d1e0": "text_hover",
    "#8b93a3": "text_muted",
    "#7d8698": "caption",
    "#6f7787": "text_dim",
    "#9aa3b5": "pill_text",
    "#4d5568": "text_disabled",
    "#2b1316": "bg_alert",
    "#241c10": "bg_warn",
    "#2a2113": "banner_bg",
    "#5c4517": "border_warn_soft",
    "#ffc45c": "banner_text",
    "#ff8a8d": "alert_text",
    "#ff4d4f": "border_alert",
    "#ffb020": "border_warn",
    "#ffffff": "handle_hover",
}

_TOKEN_MAP = {}
_TOKEN_MAP.update(_ACCENT_TOKENS)
_TOKEN_MAP.update(_BG_TOKENS)

_PATTERN = re.compile("|".join(re.escape(h) for h in sorted(_TOKEN_MAP, key=len, reverse=True)), re.IGNORECASE)

_CURRENT = DEFAULT_ACCENT
_CURRENT_BG = DEFAULT_BACKGROUND
_PALETTE = dict(_BLUE)
_BG_PALETTE = dict(_DARK_BG)


def _mix(hex_a, hex_b, amount_b):
    a = [int(hex_a[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(hex_b[i:i + 2], 16) for i in (1, 3, 5)]
    out = []
    for ca, cb in zip(a, b):
        value = int(round(ca * (1.0 - amount_b) + cb * amount_b))
        out.append(max(0, min(255, value)))
    return "#{:02x}{:02x}{:02x}".format(*out)


def _build_palette(base, background="dark"):
    if background == "pastel":
        return {
            "accent": base,
            "hover": _mix(base, "#000000", 0.10),
            "pressed": _mix(base, "#000000", 0.22),
            "light": _mix(base, "#ffffff", 0.20),
            "pale": base,
            "soft_text": _mix(base, "#000000", 0.48),
            "check_text": _mix(base, "#000000", 0.56),
            "chip_bg": _mix(base, "#ffffff", 0.82),
            "selected_bg": _mix(base, "#ffffff", 0.86),
            "btn_bg": _mix(base, "#ffffff", 0.88),
            "btn_border": _mix(base, "#ffffff", 0.52),
            "update_text": _mix(base, "#000000", 0.46),
            "update_bg": _mix(base, "#ffffff", 0.86),
            "handle_hover": _mix(base, "#000000", 0.15),
        }
    bg = "#16181d"
    return {
        "accent": base,
        "hover": _mix(base, "#ffffff", 0.18),
        "pressed": _mix(base, "#000000", 0.16),
        "light": _mix(base, "#ffffff", 0.34),
        "pale": _mix(base, "#ffffff", 0.66),
        "soft_text": _mix(base, "#ffffff", 0.60),
        "check_text": _mix(base, "#ffffff", 0.80),
        "chip_bg": _mix(base, bg, 0.82),
        "selected_bg": _mix(base, bg, 0.84),
        "btn_bg": _mix(base, bg, 0.90),
        "btn_border": _mix(base, bg, 0.70),
        "update_text": _mix(base, "#ffffff", 0.76),
        "update_bg": _mix(base, bg, 0.88),
        "handle_hover": "#ffffff",
    }


def _rebuild():
    global _PALETTE, _BG_PALETTE
    if _CURRENT_BG == "pastel":
        _BG_PALETTE = dict(_PASTEL_BG)
    else:
        _BG_PALETTE = dict(_DARK_BG)
    if _CURRENT == "blue" and _CURRENT_BG == "dark":
        _PALETTE = dict(_BLUE)
    else:
        _PALETTE = _build_palette(ACCENTS[_CURRENT][1], _CURRENT_BG)


def set_accent(name):
    global _CURRENT
    _CURRENT = name if name in ACCENTS else DEFAULT_ACCENT
    _rebuild()


def set_background(name):
    global _CURRENT_BG
    _CURRENT_BG = name if name in BACKGROUNDS else DEFAULT_BACKGROUND
    _rebuild()


def current_accent():
    return _CURRENT


def current_background():
    return _CURRENT_BG


def accent_base(name=None):
    name = name if name in ACCENTS else _CURRENT
    return ACCENTS[name][1]


def c(role):
    """Devuelve un color de la paleta actual (accent, light, bg, card, text, border, ...)."""
    if role in _PALETTE:
        return _PALETTE[role]
    return _BG_PALETTE.get(role, _PALETTE["accent"])


def apply(text):
    """Sustituye los colores originales por los de la paleta y fondo actuales."""
    if _CURRENT == "blue" and _CURRENT_BG == "dark":
        return text

    def replace(match):
        role = _TOKEN_MAP.get(match.group(0).lower())
        if role in _PALETTE:
            return _PALETTE[role]
        return _BG_PALETTE.get(role, match.group(0))

    return _PATTERN.sub(replace, text)
