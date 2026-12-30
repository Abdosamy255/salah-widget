"""Tiny immediate-mode interaction layer: hit regions, hover state and eased values.

Views register regions while drawing; the window forwards mouse and keyboard
events here and redraws only when something visible changed.
"""

from __future__ import annotations

import time
from typing import Callable


class Region:
    __slots__ = ("id", "x", "y", "w", "h", "click", "drag", "step", "enabled")

    def __init__(self, id, x, y, w, h, click, drag, step, enabled) -> None:
        self.id, self.x, self.y, self.w, self.h = id, x, y, w, h
        self.click, self.drag, self.step, self.enabled = click, drag, step, enabled

    def contains(self, x: float, y: float) -> bool:
        return self.x <= x < self.x + self.w and self.y <= y < self.y + self.h


class UI:
    ANIM_SECONDS = 0.16

    def __init__(self) -> None:
        self.regions: list[Region] = []
        self.hot: str | None = None       # region under the pointer
        self.down: str | None = None      # region being pressed
        self.focus: str | None = None     # keyboard focus (settings window)
        self.inside = False               # pointer is over the window
        self.show_focus = False
        self._anims: dict[str, list[float]] = {}  # id -> [from, target, start time]
        self._pulses: dict[str, float] = {}       # id -> start time
        self.animating = False
        self.pointer = (0.0, 0.0)         # last mouse position while dragging
        # One scrolling list per window. Views report its size, windows move the target.
        self.scroll = self.scroll_target = 0.0
        self.scroll_max = self.scroll_page = 0.0
        self.anchors: dict[str, tuple[float, float]] = {}  # item id -> (top, height) in the list
        self._scroll_time = 0.0

    def begin(self) -> None:
        self.regions.clear()
        self.anchors.clear()
        self.scroll_max = 0.0
        self.animating = False

    def region(self, id: str, x: float, y: float, w: float, h: float,
               click: Callable[[], None] | None = None,
               drag: Callable[[float], None] | None = None,
               step: Callable[[int], None] | None = None, enabled: bool = True) -> None:
        self.regions.append(Region(id, x, y, w, h, click, drag, step, enabled))

    def ease(self, id: str, target: float) -> float:
        """Return a value gliding towards ``target``; the first call starts at rest."""
        now = time.perf_counter()
        a = self._anims.get(id)
        if a is None:
            self._anims[id] = [target, target, 0.0]
            return target
        t = min(1.0, (now - a[2]) / self.ANIM_SECONDS)
        value = a[0] + (a[1] - a[0]) * (1 - (1 - t) ** 3)
        if a[1] != target:
            a[0], a[1], a[2] = value, target, now
            t = 0.0
        if t < 1.0:
            self.animating = True
        return value

    def pulse(self, id: str) -> None:
        """Start a one-shot effect, such as the ripple of a tap."""
        self._pulses[id] = time.perf_counter()

    def pulsing(self, id: str, seconds: float = 0.45) -> float | None:
        """Progress 0..1 of a running pulse, or None."""
        start = self._pulses.get(id)
        if start is None:
            return None
        t = (time.perf_counter() - start) / seconds
        if t >= 1:
            del self._pulses[id]
            return None
        self.animating = True
        return t

    # ---- scrolling
    def scroll_to(self, y: float, smooth: bool = True) -> None:
        self.scroll_target = max(0.0, min(self.scroll_max, y))
        if not smooth:
            self.scroll = self.scroll_target

    def reveal(self, id: str | None) -> None:
        """Scroll just enough to bring an item fully into view."""
        if id in self.anchors:
            top, h = self.anchors[id]
            if top < self.scroll_target or h > self.scroll_page:
                self.scroll_to(top)
            elif top + h > self.scroll_target + self.scroll_page:
                self.scroll_to(top + h - self.scroll_page)

    def scrolled(self, content: float, page: float) -> float:
        """Called by a list view: record its size and return the eased offset."""
        now = time.perf_counter()
        dt = min(0.05, now - self._scroll_time)
        self._scroll_time = now
        self.scroll_page, self.scroll_max = page, max(0.0, content - page)
        self.scroll_target = max(0.0, min(self.scroll_max, self.scroll_target))
        gap = self.scroll_target - self.scroll
        if abs(gap) < 0.4:
            self.scroll = self.scroll_target
        else:
            self.scroll += gap * (1 - 0.5 ** (dt / 0.045))
            self.animating = True
        return self.scroll

    def hover(self, id: str) -> float:
        return self.ease("hot:" + id, 1.0 if self.hot == id else 0.0)

    def at(self, x: float, y: float) -> Region | None:
        for r in reversed(self.regions):
            if r.enabled and r.contains(x, y):
                return r
        return None

    def get(self, id: str | None) -> Region | None:
        return next((r for r in self.regions if r.id == id), None)

    def move_focus(self, direction: int) -> None:
        ids = [r.id for r in self.regions if r.enabled and (r.click or r.step or r.drag)]
        if not ids:
            return
        self.show_focus = True
        if self.focus in ids:
            self.focus = ids[(ids.index(self.focus) + direction) % len(ids)]
        else:
            self.focus = ids[0 if direction > 0 else -1]
