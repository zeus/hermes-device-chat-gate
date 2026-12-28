[English](README.md) | **Русский**

# device-chat-gate — доступ к компьютеру по чатам (плагин Hermes Agent)

![License](https://img.shields.io/github/license/zeus/hermes-device-chat-gate?style=flat-square)
![Hermes Agent plugin](https://img.shields.io/badge/Hermes%20Agent%20plugin-1.1.1-6E56CF?style=flat-square)
![Default OFF](https://img.shields.io/badge/device%3Duser-default%20OFF-D93F0B?style=flat-square)
![Zero dependencies](https://img.shields.io/badge/dependencies-none-brightgreen?style=flat-square)
![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen?style=flat-square)

Плагин Hermes Agent, который превращает общий тумблер `device="user"` в
**allowlist по чатам**. По умолчанию **ВЫКЛ**: ни один чат не получает
компьютер, пока доступ не включён в этом чате явно. Общий тумблер Desktop
остаётся жёсткой границей; плагин лишь сужает, каким чатам доступ реально
разрешён.

Проверено на Hermes Agent **1.1.1** (upstream `4f198968`). Сторонних
Python/JS-зависимостей сверх самого Hermes нет.

## Зачем этот плагин

- **Один чат — не все чаты.** Если тумблер «Выполнение на этом компьютере» в
  Desktop включён, компьютер видят **все** чаты этого агента: могут запускать
  команды, менять файлы и использовать `computer_use`. `device-chat-gate`
  делает доступ точечным: включается только там, где вы разрешили.
- **По умолчанию ВЫКЛ везде.** Файл allowlist пуст — ни один чат не трогает
  компьютер, пока для него не включён переключатель.
- **Одна кнопка на чат.** Кнопка **«Компьютер»** над полем ввода (синяя —
  доступ в этом чате включён, серая — выключен), команда `⌘K` или слэш-команда
  `/devallow on|off|list`. Остальные чаты остаются без компьютера.
- **Доступ переживает сжатие чата.** Автосжатие контекста ротирует `session_id`;
  плагин учитывает компрессионную линию и не теряет доступ. `/branch` создаёт
  новый чат — для ветки доступ включается отдельно.
- **Ноль зависимостей и сборки.** Обычный Python + один plain-ESM файл для
  интерфейса. Backend — один файл (`__init__.py`), хранилище allowlist — один
  файл (`allow.py`), ничего собирать не нужно.
- **Работает и в Webapp, и в нативном Desktop.** Webapp публикует desktop-
  половину сам; нативный Hermes Desktop берёт её из
  `~/.hermes/desktop-plugins/`. Общий тумблер Desktop остаётся жёсткой
  границей на стороне пользователя — плагин только сужает его действие.

## Быстрый старт

### 1. Агентская половина (backend)

```bash
hermes plugins install zeus/hermes-device-chat-gate --enable
```

или вручную:

```bash
git clone https://github.com/zeus/hermes-device-chat-gate.git \
  "$HERMES_HOME/plugins/device-chat-gate"
hermes plugins enable device-chat-gate
```

`hermes plugins list` должен показать `device-chat-gate` как enabled.

### 2. Интерфейс (desktop-половина)

- **Webapp** (обслуживает этот же backend): backend сам публикует
  `desktop/plugin.js` в `<HERMES_HOME>/desktop-plugins/device-chat-gate/`. В
  браузере открой **Hermes Market → Plugins → Installed**, найди плагин и
  включи тумблер (unified-пакеты по умолчанию opt-in; решение хранится в
  localStorage этого браузера).
- **Нативный Hermes Desktop** (Electron) читает только свою локальную папку
  `<HERMES_HOME>/desktop-plugins/` (обычно `~/.hermes/desktop-plugins`), не
  папку backend. Скопируй файл туда:

  ```bash
  mkdir -p ~/.hermes/desktop-plugins/device-chat-gate
  cp <checkout или home backend>/plugins/device-chat-gate/desktop/plugin.js \
     ~/.hermes/desktop-plugins/device-chat-gate/plugin.js
  ```

  Это standalone desktop-плагин (без маркера пакета) — грузится включённым.
  Если сразу не появился: **Hermes Market → Plugins → «…» → Local Files →
  Reload local plugins** (или перезапуск приложения).

### 3. Включить общий тумблер Desktop у агента

В Hermes Desktop открой тумблер «Выполнение на этом компьютере» для агента:

- новый интерфейс: чат агента → **Настройки агента → Доступ → Безопасность и
  разрешения → Ваш компьютер → Выполнение на этом компьютере**;
- классический: **Настройки → Шлюзы → Ваш компьютер**.

Это общий выключатель и источник объявления компьютера; плагин лишь сужает,
в каких чатах доступ реально действует. Выключенный тумблер = доступа нет нигде,
даже в разрешённом чате. Включённый = все чаты off, пока включаешь их по одному.

## Использование

- Кнопка **«Компьютер»** над полем ввода: синяя — доступ в этом чате включён,
  серая — выключен; клик переключает.
- **⌘K** → «Компьютер для этого чата: включить/выключить».
- Слэш-команда в чате: `/devallow on`, `/devallow off`, `/devallow list`
  (`list` показывает число разрешённых чатов и статус текущего).
- Из терминала: `python3 <плагин>/allow.py list | allow <session_id> | deny <session_id>`.

## Как устроено

- `allow.py` — хранилище allowlist: `<HERMES_HOME>/user-device-chats.json`
  (`{"version": 1, "sessions": {"local-…": {"added_at": …}}}`); пустой или
  отсутствующий файл — доступ выключен везде. Путь считается от места плагина
  (`<home>/plugins/device-chat-gate/allow.py`), а не от ambient-окружения. Запись
  атомарная и под файловой блокировкой (`user-device-chats.json.lock`) —
  параллельные переключения из API, gateway и CLI не теряют правки друг друга.
- `__init__.py` — агентская половина:
  - оборачивает `gateway.user_device_bridge._allows_user_device`: сессия, которой
    нет в allowlist, не получает маршрут устройства — в её промпте нет блока
    «User's computer», а в схемах инструментов — параметра `device`;
  - хук `pre_tool_call` дополнительно блокирует `device="user"` вне allowlist
    (страховка от гонки при переключении);
  - учитывается компрессионная линия чата (`ctx.sessions.lineage` /
    `authority.logical_owner`): автосжатие ротирует `session_id`, доступ не
    теряется;
  - slash-команда `/devallow on|off|list` — управление из любого чата;
  - при выключенном плагине (`plugins.enabled` в `config.yaml`) обёртка
    становится прозрачной даже без перезапуска процесса.
- `dashboard/plugin_api.py` — REST для интерфейса под
  `/api/plugins/device-chat-gate/`: `GET /allow?session_id=…`,
  `POST /allow {session_id, allowed}`, `GET /sessions` (за общей авторизацией
  dashboard/webapp).
- `desktop/plugin.js` — интерфейс (plain ESM, без сборки): кнопка
  **«Компьютер»** над полем ввода (`composer.top`, знает свой чат через
  `useComposerSession`) и команда ⌘K «Компьютер для этого чата: включить/выключить».

## Выключить / откатить

- Полностью: `hermes plugins disable device-chat-gate` (хук и API выключаются,
  обёртка `_allows_user_device` становится прозрачной по проверке
  `plugins.enabled` в config.yaml; desktop-кнопка останется, но её запросы
  вернут 403/404).
- Только UI: удалить папку `~/.hermes/desktop-plugins/device-chat-gate/`.
- Обнулить доступ: очистить `sessions` в `user-device-chats.json` или
  `allow.py deny <id>`.

## Ограничения

- Allowlist живёт в контейнере/окружении агента, где у агента есть root: это
  дисциплина для нормальной работы, а не защита от скомпрометированного
  агента. Жёсткая граница — тумблер «Выполнение на этом компьютере» в Hermes
  Desktop.
- Автосжатие чата доступ сохраняет (проверяется компрессионная линия), но
  `/branch` создаёт явный форк с новым `session_id` — для новой ветки доступ
  нужно включить заново; субагенты имеют собственные session id (доступ им не
  нужен).
- Подмена `_allows_user_device` процесс-глобальная: плагин рассчитан на один
  профиль на процесс. В многопрофильном gateway гейт применяется ко всем
  профилям процесса, а выгрузка плагина в одном профиле снимает обёртку для
  всех (страхует хук `pre_tool_call`).
- В legacy-режиме без SessionAuthority (standalone sidecar) route-гейт сверяет
  runtime-sid, а кнопка/команда пишут stored session id — там работает только
  хук `pre_tool_call`.
- REST-маршруты плагина доступны любому аутентифицированному пользователю
  dashboard/webapp — рассчитано на однопользовательский инстанс.
- Плагин опирается на внутреннюю функцию `_allows_user_device` из
  `gateway/user_device_bridge.py` (Hermes 1.1.1); после обновления Hermes
  проверить, что она на месте — иначе остаётся только хук `pre_tool_call`
  (блокировка на уровне вызова инструмента).

## Файлы

| Путь | Назначение |
|------|------------|
| `plugin.yaml` | Манифест плагина (хук `pre_tool_call`) |
| `__init__.py` | Агентская половина: route-гейт, хук, `/devallow`, компрессионная линия |
| `allow.py` | Хранилище allowlist (атомарно, под блокировкой) + CLI |
| `dashboard/manifest.json` | Манифест dashboard/webapp-плагина (только API, скрытая вкладка) |
| `dashboard/plugin_api.py` | REST API `/api/plugins/device-chat-gate/*` |
| `desktop/plugin.js` | Кнопка в композере + команда ⌘K (Hermes Desktop / Webapp) |
| `README.md` / `README.ru.md` | Английская / эта русская версия |
| `MARKETING.md` | Позиционирование, слоганы и тексты для анонсов |
| `LICENSE` | MIT |

## Совместимость и ссылки

- **Hermes Agent:** проверено на 1.1.1 (upstream `4f198968`); использует
  внутренний хук `_allows_user_device` (см. «Ограничения»).
- **Стек-компаньон:** [hermes-stack](https://github.com/zeus/hermes-stack) —
  изолированный стек Hermes Agent (локальная песочница и серверный деплой с
  Caddy и входом в webapp). Плагин работает с любым Hermes; стек просто даёт
  готовый изолированный инстанс.
- Hermes Agent: <https://github.com/NousResearch/hermes-agent> ·
  документация: <https://hermes-agent.nousresearch.com/docs/>
