"""device-chat-gate — доступ к компьютеру пользователя только в выбранных чатах.

Плагин сужает действие настройки Hermes Desktop «Выполнение на этом компьютере»
до отдельных чатов. Сама настройка Desktop остаётся на уровне агента (профиля),
поэтому плагин:
- оборачивает gateway.user_device_bridge._allows_user_device: сессия, которой нет
  в allowlist, не получает маршрут устройства — в неразрешённых чатах компьютер
  не появляется ни в системном промпте, ни в параметрах инструментов;
- хук pre_tool_call страхует от гонки: блокирует device="user" вне allowlist;
- slash-команда /devallow on|off|list управляет allowlist текущего чата.

Хранилище allowlist — <HERMES_HOME>/user-device-chats.json (см. allow.py),
по умолчанию пустое: доступ выключен во всех чатах. Управление из интерфейса:
кнопка в композере и команда ⌘K (desktop/plugin.js -> dashboard/plugin_api.py).
"""

from __future__ import annotations

import importlib.util
import logging
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

logger = logging.getLogger(__name__)

_HERE = Path(__file__).resolve().parent
_ALLOW_MODULE = "device_chat_gate_allow"
_PLUGIN_NAME = "device-chat-gate"
_sessions_service: Any = None
_config_cache: tuple[Any, bool] | None = None
_BLOCK_MESSAGE = (
    'Доступ к компьютеру (device="user") в этом чате выключен: он разрешён только '
    "в отмеченных чатах. Включите его кнопкой «Компьютер» в композере, командой "
    "«Компьютер для этого чата» в ⌘K или /devallow on, либо работайте через "
    'device="agent".'
)


def register(ctx: Any) -> None:
    """Подключает плагин: гейт маршрута устройства, страхующий хук и /devallow."""
    global _sessions_service
    _sessions_service = getattr(ctx, "sessions", None)
    ctx.register_hook("pre_tool_call", _on_pre_tool_call)
    installed = _install_route_gate()
    on_unload = getattr(ctx, "on_unload", None)
    if callable(on_unload):
        on_unload(_uninstall_route_gate)
    ctx.register_command(
        "devallow",
        handler=_command,
        description=(
            'Разрешить/запретить доступ к компьютеру в этом чате (device="user")'
        ),
        args_hint="on|off|list",
    )
    logger.info("device-chat-gate: registered (route gate installed: %s)", installed)


def _install_route_gate() -> bool:
    """Оборачивает gateway.user_device_bridge._allows_user_device проверкой allowlist.

    Меняется только сессия, прошедшая исходную проверку (local-источник), и только
    если её session_id (или id её компрессионной линии) есть в
    user-device-chats.json. Повторный вызов после перезагрузки плагинов не
    переоборачивает функцию (метка _device_chat_gate), а on_unload возвращает
    исходную функцию при выключении плагина.
    """
    try:
        from gateway import user_device_bridge as bridge
    except Exception:
        return False  # не gateway-процесс — хук pre_tool_call останется как страховка
    original = getattr(bridge, "_allows_user_device", None)
    if original is None:
        return False
    if getattr(original, "_device_chat_gate", False):
        return True

    def _allows(authority: Any, session_id: str) -> bool:
        if not original(authority, session_id):
            return False
        if not _plugin_enabled():
            return True  # плагин выключен: гейт прозрачен (даже если обёртка осталась)
        return _session_allowed(session_id, authority)

    _allows._device_chat_gate = True  # type: ignore[attr-defined]
    _allows._device_chat_gate_original = original  # type: ignore[attr-defined]
    bridge._allows_user_device = _allows
    return True


def _uninstall_route_gate() -> None:
    """Возвращает исходную _allows_user_device при выключении/выгрузке плагина."""
    try:
        from gateway import user_device_bridge as bridge
    except Exception:
        return
    current = getattr(bridge, "_allows_user_device", None)
    original = getattr(current, "_device_chat_gate_original", None)
    if getattr(current, "_device_chat_gate", False) and original is not None:
        bridge._allows_user_device = original
        logger.info("device-chat-gate: route gate removed (plugin unloaded)")


_DEVICE_TOOL_NAMES = frozenset(
    {"terminal", "read_file", "write_file", "patch", "search_files", "computer_use"}
)


def _on_pre_tool_call(
    tool_name: str = "", args: Any = None, session_id: str = "", **_: Any
) -> dict[str, str] | None:
    """Хук pre_tool_call: блокирует device="user" в чатах вне allowlist."""
    if tool_name not in _DEVICE_TOOL_NAMES or not isinstance(args, dict):
        return None
    if args.get("device") != "user":
        return None
    if not _plugin_enabled():
        return None
    if _session_allowed(session_id):
        return None
    logger.info(
        "device-chat-gate: blocked %s device=user in session %s", tool_name, session_id
    )
    return {"action": "block", "message": _BLOCK_MESSAGE}


def _command(raw_args: str, session_id: str = "", **_: Any) -> str:
    """Slash-команда /devallow: on | off | list — управляет allowlist текущего чата."""
    allow = _allow_module()
    sid = _session_key(session_id)
    argv = raw_args.strip().split()
    verb = argv[0].lower() if argv else ""
    if verb in {"on", "allow", "вкл"}:
        if not sid:
            return "Не удалось определить session_id этого чата."
        allow.set_allowed(sid, True)
        return f"Доступ к компьютеру для этого чата включён ({sid})."
    if verb in {"off", "deny", "выкл"}:
        if not sid:
            return "Не удалось определить session_id этого чата."
        allow.set_allowed(sid, False)
        return f"Доступ к компьютеру для этого чата выключен ({sid})."
    if verb in {"list", "ls", ""}:
        ids = allow.session_ids()
        if not ids:
            return "Разрешённых чатов нет: доступ к компьютеру выключен везде."
        state = "включён" if _session_allowed(sid) else "выключен"
        return f"Разрешённых чатов: {len(ids)}. В этом чате доступ {state}."
    return "Использование: /devallow on | off | list"


def _plugin_enabled() -> bool:
    """Включён ли плагин сейчас (config.yaml → plugins.enabled), кэш по mtime файла.

    Страховка на случай, если выключение плагина не сняло обёртку
    _allows_user_device в процессе: без записи в plugins.enabled гейт
    прозрачен (исходная проверка уже пройдена). Нет config.yaml/ошибка
    разбора — считаем включённым.
    """
    global _config_cache
    config = _HERE.parents[1] / "config.yaml"
    try:
        stat = config.stat()
    except OSError:
        return True
    key = (stat.st_mtime_ns, stat.st_size)
    cached = _config_cache
    if cached is not None and cached[0] == key:
        return cached[1]
    enabled = True
    try:
        import yaml

        data = (
            yaml.safe_load(config.read_text(encoding="utf-8", errors="replace")) or {}
        )
        plugins = data.get("plugins") if isinstance(data, dict) else None
        names = plugins.get("enabled") if isinstance(plugins, dict) else None
        enabled = isinstance(names, list) and _PLUGIN_NAME in [
            str(item) for item in names
        ]
    except Exception:
        enabled = True
    _config_cache = (key, enabled)
    return enabled


def _session_allowed(session_id: Any, authority: Any = None) -> bool:
    """Разрешён ли чат: прямой session_id или любой id его компрессионной линии.

    При автосжатии gateway ротирует session_id (старый остаётся в allowlist,
    новый — нет); линия компрессии (ctx.sessions.lineage / logical_owner)
    сохраняет доступ к тому же разговору.
    """
    ids = _allow_module().session_ids()
    sid = _session_key(session_id)
    if not ids or not sid:
        return False
    if sid in ids:
        return True
    candidates = set(_lineage_ids(sid))
    owner = getattr(authority, "logical_owner", None) if authority is not None else None
    if callable(owner):
        try:
            candidates.add(_session_key(owner(sid)))
        except Exception:
            pass
    return any(item in ids for item in candidates)


def _lineage_ids(session_id: str) -> list[str]:
    """Id компрессионной линии чата (включая сам session_id), если сервис доступен."""
    lineage = getattr(_sessions_service, "lineage", None)
    if not session_id or not callable(lineage):
        return []
    try:
        return [str(item) for item in lineage(session_id) if item]
    except Exception:
        return []


def _allow_module() -> ModuleType:
    """Загружает соседний allow.py (хранилище allowlist) один раз на процесс."""
    module = sys.modules.get(_ALLOW_MODULE)
    if module is not None:
        return module
    spec = importlib.util.spec_from_file_location(_ALLOW_MODULE, _HERE / "allow.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("device-chat-gate: allow.py not found")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    sys.modules[_ALLOW_MODULE] = module
    return module


def _session_key(session_id: Any) -> str:
    """Строковый session_id для сравнения с allowlist («» для пустого)."""
    return str(session_id or "").strip()
