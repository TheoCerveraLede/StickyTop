# Guía para colaborar en PinUp

¡Gracias por tu interés en **PinUp**! Este proyecto busca mantenerse pequeño, claro y fácil de modificar.

## Estructura del proyecto

```text
PinUp/
├── src/pinup/
│   ├── colors.py       # Paletas de 5 colores y rangos/presets de fuente
│   ├── config.py       # Configuración XDG (~/.config/pinup/config.json)
│   ├── storage.py      # Persistencia en archivos .txt + state.json
│   ├── ipc.py          # Servidor/cliente UNIX socket para comandos en vivo
│   ├── kwin.py         # Reglas KWin para KDE Plasma 6 (Wayland/X11)
│   ├── qt_compat.py    # Capa de compatibilidad PySide6 / PyQt6
│   ├── note_window.py  # Widget de cada post-it flotante
│   ├── app.py          # Bandeja del sistema, ciclo de vida e integración IPC
│   └── cli.py          # Interfaz de comandos `pinup`
├── data/               # .desktop, AppStream .metainfo.xml e icono SVG
├── flatpak/            # Manifiesto Flatpak para Flathub / KDE Discover
└── tests/              # Suite de pruebas unitarias (stdlib unittest)
```

## Principios de diseño

1. **Sin dependencias pesadas en el núcleo:** `colors.py`, `config.py`, `storage.py`, `ipc.py`, `kwin.py` y `cli.py` usan únicamente la biblioteca estándar de Python para que la CLI sea instantánea y fácil de testear sin entorno gráfico.
2. **Notas legibles para humanos:** el contenido siempre vive en archivos `.txt` UTF-8 planos.
3. **Cambios pequeños y probados:** toda lógica no gráfica debe incluir pruebas en `tests/`.

## Ejecutar pruebas y linter localmente

```bash
# Linter y formato (requiere instalar dev: pip install -e ".[dev]")
ruff check src tests
ruff format --check src tests

# Pruebas unitarias (incluyendo Qt6 en modo headless si PySide6/PyQt6 está instalado)
QT_QPA_PLATFORM=offscreen PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Buenas ideas para un primer Pull Request

- Mejorar accesibilidad o contraste de las paletas en [src/pinup/colors.py](src/pinup/colors.py).
- Añadir tests adicionales o soporte para exportar todas las notas en lote.
- Afinar el empaquetado Flatpak y las capturas de pantalla para Flathub / KDE Discover.
