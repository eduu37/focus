# Focus

Temporizador de enfoque para Windows, con una cápsula flotante siempre visible, bloqueo de sitios y programas, descansos a pantalla completa y estadísticas locales.

![Panel de Focus](docs/assets/widget.png)

## Qué hace

- **Cápsula flotante**: el tiempo y tu objetivo quedan encima de tus ventanas. La cápsula se ajusta al largo del texto.
- **Focus Guard**: detecta sitios y programas que te distraen. Puede cerrar o cambiar la pestaña, o minimizar o cerrar la aplicación.
- **Perfiles de sesión**: guarda tus tiempos, reglas y acciones. Incluye Estudio Profundo, Trabajo Normal y Libre.
- **Modo Compromiso**: mientras enfocas, evita salir de la app y bloquea ventanas de navegación privada.
- **Bloqueo de pausa**: durante una sesión de enfoque, para pausar o reiniciar hay que mantener presionado el botón 2 segundos. También impide pausar desde el atajo o la bandeja y salir de la app. Se puede activar o desactivar en Guard.
- **Descansos a pantalla completa**: cubren todos tus monitores. Hay un desbloqueo de emergencia que pide mantener presionado 5 segundos.
- **Atajos globales**: `Ctrl+Alt+S` inicia o pausa, `Ctrl+Alt+P` cambia entre cápsula y panel.
- **Estadísticas**: enfoque de hoy, racha, distracciones evitadas, meta diaria con progreso, gráfico de los últimos 7 días, historial de sesiones y las distracciones más frecuentes. Todo queda en tu equipo.
- **Ajustes**: color de acento (6 opciones), fondo (Negro o Pastel), idioma (Español / English) y meta diaria de enfoque.

## Descargar

Ve a **Releases** en GitHub y descarga `Focus.exe` (o `Focus-windows.zip`). Ábrelo y ya está: no necesita instalación ni cuenta.

Windows puede mostrar un aviso de SmartScreen porque el archivo no está firmado. Elige **Más información → Ejecutar de todas formas**.

Al ejecutarse, Focus guarda sus datos (`config.json`, `stats.json`, `url_cache.json`, sonidos e iconos) en `%APPDATA%\Focus`. Así no deja archivos sueltos junto al `.exe`. La primera vez, mueve allí los archivos antiguos si estaban junto a la app.

## Ejecutar desde el código

Requisitos: Windows 10 u 11 y Python 3.10 o más nuevo.

```bash
pip install -r requirements.txt
python main.py
```

## Compilar el ejecutable

```bash
pip install -r requirements.txt pyinstaller
python build.py
```

El script crea:

- `dist/Focus.exe`
- `dist/Focus-windows.zip` (para subirlo como archivo de un Release)

## Versiones y aviso de actualización

La versión actual está en `updater.py` (`APP_VERSION`). Al arrancar, y luego cada 6 horas, la app consulta el último Release del repositorio de GitHub. Si la etiqueta es más nueva que la versión instalada, muestra un aviso en el panel con un botón **Descargar** y un aviso en la bandeja del sistema. Con la **✕** se oculta el aviso de esa versión.

Para publicar una versión nueva:

1. Cambia `APP_VERSION` en `updater.py` (por ejemplo, a `"1.4.0"`).
2. Sube los cambios y crea una etiqueta: `git tag v1.4.0 && git push --tags`.
3. El flujo **Actions → Release Focus** compila el `.exe` y crea el Release con el nombre `v1.4.0`.

Los usuarios con una versión anterior verán el aviso automáticamente. También funciona si el Release se crea a mano, siempre que la etiqueta sea mayor que `APP_VERSION`.

## Publicar en GitHub

1. Crea un repositorio y sube el proyecto (`main.py`, `ui.py`, `docs/`, `build.py`, `requirements.txt`, etc.). El archivo `.gitignore` deja fuera tus datos personales (`config.json`, `stats.json`, `url_cache.json`).
2. En **Settings → Pages**, elige la rama `main` y la carpeta `/docs`. La página de presentación queda publicada y detecta el repositorio automáticamente.
3. En **Releases**, crea una versión nueva y adjunta `dist/Focus.exe` y `dist/Focus-windows.zip`. El botón de descarga de la página apuntará a esos archivos.

También puedes usar el flujo **Actions → Release Focus** al subir una etiqueta (`git tag v1.0.0 && git push --tags`): compila el `.exe` y crea el Release por ti.

## Licencia

Este proyecto usa la licencia [MIT](LICENSE). Puedes usar, copiar, modificar y compartir el código libremente, siempre que conserves el aviso de derechos de autor.

## Estructura

| Archivo | Para qué sirve |
| --- | --- |
| `main.py` | Arranque y control de la app (temporizador, foco, avisos). |
| `ui.py` | Interfaz oscura: panel, cápsula y diálogos. |
| `guard.py` | Focus Guard: ventanas, pestañas, historial y reglas. |
| `lock_screen.py` | Pantalla de descanso en todos los monitores. |
| `hotkeys.py` | Atajos globales de teclado. |
| `config.py` | Ajustes y perfiles en `config.json`. |
| `stats.py` | Estadísticas en `stats.json`. |
| `i18n.py` | Traducciones de la interfaz (Español / English). |
| `theme.py` | Paletas de color de acento y fondos (Negro / Pastel). |
| `audio.py` | Sonidos de la app. |
| `favicons.py` | Iconos de los sitios. |
| `updater.py` | Versión actual y aviso de actualizaciones. |
| `docs/` | Página de presentación para GitHub Pages. |
| `build.py` | Compila el ejecutable y el zip. |
| `LICENSE` | Licencia MIT del proyecto. |
