"""Historial local de sesiones completadas y cálculo de estadísticas (stats.json)."""
import json
from datetime import date, datetime, timedelta
from pathlib import Path

from config import APP_DIR

STATS_PATH = APP_DIR / "stats.json"


def _parse_date(value):
    try:
        return datetime.strptime(str(value), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def load_stats():
    data = {"sessions": []}
    try:
        with open(STATS_PATH, "r", encoding="utf-8") as fh:
            stored = json.load(fh)
    except (OSError, ValueError):
        return data
    if not isinstance(stored, dict) or not isinstance(stored.get("sessions"), list):
        return data
    sessions = []
    for item in stored["sessions"]:
        if not isinstance(item, dict):
            continue
        day = _parse_date(item.get("date"))
        if day is None:
            continue
        try:
            duration = max(0.0, float(item.get("duration_minutes", 0)))
            distractions = max(0, int(item.get("distractions", 0)))
        except (TypeError, ValueError):
            continue
        sessions.append(
            {
                "date": day.isoformat(),
                "timestamp": str(item.get("timestamp", "")),
                "duration_minutes": round(duration, 1),
                "distractions": distractions,
            }
        )
    data["sessions"] = sessions
    return data


def save_stats(data):
    try:
        with open(STATS_PATH, "w", encoding="utf-8") as fh:
            json.dump({"sessions": data.get("sessions", [])}, fh, ensure_ascii=False, indent=2)
        return True
    except OSError:
        return False


def record_session(duration_minutes, distractions, when=None):
    """Añade una sesión completada y guarda stats.json. Devuelve los datos actualizados."""
    when = when or datetime.now()
    data = load_stats()
    data["sessions"].append(
        {
            "date": when.date().isoformat(),
            "timestamp": when.isoformat(timespec="seconds"),
            "duration_minutes": round(max(0.0, float(duration_minutes)), 1),
            "distractions": max(0, int(distractions)),
        }
    )
    save_stats(data)
    return data


def compute_summary(data, today=None):
    """Calcula tiempo enfocado hoy, racha, distracciones evitadas y los últimos 7 días."""
    today = today or date.today()
    sessions = data.get("sessions", []) if isinstance(data, dict) else []
    today_minutes = 0.0
    distractions_total = 0
    days = set()
    by_day = {}
    for item in sessions:
        day = _parse_date(item.get("date"))
        if day is None:
            continue
        days.add(day)
        try:
            minutes = max(0.0, float(item.get("duration_minutes", 0)))
        except (TypeError, ValueError):
            minutes = 0.0
        by_day[day] = by_day.get(day, 0.0) + minutes
        if day == today:
            today_minutes += minutes
        try:
            distractions_total += int(item.get("distractions", 0))
        except (TypeError, ValueError):
            pass

    # La racha cuenta desde hoy; si hoy aún no hay sesiones, desde ayer.
    cursor = today if today in days else today - timedelta(days=1)
    streak = 0
    while cursor in days:
        streak += 1
        cursor -= timedelta(days=1)

    week = []
    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        week.append({"date": day.isoformat(), "minutes": round(by_day.get(day, 0.0), 1)})

    return {
        "today_minutes": round(today_minutes, 1),
        "streak_days": streak,
        "distractions_avoided": distractions_total,
        "sessions": len(sessions),
        "week": week,
    }
