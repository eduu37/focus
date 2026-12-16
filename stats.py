"""Historial local de sesiones completadas y cálculo de estadísticas (stats.json)."""
import json
from datetime import date, datetime, timedelta
from pathlib import Path

from config import DATA_DIR, migrate_legacy

STATS_PATH = DATA_DIR / "stats.json"


def _parse_date(value):
    try:
        return datetime.strptime(str(value), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _clean_distraction_rules(value):
    """Normaliza el conteo de reglas que causaron distracciones: {regla: veces}."""
    if not isinstance(value, dict):
        return {}
    rules = {}
    for key, count in value.items():
        name = str(key or "").strip()[:80]
        if not name:
            continue
        try:
            number = int(count)
        except (TypeError, ValueError):
            continue
        if number > 0:
            rules[name] = min(number, 100000)
        if len(rules) >= 40:
            break
    return rules


def load_stats():
    migrate_legacy("stats.json")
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
                "distraction_rules": _clean_distraction_rules(item.get("distraction_rules")),
            }
        )
    data["sessions"] = sessions
    return data


def save_stats(data):
    try:
        STATS_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(STATS_PATH, "w", encoding="utf-8") as fh:
            json.dump({"sessions": data.get("sessions", [])}, fh, ensure_ascii=False, indent=2)
        return True
    except OSError:
        return False


def record_session(duration_minutes, distractions, when=None, distraction_rules=None):
    """Añade una sesión completada y guarda stats.json. Devuelve los datos actualizados."""
    when = when or datetime.now()
    data = load_stats()
    data["sessions"].append(
        {
            "date": when.date().isoformat(),
            "timestamp": when.isoformat(timespec="seconds"),
            "duration_minutes": round(max(0.0, float(duration_minutes)), 1),
            "distractions": max(0, int(distractions)),
            "distraction_rules": _clean_distraction_rules(distraction_rules),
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
    rule_counts = {}
    history = []
    for item in sessions:
        if not isinstance(item, dict):
            continue
        day = _parse_date(item.get("date"))
        if day is None:
            continue
        days.add(day)
        try:
            minutes = max(0.0, float(item.get("duration_minutes", 0)))
        except (TypeError, ValueError):
            minutes = 0.0
        try:
            distractions = max(0, int(item.get("distractions", 0)))
        except (TypeError, ValueError):
            distractions = 0
        by_day[day] = by_day.get(day, 0.0) + minutes
        if day == today:
            today_minutes += minutes
        distractions_total += distractions
        timestamp = str(item.get("timestamp", "") or "")
        for rule, count in _clean_distraction_rules(item.get("distraction_rules")).items():
            rule_counts[rule] = rule_counts.get(rule, 0) + count
        history.append(
            {
                "date": day.isoformat(),
                "timestamp": timestamp,
                "duration_minutes": round(minutes, 1),
                "distractions": distractions,
            }
        )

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

    top_distractions = [
        {"rule": rule, "count": count}
        for rule, count in sorted(rule_counts.items(), key=lambda pair: (-pair[1], pair[0].lower()))[:5]
    ]
    recent_sessions = sorted(
        reversed(history),
        key=lambda entry: (entry.get("timestamp") or entry.get("date") or ""),
        reverse=True,
    )[:6]

    return {
        "today_minutes": round(today_minutes, 1),
        "streak_days": streak,
        "distractions_avoided": distractions_total,
        "sessions": len(sessions),
        "week": week,
        "top_distractions": top_distractions,
        "recent_sessions": recent_sessions,
    }
