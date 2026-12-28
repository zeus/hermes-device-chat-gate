"""REST API плагина device-chat-gate: /api/plugins/device-chat-gate/*.

Эндпоинты для кнопки/команды Desktop-плагина (desktop/plugin.js):
- GET  /allow?session_id=...  — разрешён ли этому чату доступ к компьютеру;
- POST /allow {session_id, allowed} — включить/выключить доступ для чата;
- GET  /sessions — список разрешённых session id.

Хранилище — <HERMES_HOME>/user-device-chats.json (см. allow.py рядом с плагином).
Доступ к API закрыт общей авторизацией dashboard/webapp, как у остальных плагинов.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

router = APIRouter()

_PLUGIN_DIR = Path(__file__).resolve().parent.parent
_ALLOW_MODULE = "device_chat_gate_allow"


class AllowBody(BaseModel):
    """Тело POST /allow: чат и желаемое состояние доступа к компьютеру."""

    session_id: str
    allowed: bool


def _allow() -> Any:
    """Ленивая загрузка allow.py плагина (общий модуль с __init__.py)."""
    module = sys.modules.get(_ALLOW_MODULE)
    if module is not None:
        return module
    spec = importlib.util.spec_from_file_location(
        _ALLOW_MODULE, _PLUGIN_DIR / "allow.py"
    )
    if spec is None or spec.loader is None:
        raise HTTPException(
            status_code=500, detail="device-chat-gate: allow.py not found"
        )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    sys.modules[_ALLOW_MODULE] = module
    return module


@router.get("/allow")
def get_allow(session_id: str = Query(..., min_length=1)) -> dict[str, Any]:
    """Состояние доступа к компьютеру для одного чата."""
    sid = session_id.strip()
    if not sid:
        raise HTTPException(status_code=400, detail="session_id is required")
    allow = _allow()
    return {"session_id": sid, "allowed": allow.is_allowed(sid)}


@router.post("/allow")
def set_allow(body: AllowBody) -> dict[str, Any]:
    """Включает/выключает доступ для чата и возвращает новое состояние."""
    sid = body.session_id.strip()
    if not sid:
        raise HTTPException(status_code=400, detail="session_id is required")
    allow = _allow()
    allow.set_allowed(sid, body.allowed)
    return {"session_id": sid, "allowed": allow.is_allowed(sid)}


@router.get("/sessions")
def list_sessions() -> dict[str, Any]:
    """Все чаты, которым доступ к компьютеру разрешён."""
    return {"sessions": sorted(_allow().session_ids())}
