"""Anti-aliased, per-pixel-alpha canvas on top of GDI+ (ctypes only).

A Canvas owns a top-down 32-bit premultiplied DIB section. GDI+ draws straight
into those pixels, and the window code presents them with BitBlt (acrylic
windows) or UpdateLayeredWindow (toasts), so nothing is copied in Python.

All drawing coordinates are logical pixels; ``scale`` maps them to the display.
Colours are 0xAARRGGBB integers (not premultiplied).
"""

from __future__ import annotations

import ctypes
from ctypes import POINTER, byref, c_float, c_int, c_ubyte, c_uint32, c_void_p, c_wchar_p
import math
import os

FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")

# weight key -> (file, GDI+ family name, GDI+ style bits)
FONTS = {
    "r": ("Cairo-Regular.ttf", "Cairo", 0),
    "s": ("Cairo-SemiBold.ttf", "Cairo SemiBold", 0),
    "b": ("Cairo-Bold.ttf", "Cairo", 1),
    "n": ("Amiri-Regular.ttf", "Amiri", 0),
}
SALLA = "\ufdfa"  # the single-glyph "ﷺ" exists in Amiri but not in Cairo

gdip = ctypes.WinDLL("gdiplus")
gdi32 = ctypes.WinDLL("gdi32")


class RectF(ctypes.Structure):
    _fields_ = [("x", c_float), ("y", c_float), ("w", c_float), ("h", c_float)]


class PointF(ctypes.Structure):
    _fields_ = [("x", c_float), ("y", c_float)]


class _StartupInput(ctypes.Structure):
    _fields_ = [("version", c_uint32), ("cb", c_void_p), ("no_bg", c_int), ("no_codecs", c_int)]


class _BitmapInfoHeader(ctypes.Structure):
    _fields_ = [
        ("biSize", c_uint32), ("biWidth", c_int), ("biHeight", c_int),
        ("biPlanes", ctypes.c_uint16), ("biBitCount", ctypes.c_uint16),
        ("biCompression", c_uint32), ("biSizeImage", c_uint32),
        ("biXPelsPerMeter", c_int), ("biYPelsPerMeter", c_int),
        ("biClrUsed", c_uint32), ("biClrImportant", c_uint32),
    ]


class BlendFunction(ctypes.Structure):
    _fields_ = [("op", c_ubyte), ("flags", c_ubyte), ("alpha", c_ubyte), ("format", c_ubyte)]


P, F, I, U = c_void_p, c_float, c_int, c_uint32
_SIGS = {
    "GdiplusStartup": [POINTER(c_void_p), POINTER(_StartupInput), P],
    "GdipCreateBitmapFromScan0": [I, I, I, I, P, POINTER(P)],
    "GdipDisposeImage": [P],
    "GdipGetImageGraphicsContext": [P, POINTER(P)],
    "GdipDeleteGraphics": [P],
    "GdipFlush": [P, I],
    "GdipGraphicsClear": [P, U],
    "GdipSetSmoothingMode": [P, I],
    "GdipSetPixelOffsetMode": [P, I],
    "GdipSetTextRenderingHint": [P, I],
    "GdipSetCompositingMode": [P, I],
    "GdipScaleWorldTransform": [P, F, F, I],
    "GdipSetClipRect": [P, F, F, F, F, I],
    "GdipResetClip": [P],
    "GdipCreatePath": [I, POINTER(P)],
    "GdipDeletePath": [P],
    "GdipStartPathFigure": [P],
    "GdipClosePathFigure": [P],
    "GdipAddPathLine": [P, F, F, F, F],
    "GdipAddPathArc": [P, F, F, F, F, F, F],
    "GdipAddPathBezier": [P, F, F, F, F, F, F, F, F],
    "GdipAddPathEllipse": [P, F, F, F, F],
    "GdipCreateSolidFill": [U, POINTER(P)],
    "GdipCreateLineBrush": [POINTER(PointF), POINTER(PointF), U, U, I, POINTER(P)],
    "GdipCreatePathGradientFromPath": [P, POINTER(P)],
    "GdipSetPathGradientCenterColor": [P, U],
    "GdipSetPathGradientSurroundColorsWithCount": [P, POINTER(U), POINTER(I)],
    "GdipDeleteBrush": [P],
    "GdipFillPath": [P, P, P],
    "GdipCreatePen1": [U, F, I, POINTER(P)],
    "GdipCreatePen2": [P, F, I, POINTER(P)],
    "GdipSetPenLineCap197819": [P, I, I, I],
    "GdipSetPenLineJoin": [P, I],
    "GdipDeletePen": [P],
    "GdipDrawPath": [P, P, P],
    "GdipNewPrivateFontCollection": [POINTER(P)],
    "GdipPrivateAddFontFile": [P, c_wchar_p],
    "GdipCreateFontFamilyFromName": [c_wchar_p, P, POINTER(P)],
    "GdipGetCellAscent": [P, I, POINTER(ctypes.c_uint16)],
    "GdipGetEmHeight": [P, I, POINTER(ctypes.c_uint16)],
    "GdipCreateFont": [P, F, I, I, POINTER(P)],
    "GdipDeleteFont": [P],
    "GdipStringFormatGetGenericTypographic": [POINTER(P)],
    "GdipCloneStringFormat": [P, POINTER(P)],
    "GdipSetStringFormatFlags": [P, I],
    "GdipSetStringFormatAlign": [P, I],
    "GdipDrawString": [P, c_wchar_p, I, P, POINTER(RectF), P, P],
    "GdipMeasureString": [P, c_wchar_p, I, P, POINTER(RectF), P, POINTER(RectF), POINTER(I), POINTER(I)],
    "GdipSaveImageToFile": [P, c_wchar_p, P, P],
}
for _name, _args in _SIGS.items():
    _fn = getattr(gdip, _name)
    _fn.argtypes = _args
    _fn.restype = c_int

gdi32.CreateCompatibleDC.argtypes = [P]
gdi32.CreateCompatibleDC.restype = P
gdi32.CreateDIBSection.argtypes = [P, P, U, POINTER(P), P, U]
gdi32.CreateDIBSection.restype = P
gdi32.SelectObject.argtypes = [P, P]
gdi32.SelectObject.restype = P
gdi32.DeleteObject.argtypes = [P]
gdi32.DeleteDC.argtypes = [P]
gdi32.BitBlt.argtypes = [P, I, I, I, I, P, I, I, U]
gdi32.GdiAlphaBlend.argtypes = [P, I, I, I, I, P, I, I, I, I, BlendFunction]

SRCCOPY = 0x00CC0020
_PARGB32 = 0x000E200B


class _Engine:
    """Process-wide GDI+ state: token, bundled fonts, string formats."""

    def __init__(self) -> None:
        token = c_void_p()
        status = gdip.GdiplusStartup(byref(token), byref(_StartupInput(1, None, 0, 0)), None)
        if status:
            raise RuntimeError(f"GDI+ failed to start (status {status})")
        self._collections: dict[str, c_void_p] = {}
        self._families: dict[str, tuple[c_void_p, int, float]] = {}
        self._fonts: dict[tuple[str, float], c_void_p] = {}
        self._formats: dict[tuple[bool, int], c_void_p] = {}
        self._widths: dict[tuple[str, float, str], float] = {}

    def family(self, weight: str) -> tuple[c_void_p, int, float]:
        if weight in self._families:
            return self._families[weight]
        filename, name, style = FONTS[weight]
        fam = c_void_p()
        # One collection per file: a missing or damaged font only affects itself.
        coll = c_void_p()
        gdip.GdipNewPrivateFontCollection(byref(coll))
        gdip.GdipPrivateAddFontFile(coll, os.path.join(FONT_DIR, filename))
        if gdip.GdipCreateFontFamilyFromName(name, coll, byref(fam)) or not fam:
            fam = c_void_p()
            gdip.GdipCreateFontFamilyFromName("Segoe UI", None, byref(fam))
            style = 1 if weight in "sb" else 0
        self._collections[weight] = coll
        ascent, em = ctypes.c_uint16(), ctypes.c_uint16()
        gdip.GdipGetCellAscent(fam, style, byref(ascent))
        gdip.GdipGetEmHeight(fam, style, byref(em))
        self._families[weight] = (fam, style, ascent.value / max(1, em.value))
        return self._families[weight]

    def font(self, weight: str, size: float) -> c_void_p:
        key = (weight, size)
        if key not in self._fonts:
            fam, style, _ = self.family(weight)
            font = c_void_p()
            gdip.GdipCreateFont(fam, size, style, 0, byref(font))  # 0 = world units
            self._fonts[key] = font
        return self._fonts[key]

    def format(self, rtl: bool, align: int) -> c_void_p:
        key = (rtl, align)
        if key not in self._formats:
            base, fmt = c_void_p(), c_void_p()
            gdip.GdipStringFormatGetGenericTypographic(byref(base))
            gdip.GdipCloneStringFormat(base, byref(fmt))
            # NoWrap | NoClip | MeasureTrailingSpaces [| DirectionRightToLeft]
            gdip.GdipSetStringFormatFlags(fmt, 0x1000 | 0x4000 | 0x800 | (1 if rtl else 0))
            gdip.GdipSetStringFormatAlign(fmt, align)
            self._formats[key] = fmt
        return self._formats[key]


_engine: _Engine | None = None


def engine() -> _Engine:
    global _engine
    if _engine is None:
        _engine = _Engine()
    return _engine


class Canvas:
    def __init__(self, w: float, h: float, scale: float = 1.0) -> None:
        self.eng = engine()
        self.w, self.h, self.scale = w, h, scale
        self.pw, self.ph = max(1, round(w * scale)), max(1, round(h * scale))
        hdr = _BitmapInfoHeader(40, self.pw, -self.ph, 1, 32, 0, 0, 0, 0, 0, 0)
        self.bits = c_void_p()
        self.dc = gdi32.CreateCompatibleDC(None)
        self.hbmp = gdi32.CreateDIBSection(self.dc, byref(hdr), 0, byref(self.bits), None, 0)
        if not self.hbmp:
            gdi32.DeleteDC(self.dc)
            raise MemoryError("CreateDIBSection failed")
        self._old = gdi32.SelectObject(self.dc, self.hbmp)
        self.img, self.g = c_void_p(), c_void_p()
        gdip.GdipCreateBitmapFromScan0(self.pw, self.ph, self.pw * 4, _PARGB32, self.bits, byref(self.img))
        gdip.GdipGetImageGraphicsContext(self.img, byref(self.g))
        gdip.GdipSetSmoothingMode(self.g, 4)       # anti-alias
        gdip.GdipSetPixelOffsetMode(self.g, 4)     # half-pixel: crisp edges
        gdip.GdipSetTextRenderingHint(self.g, 4)   # grey-scale AA, unhinted advances
        gdip.GdipScaleWorldTransform(self.g, scale, scale, 0)

    def close(self) -> None:
        if self.dc:
            gdip.GdipDeleteGraphics(self.g)
            gdip.GdipDisposeImage(self.img)
            gdi32.SelectObject(self.dc, self._old)
            gdi32.DeleteObject(self.hbmp)
            gdi32.DeleteDC(self.dc)
            self.dc = None

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    # ---- pixels -----------------------------------------------------------
    def flush(self) -> None:
        gdip.GdipFlush(self.g, 1)

    def clear(self, color: int = 0) -> None:
        gdip.GdipGraphicsClear(self.g, color)

    def clip(self, x: float, y: float, w: float, h: float) -> None:
        gdip.GdipSetClipRect(self.g, x, y, w, h, 0)

    def unclip(self) -> None:
        gdip.GdipResetClip(self.g)

    def copy_from(self, src: "Canvas", x: float, y: float, w: float, h: float) -> None:
        """Replace a region with the same region of another canvas (alpha included)."""
        self.flush()
        s = self.scale
        px, py = math.floor(x * s), math.floor(y * s)
        gdi32.BitBlt(self.dc, px, py, math.ceil((x + w) * s) - px, math.ceil((y + h) * s) - py,
                     src.dc, px, py, SRCCOPY)

    def mix_from(self, src: "Canvas", t: float) -> None:
        """self = self*(1-t) + src*t on every channel (used for cross-fades)."""
        self.flush()
        w, h = min(self.pw, src.pw), min(self.ph, src.ph)
        a = max(0, min(255, round(t * 255)))
        gdi32.GdiAlphaBlend(self.dc, 0, 0, w, h, src.dc, 0, 0, w, h, BlendFunction(0, 0, a, 0))

    def pixels(self) -> bytes:
        self.flush()
        return ctypes.string_at(self.bits, self.pw * self.ph * 4)

    def save_png(self, path: str) -> None:
        self.flush()
        clsid = (c_ubyte * 16).from_buffer_copy(
            bytes.fromhex("06f47c55041ad3119a730000f81ef32e"))  # built-in PNG encoder
        gdip.GdipSaveImageToFile(self.img, path, ctypes.cast(clsid, c_void_p), None)

    # ---- paint sources ----------------------------------------------------
    @staticmethod
    def _brush(color: int, color2: int | None, x1: float, y1: float, x2: float, y2: float) -> c_void_p:
        brush = c_void_p()
        if color2 is None or color2 == color:
            gdip.GdipCreateSolidFill(color, byref(brush))
        else:
            gdip.GdipCreateLineBrush(byref(PointF(x1, y1)), byref(PointF(x2, y2)),
                                     color, color2, 3, byref(brush))
        return brush

    def _paint(self, path: c_void_p, fill: int | None, stroke: int | None, sw: float,
               fill2: int | None = None, box: tuple[float, float, float, float] = (0, 0, 1, 1)) -> None:
        if fill is not None:
            x, y, w, h = box
            brush = self._brush(fill, fill2, x, y - 0.5, x, y + h + 0.5)
            gdip.GdipFillPath(self.g, brush, path)
            gdip.GdipDeleteBrush(brush)
        if stroke is not None:
            pen = c_void_p()
            gdip.GdipCreatePen1(stroke, sw, 0, byref(pen))
            gdip.GdipSetPenLineCap197819(pen, 2, 2, 0)
            gdip.GdipSetPenLineJoin(pen, 2)
            gdip.GdipDrawPath(self.g, pen, path)
            gdip.GdipDeletePen(pen)
        gdip.GdipDeletePath(path)

    # ---- shapes -----------------------------------------------------------
    def rrect(self, x: float, y: float, w: float, h: float, r: float,
              fill: int | None = None, stroke: int | None = None, sw: float = 1.0,
              fill2: int | None = None) -> None:
        path = c_void_p()
        gdip.GdipCreatePath(0, byref(path))
        d = max(0.01, min(2 * r, w, h))
        gdip.GdipAddPathArc(path, x, y, d, d, 180, 90)
        gdip.GdipAddPathArc(path, x + w - d, y, d, d, 270, 90)
        gdip.GdipAddPathArc(path, x + w - d, y + h - d, d, d, 0, 90)
        gdip.GdipAddPathArc(path, x, y + h - d, d, d, 90, 90)
        gdip.GdipClosePathFigure(path)
        self._paint(path, fill, stroke, sw, fill2, (x, y, w, h))

    def circle(self, cx: float, cy: float, r: float, fill: int | None = None,
               stroke: int | None = None, sw: float = 1.0) -> None:
        path = c_void_p()
        gdip.GdipCreatePath(0, byref(path))
        gdip.GdipAddPathEllipse(path, cx - r, cy - r, 2 * r, 2 * r)
        self._paint(path, fill, stroke, sw)

    def glow(self, cx: float, cy: float, r: float, color: int) -> None:
        """Soft radial falloff from ``color`` to transparent."""
        path, brush = c_void_p(), c_void_p()
        gdip.GdipCreatePath(0, byref(path))
        gdip.GdipAddPathEllipse(path, cx - r, cy - r, 2 * r, 2 * r)
        gdip.GdipCreatePathGradientFromPath(path, byref(brush))
        gdip.GdipSetPathGradientCenterColor(brush, color)
        gdip.GdipSetPathGradientSurroundColorsWithCount(
            brush, (U * 1)(color & 0x00FFFFFF), byref(c_int(1)))
        gdip.GdipFillPath(self.g, brush, path)
        gdip.GdipDeleteBrush(brush)
        gdip.GdipDeletePath(path)

    def arc(self, cx: float, cy: float, r: float, start: float, sweep: float,
            color: int, sw: float, color2: int | None = None) -> None:
        """Round-capped arc; degrees run clockwise from 3 o'clock."""
        path, pen = c_void_p(), c_void_p()
        gdip.GdipCreatePath(0, byref(path))
        gdip.GdipAddPathArc(path, cx - r, cy - r, 2 * r, 2 * r, start, sweep)
        brush = self._brush(color, color2, cx - r - sw, cy - r - sw, cx + r + sw, cy + r + sw)
        gdip.GdipCreatePen2(brush, sw, 0, byref(pen))
        gdip.GdipSetPenLineCap197819(pen, 2, 2, 0)
        gdip.GdipDrawPath(self.g, pen, path)
        gdip.GdipDeletePen(pen)
        gdip.GdipDeleteBrush(brush)
        gdip.GdipDeletePath(path)

    def figure(self, segs: tuple, ox: float, oy: float, k: float,
               fill: int | None = None, stroke: int | None = None, sw: float = 1.7) -> None:
        """Draw icon segments: M/L points, A arcs, C beziers, O circles, Z close."""
        path = c_void_p()
        gdip.GdipCreatePath(0, byref(path))
        px = py = 0.0
        for seg in segs:
            op = seg[0]
            if op == "M":
                gdip.GdipStartPathFigure(path)
                px, py = seg[1], seg[2]
            elif op == "L":
                gdip.GdipAddPathLine(path, ox + px * k, oy + py * k, ox + seg[1] * k, oy + seg[2] * k)
                px, py = seg[1], seg[2]
            elif op == "A":
                _, cx, cy, r, start, sweep = seg
                gdip.GdipAddPathArc(path, ox + (cx - r) * k, oy + (cy - r) * k,
                                    2 * r * k, 2 * r * k, start, sweep)
                end = math.radians(start + sweep)
                px, py = cx + r * math.cos(end), cy + r * math.sin(end)
            elif op == "C":
                _, x1, y1, x2, y2, x, y = seg
                gdip.GdipAddPathBezier(path, ox + px * k, oy + py * k, ox + x1 * k, oy + y1 * k,
                                       ox + x2 * k, oy + y2 * k, ox + x * k, oy + y * k)
                px, py = x, y
            elif op == "O":
                gdip.GdipStartPathFigure(path)
                _, cx, cy, r = seg
                gdip.GdipAddPathEllipse(path, ox + (cx - r) * k, oy + (cy - r) * k, 2 * r * k, 2 * r * k)
            elif op == "Z":
                gdip.GdipClosePathFigure(path)
        self._paint(path, fill, stroke, sw)

    # ---- text -------------------------------------------------------------
    def measure(self, s: str, size: float, weight: str = "r") -> float:
        if SALLA in s and weight != "n":
            head, _, tail = s.partition(SALLA)
            return (self.measure(head.rstrip(), size, weight) + size * 0.35 + self.measure(SALLA, size * 1.15, "n")
                    + (self.measure(tail, size, weight) if tail else 0.0))
        if not s:
            return 0.0
        cache = self.eng._widths
        key = (weight, size, s)
        if key not in cache:
            if len(cache) > 400:
                cache.clear()
            box, out = RectF(0, 0, 0, 0), RectF()
            gdip.GdipMeasureString(self.g, s, -1, self.eng.font(weight, size), byref(box),
                                   self.eng.format(False, 0), byref(out), None, None)
            cache[key] = out.w
        return cache[key]

    def text(self, s: str, x: float, y: float, size: float, color: int,
             weight: str = "r", align: str = "r", rtl: bool = True) -> None:
        """Draw one line. ``y`` is the baseline; ``x`` is the edge named by ``align`` (l/c/r)."""
        if SALLA in s and weight != "n":
            total = self.measure(s, size, weight)
            right = {"r": x, "c": x + total / 2, "l": x + total}[align]
            head, _, tail = s.partition(SALLA)
            head = head.rstrip()
            self.text(head, right, y, size, color, weight, "r")
            right -= self.measure(head, size, weight) + size * 0.35
            self.text(SALLA, right, y, size * 1.15, color, "n", "r")
            if tail:
                self.text(tail, right - self.measure(SALLA, size * 1.15, "n"), y, size, color, weight, "r")
            return
        near = "r" if rtl else "l"
        code = 1 if align == "c" else (0 if align == near else 2)
        ascent = self.eng.family(weight)[2] * size
        brush = c_void_p()
        gdip.GdipCreateSolidFill(color, byref(brush))
        gdip.GdipDrawString(self.g, s, -1, self.eng.font(weight, size),
                            byref(RectF(x, y - ascent, 0, 0)), self.eng.format(rtl, code), brush)
        gdip.GdipDeleteBrush(brush)
