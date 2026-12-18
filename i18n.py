"""Traducciones de Focus: español (base) e inglés.

Las claves son el texto original en español. Si falta una traducción, se muestra el texto base.
"""
LANG = "es"
LANGUAGES = ("es", "en")

EN = {
    # Pestañas y cabecera
    "Enfoque": "Focus",
    "Guard": "Guard",
    "Tiempos": "Times",
    "Stats": "Stats",
    "Ajustes": "Settings",
    "Perfil de sesión (se guarda automáticamente)": "Session profile (saved automatically)",
    "Opciones de perfil": "Profile options",
    "Vista compacta (píldora)": "Compact view (pill)",
    "Salir de la aplicación": "Quit the application",
    "Objetivo: ej. Terminar guía de estudio": "Goal: e.g. Finish study guide",
    "Objetivo actual del bloque de enfoque": "Current goal for the focus block",
    "Nueva versión disponible": "New version available",
    "Descargar": "Download",
    "Abrir la página de descarga de la nueva versión": "Open the download page for the new version",
    "No avisar de esta versión": "Don't notify about this version",
    "Perfil: {name} (se guarda automáticamente)": "Profile: {name} (saved automatically)",
    # Temporizador
    "ENFOQUE": "FOCUS",
    "DESCANSO": "BREAK",
    "Descanso": "Break",
    "Descanso en {time}": "Break in {time}",
    "Posponer el descanso 5 minutos": "Postpone the break by 5 minutes",
    "Iniciar": "Start",
    "Reiniciar": "Restart",
    "Pausar": "Pause",
    "Reanudar": "Resume",
    # Guard
    "Modo de operación": "Operation mode",
    "Lista Negra (Normal)": "Blocklist (Normal)",
    "Lista Blanca (Estricta)": "Allowlist (Strict)",
    "Bloquea solo lo que añadas a las listas": "Blocks only what you add to the lists",
    "Bloquea todo salvo lo añadido a Permitidos": "Blocks everything except what you add to Allowed",
    "Modo Compromiso": "Commitment Mode",
    "Durante el enfoque: mantén presionado 2 s para pausar o reiniciar, bloquea ventanas privadas y no permite salir de la app": "During focus: hold 2 s to pause or restart, blocks private windows and disables quitting the app",
    "Mantén presionado 2 s para pausar": "Hold for 2 s to pause",
    "Mantén presionado 2 s para reiniciar": "Hold for 2 s to restart",
    "Enfoque bloqueado: mantén presionado el botón para pausar": "Focus locked: hold the button to pause",
    "Enfoque bloqueado: mantén presionado Reiniciar": "Focus locked: hold Restart",
    "Enfoque bloqueado: no puedes salir mientras el enfoque esté activo": "Focus locked: you can't quit while focus is active",
    "Acción en pestañas bloqueadas": "Action on blocked tabs",
    "Cerrar pestaña": "Close tab",
    "Cambiar pestaña": "Switch tab",
    "Solo advertir": "Warn only",
    "Acción en programas bloqueados": "Action on blocked apps",
    "Minimizar": "Minimize",
    "Cerrar app": "Close app",
    "Reglas activas ({count}) {arrow}": "Active rules ({count}) {arrow}",
    "Mostrar u ocultar las reglas activas": "Show or hide active rules",
    "Presets": "Presets",
    "Añadir reglas rápidas a la Lista Negra": "Add quick rules to the Blocklist",
    "Sitio, ruta o programa.exe": "Site, path or app.exe",
    "Sitio, ruta o programa.exe a permitir": "Site, path or app.exe to allow",
    "Los presets solo se aplican a la Lista Negra": "Presets only apply to the Blocklist",
    "Añadir regla": "Add rule",
    "Programas abiertos": "Open apps",
    "Pestañas del navegador": "Browser tabs",
    "Pulsa Actualizar para escanear.": "Press Refresh to scan.",
    "Mostrar u ocultar esta lista": "Show or hide this list",
    "Actualizar": "Refresh",
    "Buscando…": "Searching…",
    "Sin reglas activas.": "No active rules.",
    "Eliminar regla": "Remove rule",
    "Más opciones": "More options",
    "{entry} agregado": "{entry} added",
    "Permitir": "Allow",
    "Bloquear": "Block",
    "{action} dominio (la flecha permite ruta exacta o título)": "{action} domain (arrow allows exact path or title)",
    "{action} título": "{action} title",
    "+ Ruta exacta": "+ Exact path",
    "+ Título": "+ Title",
    "Sin opciones": "No options",
    "Permitido": "Allowed",
    "Bloqueado": "Blocked",
    "+ Permitir": "+ Allow",
    "+ Bloquear": "+ Block",
    "No hay programas abiertos.": "No open apps.",
    "No hay pestañas de navegador abiertas.": "No open browser tabs.",
    "Sin URL": "No URL",
    " · sin URL": " · no URL",
    "Redes Sociales": "Social Media",
    "Shorts/Reels": "Shorts/Reels",
    "Streaming/Videos": "Streaming/Video",
    # Tiempos
    "Duración de enfoque": "Focus length",
    "Descanso corto": "Short break",
    "Descanso largo": "Long break",
    "Descanso largo cada": "Long break every",
    "ciclos": "cycles",
    "Aviso previo al bloqueo": "Warning before lock",
    "Gracia de Focus Guard": "Focus Guard grace",
    "Enfoque {focus} min · Descanso corto {short} min · Descanso largo {long} min": "Focus {focus} min · Short break {short} min · Long break {long} min",
    "Audio y píldora": "Audio and pill",
    "Volumen": "Volume",
    "Opacidad de la píldora": "Pill opacity",
    # Stats
    "Enfoque hoy": "Focus today",
    "Racha": "Streak",
    "Distracciones": "Distractions",
    "Últimos 7 días": "Last 7 days",
    "Total: {value}": "Total: {value}",
    "1 día": "1 day",
    "{days} días": "{days} days",
    "Meta diaria": "Daily goal",
    "Meta cumplida ✓": "Goal reached ✓",
    "Distracciones frecuentes": "Frequent distractions",
    "Historial de sesiones": "Session history",
    "No hay distracciones registradas.": "No distractions recorded yet.",
    "No hay sesiones todavía.": "No sessions yet.",
    "Se guarda al completar cada sesión de enfoque.": "Saved when you complete each focus session.",
    "{n} distracción": "{n} distraction",
    "{n} distracciones": "{n} distractions",
    # Ajustes
    "Apariencia": "Appearance",
    "Color de acento": "Accent color",
    "Fondo": "Background",
    "Negro": "Black",
    "Pastel": "Pastel",
    "Idioma": "Language",
    "Idioma guardado. Reinicia Focus para aplicarlo.": "Language saved. Restart Focus to apply it.",
    "Meta diaria de enfoque": "Daily focus goal",
    "Atajos globales": "Global shortcuts",
    "Iniciar / Pausar": "Start / Pause",
    "Vista píldora": "Pill view",
    "Presiona el atajo…": "Press shortcut…",
    "Pulsa un atajo y presiona la combinación nueva. Esc cancela.": "Click a shortcut and press the new combination. Esc cancels.",
    "Ese atajo ya está en uso": "That shortcut is already in use",
    "No se pudo usar ese atajo": "Could not use that shortcut",
    "Atajo guardado: {combo}": "Shortcut saved: {combo}",
    "Azul": "Blue",
    "Violeta": "Purple",
    "Verde": "Green",
    "Rosa": "Pink",
    "Ámbar": "Amber",
    "Cian": "Cyan",
    "Versión {version}": "Version {version}",
    # Perfiles y diálogos
    "Personalizado": "Custom",
    "Estudio Profundo": "Deep Study",
    "Trabajo Normal": "Regular Work",
    "Libre": "Free",
    "Cerrar": "Close",
    "Cancelar": "Cancel",
    "Aceptar": "OK",
    "Nuevo perfil…": "New profile…",
    "Renombrar…": "Rename…",
    "Eliminar": "Delete",
    "Nuevo perfil": "New profile",
    "Nombre del perfil:": "Profile name:",
    "Renombrar perfil": "Rename profile",
    "Nuevo nombre:": "New name:",
    "Eliminar perfil": "Delete profile",
    "Ya existe un perfil con ese nombre.": "A profile with that name already exists.",
    "Debe quedar al menos un perfil.": "At least one profile must remain.",
    "¿Eliminar el perfil '{name}'?": "Delete profile '{name}'?",
    # Estados, píldora y avisos
    "Activar sonido": "Turn sound on",
    "Silenciar": "Mute",
    "Distracción detectada": "Distraction detected",
    "Pre-descanso": "Pre-break",
    "En pausa": "Paused",
    "Listo": "Ready",
    "Opacidad {percent}% · usa la rueda del ratón para ajustarla": "Opacity {percent}% · use the mouse wheel to adjust it",
    "Objetivo: {goal}\n{rest}": "Goal: {goal}\n{rest}",
    "Nueva versión {tag} disponible": "New version {tag} available",
    # Bandeja del sistema
    "Ocultar widget": "Hide widget",
    "Mostrar widget": "Show widget",
    "Perfil": "Profile",
    "Salir": "Quit",
    "Salir (bloqueado)": "Quit (locked)",
    # Alertas de Focus Guard
    "Ventana privada bloqueada.": "Private window blocked.",
    "Programa no permitido: {rule}.": "App not allowed: {rule}.",
    "Programa bloqueado: {rule}.": "App blocked: {rule}.",
    "Pestaña no permitida.": "Tab not allowed.",
    "Pestaña distraída detectada.": "Distracting tab detected.",
    "Cerrando": "Closing",
    "Minimizando": "Minimizing",
    "Cambiando": "Switching",
    "{prefix} {verb} en {seconds}s…": "{prefix} {verb} in {seconds}s…",
    "{prefix} {rule}. Solo advertencia.": "{prefix} {rule}. Warning only.",
    "Nueva versión {version} disponible. Abre Focus para descargarla.": "New version {version} available. Open Focus to download it.",
    # Pantalla de bloqueo
    "Descanso en curso": "Break in progress",
    "Tiempo restante para volver al enfoque": "Time left until you return to focus",
    "Desbloqueo de emergencia": "Emergency unlock",
    "Mantén presionado… {elapsed} / 5.0 s": "Hold… {elapsed} / 5.0 s",
    "Mira a lo lejos durante 20 segundos para relajar la vista.": "Look into the distance for 20 seconds to relax your eyes.",
    "Estira los brazos por encima de la cabeza y respira profundo.": "Stretch your arms above your head and breathe deeply.",
    "Inclina la cabeza hacia un lado y luego hacia el otro, despacio.": "Tilt your head slowly to one side, then the other.",
    "Ponte de pie y estira la espalda durante unos segundos.": "Stand up and stretch your back for a few seconds.",
    "Parpadea varias veces y deja que los ojos descansen de la pantalla.": "Blink a few times and let your eyes rest from the screen.",
    "Lleva los hombros hacia atrás y suéltalos con calma.": "Roll your shoulders back and relax them.",
    "Camina un poco y vuelve a sentarte con la espalda recta.": "Walk a little and sit back down with a straight back.",
    "Gira la cabeza despacio hacia ambos lados para soltar el cuello.": "Turn your head slowly from side to side to relax your neck.",
    "Junta las manos detrás de la espalda y abre el pecho.": "Clasp your hands behind your back and open your chest.",
    "Bebe un poco de agua y estira las manos y los dedos.": "Drink some water and stretch your hands and fingers.",
}

# Días abreviados del gráfico semanal (español -> inglés)
_WEEKDAY_LABELS_ES = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")
_WEEKDAY_LABELS_EN = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def set_language(lang):
    global LANG
    LANG = lang if lang in LANGUAGES else "es"


def get_language():
    return LANG


def tr(text, **kwargs):
    text = str(text)
    if LANG == "en":
        text = EN.get(text, text)
    if kwargs:
        try:
            text = text.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            pass
    return text


def weekday_label(index):
    if LANG == "en":
        return _WEEKDAY_LABELS_EN[index % 7]
    return _WEEKDAY_LABELS_ES[index % 7]
