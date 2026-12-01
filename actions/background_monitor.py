"""
BackgroundMonitor — user-configured topic watching.
Checks DDG news once per day per topic; alerts JARVIS when a new headline appears.
No crypto, no finance, no uninvited tracking.
"""
import hashlib
import re
from datetime import datetime

from core import failures
from core.undo import push_undo


# ── Blocked categories (never monitor regardless of what user says) ────────────

_BLOCKED = {
    # Brand / asset names — spelled the same in every language
    "bitcoin", "ethereum", "dogecoin", "solana", "binance",
    "nft", "blockchain", "defi", "altcoin", "memecoin", "coin", "token",
    # spellings of the "crypto" root across different languages
    "crypto", "kripto", "cripto", "krypto", "крипто", "仮想通貨", "暗号資産",
    "cryptocurrency",
}

def _is_blocked(topic: str) -> bool:
    t = topic.lower()
    return any(word in t for word in _BLOCKED)


# ── Slug / hash helpers ────────────────────────────────────────────────────────

def _slug(topic: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", topic.lower().strip())[:40].strip("_")

def _title_hash(title: str) -> str:
    return hashlib.md5(title.encode("utf-8", errors="ignore")).hexdigest()[:12]


# ── Memory I/O ─────────────────────────────────────────────────────────────────

def _load() -> dict:
    from memory.memory_manager import load_memory
    data = load_memory().get("monitors", {})
    return data if isinstance(data, dict) else {}

def _save(monitors: dict) -> None:
    # One writer for the store: atomic, under the same lock as every other memory write.
    from memory.memory_manager import set_top_level
    set_top_level("monitors", monitors)


# ── Public API ─────────────────────────────────────────────────────────────────

def add_monitor(topic: str) -> str:
    """Start watching a topic: store it with the date and empty check fields. Refuses an empty topic,
    crypto and financial topics, and one that is already watched. A failure to save is reported and
    nothing is watched.
    """
    topic = topic.strip()
    if not topic:
        return "Please specify a topic to monitor."
    if _is_blocked(topic):
        return "I don't monitor crypto or financial topics."
    monitors = _load()
    slug = _slug(topic)
    if slug in monitors:
        return f"Already monitoring: {monitors[slug]['topic']}"
    monitors[slug] = {
        "topic":      topic,
        "added":      datetime.now().strftime("%Y-%m-%d"),
        "last_check": "",
        "last_hash":  "",
    }
    try:
        _save(monitors)
    except OSError as error:
        return f"I could not save that, so I am not monitoring {topic}: {error}"

    def _undo_add() -> str:
        current = _load()
        if slug not in current:
            return f"'{topic}' is no longer monitored."
        current.pop(slug)
        _save(current)
        return f"Stopped monitoring: {topic}."

    push_undo(f"monitor '{topic}'", _undo_add)
    print(f"[Monitor] ➕ Added: {topic}")
    return f"Now monitoring: {topic}"


def _register_restore_monitor(key: str, removed_entry: dict, label: str) -> None:
    def _undo_remove() -> str:
        current = _load()
        current[key] = dict(removed_entry)
        _save(current)
        return f"Restored monitoring: {label}."

    push_undo(f"stop monitoring '{label}'", _undo_remove)


def remove_monitor(topic: str) -> str:
    """Stop watching a topic: by its exact name first, then by a partial match. A failure to save is
    reported and the topic stays.
    """
    topic = topic.strip().lower()
    monitors = _load()
    # exact slug match first
    slug = _slug(topic)
    if slug in monitors:
        removed_entry = dict(monitors.pop(slug))
        label = removed_entry["topic"]
        try:
            _save(monitors)
        except OSError as error:
            return f"I could not save that, so I have not stopped monitoring {label}: {error}"
        _register_restore_monitor(slug, removed_entry, label)
        return f"Stopped monitoring: {label}"
    # partial match fallback
    for key, val in list(monitors.items()):
        if topic in val.get("topic", "").lower():
            removed_entry = dict(monitors.pop(key))
            label = removed_entry["topic"]
            try:
                _save(monitors)
            except OSError as error:
                return (f"I could not save that, so I have not stopped monitoring "
                        f"{label}: {error}")
            _register_restore_monitor(key, removed_entry, label)
            return f"Stopped monitoring: {label}"
    return f"Not found in monitored topics: {topic}"


def list_monitors() -> list[str]:
    return [v.get("topic", k) for k, v in _load().items()]


def check_all() -> list[str]:
    """
    Run all pending topic checks (once per day per topic).
    Returns a list of [MONITOR_ALERT] strings — empty if nothing new.
    """
    from actions.web_search import _ddg_news

    monitors = _load()
    if not monitors:
        return []

    today   = datetime.now().strftime("%Y-%m-%d")
    alerts  = []
    changed = False

    for slug, data in monitors.items():
        if data.get("last_check") == today:
            continue                     # already checked today

        topic = data.get("topic", slug)
        try:
            results = _ddg_news(topic, max_results=5)
            if not results:
                monitors[slug]["last_check"] = today
                changed = True
                continue

            top   = results[0]
            title = top.get("title", "").strip()
            if not title:
                continue

            h = _title_hash(title)
            monitors[slug]["last_check"] = today
            changed = True

            if h == data.get("last_hash"):
                continue                 # same headline as last check — no alert

            monitors[slug]["last_hash"] = h

            snippet = top.get("snippet", "")[:150]
            source  = top.get("source", "")
            parts   = [f"[MONITOR_ALERT] {topic}", f"Headline: {title}"]
            if snippet:
                parts.append(snippet)
            if source:
                parts.append(f"Source: {source}")
            alerts.append("\n".join(parts))
            print(f"[Monitor] 🔔 New headline for '{topic}': {title[:60]}")

        except Exception as e:
            print(f"[Monitor] ⚠️ Check failed for '{topic}': {e}")

    if changed:
        try:
            _save(monitors)
        except OSError as error:
            # The alerts already found are still worth giving; the write was recorded.
            failures.note("monitor.save_state", error)

    return alerts
