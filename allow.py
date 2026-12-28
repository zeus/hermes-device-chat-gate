"""Список чатов (session id), которым разрешён доступ к компьютеру пользователя.

Плагин device-chat-gate ограничивает device="user" (консоль, файлы и computer use
на машине с Hermes Desktop) отдельными чатами. Файл состояния лежит в
<HERMES_HOME>/user-device-chats.json:

    {"version": 1, "sessions": {"local-...": {"added_at": 1767000000}}}

Нет файла или пустой "sessions" — доступ выключен во всех чатах (default OFF).
Файл пишут REST API плагина (dashboard/plugin_api.py), slash-команда
/devallow и CLI этого модуля; читают гейт маршрута и хук pre_tool_call
(__init__.py). Запись идёт под файловой блокировкой (fcntl.flock на
user-device-chats.json.lock) и атомарна (временный файл + os.replace), поэтому
параллельные переключения из API, gateway и CLI не теряют правки друг друга.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

FILE_NAME = "user-device-chats.json"

try:  # POSIX (Linux/macOS) — основной случай; на Windows блокировка не ведётся
    import fcntl
except ImportError:  # pragma: no cover - платформа без fcntl
    fcntl = None  # type: ignore[assignment]


def allow_file() -> Path:
    """Путь к файлу allowlist: <HERMES_HOME>/user-device-chats.json.

    HERMES_HOME берётся из места плагина (<home>/plugins/device-chat-gate/allow.py):
    так путь не зависит от ambient-окружения вызывающего потока (при
    многопрофильном gateway env-scope может отсутствовать).
    """
    here = Path(__file__).absolute()
    if len(here.parents) >= 3 and here.parents[1].name == "plugins":
        return here.parents[2] / FILE_NAME
    try:
        from hermes_constants import get_hermes_home

        return Path(get_hermes_home()) / FILE_NAME
    except Exception:
        return (
            Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes") / FILE_NAME
        )


@contextmanager
def _exclusive_lock() -> Iterator[None]:
    """Эксклюзивная блокировка на время read-modify-write allowlist (POSIX)."""
    if fcntl is None:
        yield
        return
    lock_path = allow_file().with_name(FILE_NAME + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _read_sessions(path: Path) -> dict[str, dict[str, Any]]:
    """Читает allowlist; при любой ошибке возвращает пустой словарь (fail closed)."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    sessions = raw.get("sessions") if isinstance(raw, dict) else None
    if isinstance(sessions, list):
        return {str(item): {} for item in sessions if isinstance(item, str) and item}
    if isinstance(sessions, dict):
        return {
            key: value if isinstance(value, dict) else {}
            for key, value in sessions.items()
            if isinstance(key, str) and key
        }
    return {}


# Кэш (key, ids) одной записью: обновление атомарно относительно других потоков.
_CACHE: tuple[Any, frozenset[str]] | None = None


def session_ids() -> frozenset[str]:
    """Множество session id, которым доступ разрешён (с кэшем по файлу)."""
    global _CACHE
    path = allow_file()
    try:
        stat = path.stat()
    except OSError:
        return frozenset()
    key = (str(path), stat.st_mtime_ns, stat.st_size, stat.st_ino)
    cached = _CACHE
    if cached is not None and cached[0] == key:
        return cached[1]
    ids = frozenset(_read_sessions(path))
    _CACHE = (key, ids)
    return ids


def load() -> dict[str, dict[str, Any]]:
    """Все разрешённые чаты с метаданными (без кэша — для API и списка)."""
    return _read_sessions(allow_file())


def is_allowed(session_id: Any) -> bool:
    """True, когда session_id есть в allowlist. Пустой id — всегда False."""
    return bool(session_id) and str(session_id) in session_ids()


def save(sessions: dict[str, dict[str, Any]]) -> None:
    """Атомарно записывает allowlist (mkdir -p, временный файл, os.replace)."""
    global _CACHE
    path = allow_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": 1, "sessions": sessions}
    fd, tmp = tempfile.mkstemp(prefix=".user-device-chats.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(tmp, path)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    _CACHE = None


def set_allowed(session_id: str, allowed: bool) -> bool:
    """Включает или выключает чат и возвращает новое состояние (False при пустом id)."""
    sid = (session_id or "").strip()
    if not sid:
        return False
    with _exclusive_lock():
        sessions = _read_sessions(allow_file())
        if allowed:
            record = sessions.get(sid) or {}
            record.setdefault("added_at", int(time.time()))
            sessions[sid] = record
        else:
            sessions.pop(sid, None)
        save(sessions)
    return allowed


def _main(argv: list[str]) -> int:
    """CLI: allow.py list | allow <session_id> | deny <session_id>."""
    if not argv or argv[0] in {"list", "ls"}:
        for sid in sorted(session_ids()):
            print(sid)
        return 0
    if argv[0] in {"allow", "on"} and len(argv) > 1:
        set_allowed(argv[1], True)
        print(f"allowed: {argv[1]}")
        return 0
    if argv[0] in {"deny", "off", "remove"} and len(argv) > 1:
        set_allowed(argv[1], False)
        print(f"denied: {argv[1]}")
        return 0
    print(
        "usage: allow.py list | allow <session_id> | deny <session_id>", file=sys.stderr
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
