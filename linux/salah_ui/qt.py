"""One import point for Qt 6: PyQt6 from the distribution, or PySide6 from pip."""

from __future__ import annotations

try:
    from PyQt6 import QtCore, QtGui, QtWidgets
    from PyQt6.QtCore import pyqtSignal as Signal
    QT_BINDING = "PyQt6"
except ImportError:
    try:
        from PySide6 import QtCore, QtGui, QtWidgets
        from PySide6.QtCore import Signal
        QT_BINDING = "PySide6"
    except ImportError as exc:
        raise ImportError(
            "PyQt6 or PySide6 is required. Run ./install.sh or:\n"
            "  sudo apt install python3-pyqt6   (Ubuntu / Debian / Mint)\n"
            "  sudo dnf install python3-pyqt6   (Fedora)\n"
            "  sudo pacman -S python-pyqt6      (Arch)\n"
            "  pip install PySide6              (any distribution)"
        ) from exc

__all__ = ["QtCore", "QtGui", "QtWidgets", "Signal", "QT_BINDING"]
