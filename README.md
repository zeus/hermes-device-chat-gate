[English](README.md) | [Русский](README.ru.md)

# device-chat-gate — per-chat access to the user's computer for Hermes Agent

Hermes Agent plugin that limits `device="user"` — the Hermes Desktop escape hatch
to the user's computer (host shell, files, `computer_use`) — to an allowlist of
chats. Default **OFF**: no chat gets the computer until its own toggle is enabled.

Tested with Hermes Agent **1.1.1** (upstream `4f198968`). No third-party Python
or JS dependencies beyond Hermes itself.

## Why

Hermes Desktop's **Execution on this computer** switch is per agent (Hermes
profile): once it is on, **every** chat of that agent can reach the computer.
`device-chat-gate` adds a per-chat allowlist on top:

- by default access is **off for every chat** (the allowlist file is empty);
- in a chosen chat, access is enabled with one button (or command) and applies
  only to that chat; all other chats stay without the computer.

## How it works

- `allow.py` — allowlist storage: `<HERMES_HOME>/user-device-chats.json`
  (`{"version": 1, "sessions": {"local-…": {"added_at": …}}}`). Missing or empty
  file = access is off everywhere. The path is resolved from the plugin location
  (`<home>/plugins/device-chat-gate/allow.py`), not from ambient environment.
  Writes are atomic and protected by a file lock (`user-device-chats.json.lock`),
  so concurrent toggles from the API, gateway and CLI do not lose each other.
- `__init__.py` — the agent half:
  - wraps `gateway.user_device_bridge._allows_user_device`: a session that is
    not in the allowlist never gets the device route — no "User's computer"
    prompt block and no `device` parameter in tool schemas;
  - the `pre_tool_call` hook blocks `device="user"` outside the allowlist as a
    race-safe fallback;
  - compression lineage is honoured (`ctx.sessions.lineage` /
    `authority.logical_owner`), so an automatic chat compression (which rotates
    `session_id`) keeps access;
  - slash command `/devallow on|off|list` manages the allowlist from any chat;
  - when the plugin is disabled (`plugins.enabled` in `config.yaml`), the route
    wrapper becomes transparent even without a process restart.
- `dashboard/plugin_api.py` — REST for the UI under
  `/api/plugins/device-chat-gate/`: `GET /allow?session_id=…`,
  `POST /allow {session_id, allowed}`, `GET /sessions` (behind the normal
  dashboard/webapp auth).
- `desktop/plugin.js` — the interface (plain ESM, no build step): a **Computer**
  button above the message input (`composer.top`, knows its own chat via
  `useComposerSession`) and the ⌘K command "Computer for this chat: on/off".

## Installation

### 1. Agent half (backend)

From Hermes:

```bash
hermes plugins install zeus/hermes-device-chat-gate --enable
```

or manually:

```bash
git clone https://github.com/zeus/hermes-device-chat-gate.git \
  "$HERMES_HOME/plugins/device-chat-gate"
hermes plugins enable device-chat-gate
```

`hermes plugins list` should show `device-chat-gate` as enabled.

### 2. Interface (desktop half)

- **Webapp** (served by this backend): the backend publishes `desktop/plugin.js`
  into `<HERMES_HOME>/desktop-plugins/device-chat-gate/` automatically. In the
  browser open **Hermes Market → Plugins → Installed**, find the plugin and turn
  its switch on (unified packages are opt-in; the decision is stored in that
  browser's localStorage).
- **Native Hermes Desktop** (Electron): the app reads only its own local
  `<HERMES_HOME>/desktop-plugins/` folder (usually `~/.hermes/desktop-plugins`),
  never the backend's one. Copy the file there:

  ```bash
  mkdir -p ~/.hermes/desktop-plugins/device-chat-gate
  cp <checkout or backend home>/plugins/device-chat-gate/desktop/plugin.js \
     ~/.hermes/desktop-plugins/device-chat-gate/plugin.js
  ```

  The file is a standalone desktop plugin (no package marker), so it loads
  enabled. If it does not appear at once: **Hermes Market → Plugins → “…” →
  Local Files → Reload local plugins** (or restart the app).

### 3. Turn on the agent-level Desktop switch

In Hermes Desktop open the switch **Execution on this computer** for the agent:

- new UI: chat with the agent → **Agent settings → Access → Safety & Approvals →
  This computer → Execution on this computer**;
- classic UI: **Settings → Gateways → This computer**.

It is the master switch and the only source of the device declaration; this
plugin only narrows where it actually works. With the switch off,
`device="user"` is refused everywhere even for allowlisted chats. With it on,
the plugin keeps all chats off until you enable them one by one.

## Usage

- **Computer** button above the composer input: blue — access is on for this
  chat, grey — off; click toggles it.
- **⌘K** → "Computer for this chat: on/off" (Russian UI: «Компьютер для этого
  чата: включить/выключить»).
- Slash command in a chat: `/devallow on`, `/devallow off`, `/devallow list`
  (`list` shows the number of allowed chats and the state of the current one).
- CLI: `python3 <plugin>/allow.py list | allow <session_id> | deny <session_id>`.

## Disable / roll back

- Everything on the agent side: `hermes plugins disable device-chat-gate` (the
  hook and the API stop; the route wrapper is transparent while the plugin is
  not in `plugins.enabled`; the desktop button will get 403/404).
- Remove the UI only: delete `~/.hermes/desktop-plugins/device-chat-gate/`.
- Clear access: empty `sessions` in `user-device-chats.json` or
  `allow.py deny <id>`.

## Limitations

- The allowlist lives inside the agent's own runtime (`<HERMES_HOME>` in the
  container); an agent with root there can edit it. This is a discipline for
  normal operation, not a sandbox against a compromised agent — the hard
  boundary is the Desktop switch.
- Automatic chat compression keeps access (the compression lineage is checked),
  but `/branch` creates an explicit fork with a new `session_id`: enable the new
  branch separately. Subagents have their own session ids (no access needed).
- The `_allows_user_device` wrapper is process-global: the plugin assumes one
  profile per process (as in a standalone/local gateway). In a multi-profile
  gateway the gate applies to all profiles of the process and unloading the
  plugin in one profile removes the wrapper for the others (the `pre_tool_call`
  hook still covers the profile where the plugin is enabled).
- Legacy standalone sidecars without a SessionAuthority route by runtime session
  id while the button/command write the stored session id; there only the
  `pre_tool_call` hook applies.
- The plugin REST routes are available to any authenticated dashboard/webapp
  user — intended for a single-user installation.
- The plugin relies on the internal `_allows_user_device` function of
  `gateway/user_device_bridge.py` (Hermes 1.1.1). After a Hermes upgrade, check
  that it is still there; otherwise only the `pre_tool_call` hook remains
  (blocking at tool call time).

## Files

| Path | Purpose |
|------|---------|
| `plugin.yaml` | Plugin manifest (`pre_tool_call` hook) |
| `__init__.py` | Agent half: route gate, hook, `/devallow`, lineage lookup |
| `allow.py` | Allowlist storage (atomic, file-locked) + CLI |
| `dashboard/manifest.json` | Dashboard/webapp plugin manifest (API only, hidden tab) |
| `dashboard/plugin_api.py` | REST API `/api/plugins/device-chat-gate/*` |
| `desktop/plugin.js` | Composer button + ⌘K command (Hermes Desktop / Webapp) |
| `README.md` / `README.ru.md` | This file / Russian version |
