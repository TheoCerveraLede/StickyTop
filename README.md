# PinUp

[![CI](https://github.com/TheoCerveraLede/PinUp/actions/workflows/ci.yml/badge.svg)](https://github.com/TheoCerveraLede/PinUp/actions/workflows/ci.yml)

**PinUp** es una aplicación minimalista, de código abierto y colaborativa de notas adhesivas (*post-its* flotantes) pensada especialmente para **KDE Plasma 6** (Wayland y X11) y distribuida para llegar a **KDE Discover** vía Flathub.

Su filosofía es la simplicidad extrema: pequeños recuadros de colores que flotan sobre el escritorio sin molestar a las ventanas que tienen detrás y que guardan cada nota en archivos `.txt` planos y legibles.

---

## Características principales

- **Post-its reales siempre visibles:** ventanas sin bordes que pueden mantenerse encima del resto de aplicaciones (`Always on Top`) y solo toman el foco cuando haces clic en ellas.
- **Almacenamiento transparente en `.txt`:** cada nota es un archivo UTF-8 independiente en `~/.local/share/pinup/notes/<id>.txt`, sin formatos propietarios ni bases de datos opacas.
- **Configuración mínima y práctica:**
  - **5 colores pastel clásicos:** `yellow`, `pink`, `blue`, `green`, `purple`.
  - **Tamaño de fuente ajustable:** de `9` a `32` pt (atajos rápidos y presets `S`, `M`, `L`, `XL`).
- **Comandos desde terminal (CLI + IPC):** crea, edita, lista, muestra, oculta, exporta a `.txt` o elimina notas desde cualquier script o atajo global de KDE. Si la app está abierta, los cambios se reflejan en vivo.
- **Integración con KDE Plasma 6 Wayland:** incluye el comando `pinup kwin-setup` para configurar la regla de ventana en KWin (`keep above`, ocultar de la barra de tareas y del selector Alt+Tab).
- **Bandeja del sistema (System Tray):** acceso rápido para crear notas, mostrar/ocultar todas o recuperar notas ocultas.

---

## Requisitos e instalación

### Opción 1: Ejecución local con Python (desarrollo)

Requiere **Python 3.10+** y **PySide6** (o `PyQt6`).

```bash
git clone https://github.com/theocerveralede/PinUp.git
cd PinUp
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
pinup
```

*(En Debian/Ubuntu/Fedora también puedes usar el paquete de Qt6 de tu distribución si prefieres no usar `pip` para PySide6).*

### Opción 2: Flatpak local (preparado para Flathub / KDE Discover)

```bash
flatpak-builder --user --install --force-clean build-dir flatpak/io.github.theocerveralede.PinUp.json
flatpak run io.github.theocerveralede.PinUp
```

---

## Uso y comandos (CLI)

Si ejecutas `pinup` sin argumentos, se inicia la interfaz gráfica con tus post-its abiertos y un icono en la bandeja del sistema.

| Comando | Descripción |
| --- | --- |
| `pinup` / `pinup gui` | Inicia la app gráfica (o trae al frente los post-its si ya está corriendo). |
| `pinup new "Comprar café"` | Crea una nota nueva (`--color`, `--font-size`, `--x`, `--y`, `--unpinned`, `--no-gui`). |
| `pinup list` | Lista todas las notas (`--json` para salida estructurada, `--all` para ver detalles). |
| `pinup show [id]` | Muestra una nota por ID (o prefijo) o todas (`all`). |
| `pinup hide [id]` | Oculta una nota o todas sin borrarlas. |
| `pinup toggle` | Alterna entre mostrar y ocultar todos los post-its (ideal para atajo de KDE). |
| `pinup edit <id> --color blue --font-size 16` | Modifica texto (`--text`), color, tamaño de fuente o estado fijado (`--pin` / `--unpin`). |
| `pinup save <id> [ruta.txt]` | Exporta una nota a un archivo `.txt` específico. |
| `pinup delete <id>` | Elimina una nota (o `--all` para limpiar todas). |
| `pinup config --color green --font-size 14` | Configura los valores por defecto de las nuevas notas. |
| `pinup kwin-setup [--apply \| --remove]` | Muestra o aplica la regla de KWin para mantener los post-its encima en Wayland. |
| `pinup quit` | Cierra la instancia en ejecución limpiamente. |

### Uso visual de cada Post-it

- **Barra superior limpia:** solo muestra el botón de opciones (`⋯`) y el botón de cerrar/eliminar (`×`); puedes arrastrar cualquier espacio de la barra superior para mover la nota.
- **Menú `⋯`:** agrupa todas las opciones (*New Note*, *Always on Top* activado por defecto, selector de 5 colores, tamaño de fuente, guardar como `.txt`, ocultar y eliminar).
- **Redimensionable:** arrastra cualquiera de los bordes, las esquinas o el tirador inferior derecho.

### Atajos dentro de cada Post-it

- `Ctrl + N`: Nueva nota
- `Ctrl + S`: Exportar nota como `.txt`
- `Ctrl + P`: Fijar / desfijar encima de todo
- `Ctrl + +` / `Ctrl + -` / `Ctrl + 0`: Aumentar, reducir o restablecer tamaño de fuente
- `Ctrl + W`: Ocultar nota (sigue guardada en disco y accesible desde la bandeja)
- `Ctrl + Shift + D`: Eliminar nota definitivamente

---

## Soporte para KDE Plasma 6 (Wayland)

En sesiones Wayland, **PinUp** utiliza automáticamente XWayland (`QT_QPA_PLATFORM=xcb` cuando `DISPLAY` está disponible) para que `Always on Top`, el posicionamiento exacto `(x, y)` y la visibilidad en la barra de tareas funcionen de forma nativa e inmediata sin configuración extra.

Si prefieres ejecutarlo en modo Wayland puro (`QT_QPA_PLATFORM=wayland pinup`), puedes añadir opcionalmente la regla de KWin para forzar *siempre encima*:

```bash
pinup kwin-setup --apply
```

Esto añade una regla idempotente en `~/.config/kwinrulesrc` (`above=true`) y recarga KWin automáticamente. Puedes revertirlo en cualquier momento con `pinup kwin-setup --remove`.

---

## Hoja de ruta y colaboración

PinUp está pensado para ser un proyecto abierto y muy fácil de entender para quien quiera colaborar. Algunas ideas para próximas contribuciones:

- [ ] Traducciones adicionales (i18n) y selector de fuente tipográfica.
- [ ] Búsqueda rápida desde la bandeja del sistema o CLI (`pinup search`).
- [ ] Atajo global nativo vía portal XDG GlobalShortcuts / KGlobalAccel.
- [ ] Publicación oficial en Flathub para aparecer directamente en **KDE Discover**.

Lee [CONTRIBUTING.md](CONTRIBUTING.md) si quieres sumarte al desarrollo.

## Licencia

Distribuido bajo licencia **MIT**. Consulta [LICENSE](LICENSE) para más información.
