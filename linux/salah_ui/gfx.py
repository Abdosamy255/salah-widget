"""Anti-aliased canvas on top of QPainter.

It has the same drawing methods as the Windows (GDI+) canvas, so views.py, ui.py,
icons.py and theme.py are the very same files in both versions of the app.

All drawing coordinates are logical pixels; ``scale`` maps them to the display.
Colours are 0xAARRGGBB integers (not premultiplied).
"""

from __future__ import annotations

import math
import os

from .qt import QtCore, QtGui

FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")

# weight key -> (file, fallback weight)
FONTS = {
    "r": ("Cairo-Regular.ttf", QtGui.QFont.Weight.Normal),
    "s": ("Cairo-SemiBold.ttf", QtGui.QFont.Weight.DemiBold),
    "b": ("Cairo-Bold.ttf", QtGui.QFont.Weight.Bold),
    "n": ("Amiri-Regular.ttf", QtGui.QFont.Weight.Normal),
}
SALLA = "\ufdfa"  # the single-glyph "ﷺ" exists in Amiri but not in Cairo
FINE = 8          # fonts are set up this much larger: Qt only takes whole pixel sizes

RectF, PointF = QtCore.QRectF, QtCore.QPointF
_NO_PEN = QtCore.Qt.PenStyle.NoPen
_NO_BRUSH = QtCore.Qt.BrushStyle.NoBrush
_ROUND = QtCore.Qt.PenCapStyle.RoundCap
_JOIN = QtCore.Qt.PenJoinStyle.RoundJoin
_MODE = QtGui.QPainter.CompositionMode


class _Engine:
    """Process-wide state: bundled fonts and measured widths."""

    def __init__(self) -> None:
        self._raw: dict[str, tuple[str, object]] = {}
        self._fonts: dict[tuple[str, float], tuple[QtGui.QFont, QtGui.QFontMetricsF]] = {}
        self._widths: dict[tuple[str, float, str], float] = {}

    def family(self, weight: str) -> tuple[str, object]:
        """(family, weight) of a bundled font file."""
        if weight not in self._raw:
            filename, fallback = FONTS[weight]
            db = QtGui.QFontDatabase
            number = db.addApplicationFont(os.path.join(FONT_DIR, filename))
            names = db.applicationFontFamilies(number) if number >= 0 else []
            self._raw[weight] = (names[0] if names else "sans-serif", fallback)
        return self._raw[weight]

    def font(self, weight: str, size: float) -> tuple[QtGui.QFont, QtGui.QFontMetricsF]:
        key = (weight, size)
        if key not in self._fonts:
            family, bold = self.family(weight)
            font = QtGui.QFont(family)
            font.setWeight(bold)
            font.setPixelSize(max(1, round(size * FINE)))
            font.setHintingPreference(QtGui.QFont.HintingPreference.PreferNoHinting)
            font.setStyleStrategy(QtGui.QFont.StyleStrategy.PreferAntialias)
            self._fonts[key] = (font, QtGui.QFontMetricsF(font))
        return self._fonts[key]


_engine: _Engine | None = None


def engine() -> _Engine:
    global _engine
    if _engine is None:
        _engine = _Engine()
    return _engine


def _color(c: int) -> QtGui.QColor:
    return QtGui.QColor(c >> 16 & 255, c >> 8 & 255, c & 255, c >> 24 & 255)


class Canvas:
    def __init__(self, w: float, h: float, scale: float = 1.0) -> None:
        self.eng = engine()
        self.w, self.h, self.scale = w, h, scale
        self.pw, self.ph = max(1, round(w * scale)), max(1, round(h * scale))
        self.img = QtGui.QImage(self.pw, self.ph, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        self.img.fill(0)
        self.g = QtGui.QPainter(self.img)
        self.g.setRenderHints(QtGui.QPainter.RenderHint.Antialiasing | QtGui.QPainter.RenderHint.TextAntialiasing
                              | QtGui.QPainter.RenderHint.SmoothPixmapTransform)
        self.g.scale(scale, scale)

    def close(self) -> None:
        if self.g is not None:
            self.g.end()
            self.g = None

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    # ---- pixels -----------------------------------------------------------
    def flush(self) -> None:
        """QPainter draws into the image at once; kept for the shared interface."""

    def clear(self, color: int = 0) -> None:
        self.g.save()
        self.g.resetTransform()
        self.g.setCompositionMode(_MODE.CompositionMode_Source)
        self.g.fillRect(0, 0, self.pw, self.ph, _color(color))
        self.g.restore()

    def clip(self, x: float, y: float, w: float, h: float) -> None:
        self.g.setClipRect(RectF(x, y, w, h))

    def unclip(self) -> None:
        self.g.setClipping(False)

    def copy_from(self, src: "Canvas", x: float, y: float, w: float, h: float) -> None:
        """Replace a region with the same region of another canvas (alpha included)."""
        s = self.scale
        px, py = math.floor(x * s), math.floor(y * s)
        box = QtCore.QRect(px, py, math.ceil((x + w) * s) - px, math.ceil((y + h) * s) - py)
        self.g.save()
        self.g.resetTransform()
        self.g.setCompositionMode(_MODE.CompositionMode_Source)
        self.g.drawImage(box.topLeft(), src.img, box)
        self.g.restore()

    def mix_from(self, src: "Canvas", t: float) -> None:
        """self = self*(1-t) + src*t on every channel (used for cross-fades)."""
        t = max(0.0, min(1.0, t))
        self.g.save()
        self.g.resetTransform()
        self.g.setCompositionMode(_MODE.CompositionMode_DestinationIn)
        self.g.fillRect(0, 0, self.pw, self.ph, QtGui.QColor(0, 0, 0, round((1 - t) * 255)))
        self.g.setCompositionMode(_MODE.CompositionMode_Plus)
        self.g.setOpacity(t)
        self.g.drawImage(0, 0, src.img)
        self.g.restore()

    def pixels(self) -> bytes:
        bits = self.img.constBits()
        if hasattr(bits, "setsize"):  # PyQt returns a pointer without a length
            bits.setsize(self.img.sizeInBytes())
        return bytes(bits)

    def save_png(self, path: str) -> None:
        self.img.save(path, "PNG")

    # ---- paint sources ----------------------------------------------------
    @staticmethod
    def _brush(color: int, color2: int | None, x1: float, y1: float, x2: float, y2: float) -> QtGui.QBrush:
        if color2 is None or color2 == color:
            return QtGui.QBrush(_color(color))
        gradient = QtGui.QLinearGradient(x1, y1, x2, y2)
        gradient.setColorAt(0, _color(color))
        gradient.setColorAt(1, _color(color2))
        return QtGui.QBrush(gradient)

    def _paint(self, path: QtGui.QPainterPath, fill: int | None, stroke: int | None, sw: float,
               fill2: int | None = None, box: tuple[float, float, float, float] = (0, 0, 1, 1)) -> None:
        if fill is not None:
            x, y, w, h = box
            self.g.fillPath(path, self._brush(fill, fill2, x, y, x, y + h))
        if stroke is not None:
            self.g.strokePath(path, QtGui.QPen(QtGui.QBrush(_color(stroke)), sw,
                                               QtCore.Qt.PenStyle.SolidLine, _ROUND, _JOIN))

    # ---- shapes -----------------------------------------------------------
    def rrect(self, x: float, y: float, w: float, h: float, r: float,
              fill: int | None = None, stroke: int | None = None, sw: float = 1.0,
              fill2: int | None = None) -> None:
        path = QtGui.QPainterPath()
        r = max(0.0, min(r, w / 2, h / 2))
        path.addRoundedRect(RectF(x, y, w, h), r, r)
        self._paint(path, fill, stroke, sw, fill2, (x, y, w, h))

    def circle(self, cx: float, cy: float, r: float, fill: int | None = None,
               stroke: int | None = None, sw: float = 1.0) -> None:
        path = QtGui.QPainterPath()
        path.addEllipse(PointF(cx, cy), r, r)
        self._paint(path, fill, stroke, sw)

    def glow(self, cx: float, cy: float, r: float, color: int) -> None:
        """Soft radial falloff from ``color`` to transparent."""
        gradient = QtGui.QRadialGradient(PointF(cx, cy), r)
        gradient.setColorAt(0, _color(color))
        gradient.setColorAt(1, _color(color & 0x00FFFFFF))
        path = QtGui.QPainterPath()
        path.addEllipse(PointF(cx, cy), r, r)
        self.g.fillPath(path, QtGui.QBrush(gradient))

    def arc(self, cx: float, cy: float, r: float, start: float, sweep: float,
            color: int, sw: float, color2: int | None = None) -> None:
        """Round-capped arc; degrees run clockwise from 3 o'clock."""
        box = RectF(cx - r, cy - r, 2 * r, 2 * r)
        path = QtGui.QPainterPath()
        path.arcMoveTo(box, -start)
        path.arcTo(box, -start, -sweep)
        brush = self._brush(color, color2, cx - r - sw, cy - r - sw, cx + r + sw, cy + r + sw)
        self.g.strokePath(path, QtGui.QPen(brush, sw, QtCore.Qt.PenStyle.SolidLine, _ROUND, _JOIN))

    def figure(self, segs: tuple, ox: float, oy: float, k: float,
               fill: int | None = None, stroke: int | None = None, sw: float = 1.7) -> None:
        """Draw icon segments: M/L points, A arcs, C beziers, O circles, Z close."""
        path = QtGui.QPainterPath()
        path.setFillRule(QtCore.Qt.FillRule.OddEvenFill)  # what GDI+ paths use
        fresh = True  # the next arc starts a figure instead of joining the last one
        for seg in segs:
            op = seg[0]
            if op == "M":
                path.moveTo(ox + seg[1] * k, oy + seg[2] * k)
                fresh = True
            elif op == "L":
                path.lineTo(ox + seg[1] * k, oy + seg[2] * k)
                fresh = False
            elif op == "A":
                _, cx, cy, r, start, sweep = seg
                box = RectF(ox + (cx - r) * k, oy + (cy - r) * k, 2 * r * k, 2 * r * k)
                if fresh:
                    path.arcMoveTo(box, -start)
                path.arcTo(box, -start, -sweep)
                fresh = False
            elif op == "C":
                _, x1, y1, x2, y2, x, y = seg
                path.cubicTo(ox + x1 * k, oy + y1 * k, ox + x2 * k, oy + y2 * k, ox + x * k, oy + y * k)
                fresh = False
            elif op == "O":
                _, cx, cy, r = seg
                path.addEllipse(PointF(ox + cx * k, oy + cy * k), r * k, r * k)
                fresh = True
            elif op == "Z":
                path.closeSubpath()
                fresh = True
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
            cache[key] = self.eng.font(weight, size)[1].horizontalAdvance(s) / FINE
        return cache[key]

    def text(self, s: str, x: float, y: float, size: float, color: int,
             weight: str = "r", align: str = "r", rtl: bool = True) -> None:
        """Draw one line. ``y`` is the baseline; ``x`` is the edge named by ``align`` (l/c/r)."""
        if not s:
            return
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
        width = self.measure(s, size, weight)
        left = {"l": x, "c": x - width / 2, "r": x - width}[align]
        direction = QtCore.Qt.LayoutDirection
        self.g.save()
        self.g.translate(left, y)
        self.g.scale(1 / FINE, 1 / FINE)
        self.g.setFont(self.eng.font(weight, size)[0])
        self.g.setPen(_color(color))
        self.g.setLayoutDirection(direction.RightToLeft if rtl else direction.LeftToRight)
        self.g.drawText(PointF(0, 0), s)
        self.g.restore()
