"""Sonidos de la aplicación: WAV integrados en assets/sounds/ y reproducción con QSoundEffect.

Si un archivo no existe, se sintetiza al arrancar. El usuario puede reemplazar cualquier
WAV de assets/sounds/ por uno propio (se respeta el archivo existente).
"""
import math
import struct
import wave
from pathlib import Path

from PySide6.QtCore import QObject, QUrl
from PySide6.QtMultimedia import QSoundEffect

from config import DATA_DIR, migrate_legacy

SOUNDS_DIR = DATA_DIR / "assets" / "sounds"
SAMPLE_RATE = 44100

# notas: (frecuencia Hz, inicio s, duración s, amplitud)
SOUND_DEFS = {
    # Inicio de enfoque: tres notas suaves ascendentes.
    "focus_start": [(523.25, 0.0, 0.18, 0.3), (659.25, 0.14, 0.18, 0.28), (783.99, 0.28, 0.38, 0.28)],
    # Distracción: aviso doble, más seco.
    "distraction": [(587.33, 0.0, 0.14, 0.34), (466.16, 0.18, 0.14, 0.32), (466.16, 0.40, 0.2, 0.32)],
    # Aviso pre-descanso: dos notas suaves y breves.
    "pre_break": [(880.0, 0.0, 0.16, 0.24), (659.25, 0.17, 0.4, 0.22)],
    # Fin de descanso: arpegio ascendente y luminoso.
    "break_end": [(523.25, 0.0, 0.14, 0.3), (659.25, 0.12, 0.14, 0.3), (783.99, 0.24, 0.2, 0.3), (1046.5, 0.38, 0.46, 0.28)],
}
SOUND_NAMES = tuple(SOUND_DEFS)


def _synth(notes, path):
    total = max(start + dur for _freq, start, dur, _amp in notes) + 0.06
    frames = int(total * SAMPLE_RATE)
    samples = [0.0] * frames
    for freq, start, dur, amp in notes:
        if amp <= 0:
            continue
        i0 = int(start * SAMPLE_RATE)
        length = int(dur * SAMPLE_RATE)
        attack = max(1, int(0.008 * SAMPLE_RATE))
        release = max(1, int(min(0.09, dur * 0.5) * SAMPLE_RATE))
        for i in range(length):
            idx = i0 + i
            if idx >= frames:
                break
            t = i / SAMPLE_RATE
            env = 1.0
            if i < attack:
                env = i / attack
            if i > length - release:
                env = min(env, (length - i) / release)
            env *= math.exp(-2.6 * t / max(dur, 0.01))
            samples[idx] += amp * env * math.sin(2.0 * math.pi * freq * t)
    peak = max(1.0, max(abs(s) for s in samples))
    scale = 0.85 / peak
    pcm = b"".join(struct.pack("<h", int(max(-1.0, min(1.0, s * scale)) * 32767)) for s in samples)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm)


def ensure_sounds():
    """Crea la carpeta de sonidos en los datos del usuario y sintetiza los WAV que falten."""
    migrate_legacy("assets/sounds")
    SOUNDS_DIR.mkdir(parents=True, exist_ok=True)
    for name, notes in SOUND_DEFS.items():
        path = SOUNDS_DIR / f"{name}.wav"
        if not path.exists():
            _synth(notes, path)


class AudioManager(QObject):
    """Reproduce los avisos sonoros con volumen global y silencio."""

    def __init__(self, cfg=None, parent=None):
        super().__init__(parent)
        cfg = cfg or {}
        self._volume = max(0.0, min(1.0, float(cfg.get("volume", 0.7))))
        self._muted = bool(cfg.get("muted", False))
        self._effects = {}
        try:
            ensure_sounds()
        except OSError:
            pass
        for name in SOUND_NAMES:
            path = SOUNDS_DIR / f"{name}.wav"
            if not path.exists():
                continue
            try:
                effect = QSoundEffect(self)
                effect.setSource(QUrl.fromLocalFile(str(path)))
                effect.setLoopCount(1)
                self._effects[name] = effect
            except Exception:
                pass
        self._apply()

    @property
    def volume(self):
        return self._volume

    @property
    def muted(self):
        return self._muted

    def set_volume(self, value):
        self._volume = max(0.0, min(1.0, float(value)))
        self._apply()

    def set_muted(self, muted):
        self._muted = bool(muted)
        self._apply()

    def _apply(self):
        for effect in self._effects.values():
            try:
                effect.setVolume(self._volume)
                effect.setMuted(self._muted)
            except Exception:
                pass

    def play(self, name, force=False):
        """Reproduce un sonido. Con force=True suena aunque esté silenciado (pruebas)."""
        if self._muted and not force:
            return
        effect = self._effects.get(name)
        if effect is None:
            return
        try:
            if effect.isPlaying():
                effect.stop()
            effect.play()
        except Exception:
            pass
