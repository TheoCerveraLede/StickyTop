"""Qt6 compatibility shim supporting PySide6 (primary) and PyQt6 (fallback)."""

try:
    from PySide6 import QtCore, QtGui, QtWidgets

    QT_BINDING = "PySide6"
    Signal = QtCore.Signal
except ImportError:  # pragma: no cover - fallback when only PyQt6 is installed
    try:
        from PyQt6 import QtCore, QtGui, QtWidgets

        QT_BINDING = "PyQt6"
        Signal = QtCore.pyqtSignal
    except ImportError as exc:  # pragma: no cover
        raise ImportError(
            "PinUp GUI requires PySide6 or PyQt6. "
            "Install it with: pip install PySide6"
        ) from exc

__all__ = ["QT_BINDING", "QtCore", "QtGui", "QtWidgets", "Signal"]
