"""Colour themes. Every colour is 0xAARRGGBB."""

from __future__ import annotations

from types import SimpleNamespace


def rgb(hex_color: str, alpha: float = 1.0) -> int:
    return (max(0, min(255, round(alpha * 255))) << 24) | int(hex_color.lstrip("#"), 16)


def fade(color: int, k: float) -> int:
    """Scale the alpha of a colour by k (0..1)."""
    return (round((color >> 24) * max(0.0, min(1.0, k))) << 24) | (color & 0xFFFFFF)


def mix(a: int, b: int, t: float) -> int:
    """Blend two colours channel by channel."""
    out = 0
    for shift in (24, 16, 8, 0):
        ca, cb = a >> shift & 255, b >> shift & 255
        out |= round(ca + (cb - ca) * t) << shift
    return out


def _theme(name: str, dark: bool, bg: str, bg2: str, ink: str, text: str, sub: str, dim: str,
           accent: str, accent_hi: str, accent_lo: str, on_accent: str, ok: str) -> SimpleNamespace:
    """``ink`` tints translucent layers: white on dark themes, brown on the light one."""
    k = 1.0 if dark else 0.9
    return SimpleNamespace(
        name=name, dark=dark,
        bg=int(bg[1:], 16), bg2=int(bg2[1:], 16),
        text=rgb(text), sub=rgb(sub), dim=rgb(dim),
        accent=rgb(accent), accent_hi=rgb(accent_hi), accent_lo=rgb(accent_lo),
        on_accent=rgb(on_accent), ok=rgb(ok),
        card=rgb(ink, 0.050 * k) if dark else rgb("#FFFFFF", 0.52),
        card_hi=rgb(ink, 0.085 * k) if dark else rgb("#FFFFFF", 0.70),
        hover=rgb(ink, 0.10 * k), press=rgb(ink, 0.15 * k),
        line=rgb(ink, 0.085 * k), edge=rgb(ink, 0.14 * k),
        track=rgb(ink, 0.11 * k),
        active=rgb(accent, 0.15 if dark else 0.14),
        active_edge=rgb(accent, 0.30),
    )


THEMES = {
    "emerald": _theme("زمرد الليل", True, "#081512", "#0F2721", "#FFFFFF",
                      "#F2F8F5", "#A6C2B8", "#7C9A90",
                      "#EBC265", "#F8DE9C", "#D9A441", "#1D1503", "#4FD6A2"),
    "royal": _theme("أزرق ملكي", True, "#0A1126", "#15234A", "#FFFFFF",
                    "#F2F5FE", "#A9B7DB", "#7F8EB6",
                    "#86B0FF", "#B9D2FF", "#5C8DF5", "#071331", "#6FDCC0"),
    "sand": _theme("رمال دافئة", False, "#F6EEE1", "#EADBC4", "#4A321A",
                   "#33241A", "#6F5A48", "#8A7461",
                   "#A9531F", "#CF7B3C", "#97460F", "#FFF8EF", "#3F7A4E"),
}
DEFAULT_THEME = "emerald"


def get_theme(key: object) -> SimpleNamespace:
    return THEMES.get(str(key), THEMES[DEFAULT_THEME])
