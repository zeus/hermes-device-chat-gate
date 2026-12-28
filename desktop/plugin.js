/**
 * device-chat-gate — desktop-плагин Hermes Desktop: кнопка «Компьютер» в зоне
 * над полем ввода и команда ⌘K «Компьютер для этого чата: вкл/выкл».
 *
 * Сам доступ к компьютеру (device="user") ограничивает Python-половина плагина
 * (plugins/device-chat-gate/__init__.py + allow.py): она пускает device="user"
 * только в чаты из allowlist. Этот файл — интерфейс: читает и переключает
 * состояние через REST своего backend (/api/plugins/device-chat-gate/allow).
 *
 * Плагин пишется как plain ESM (без сборки), импортировать можно только
 * @hermes/plugin-sdk и react/jsx-runtime; разметка — вызовы jsx().
 */

import {
  atom,
  Codicon,
  COMPOSER_AREAS,
  cn,
  haptic,
  host,
  PALETTE_AREA,
  Tip,
  useComposerSession,
  usePluginI18n,
  useValue
} from '@hermes/plugin-sdk'
import { useEffect, useState } from 'react'
import { jsx, jsxs } from 'react/jsx-runtime'

const ID = 'device-chat-gate'

/** Доступ к своему REST backend (ctx.rest), появляется в register(). */
let restApi = null

/** Последнее известное состояние по session id: { [id]: boolean }; реактивно для всех потребителей. */
const stateBySession = atom({})

function remember(sessionId, allowed) {
  stateBySession.set({ ...stateBySession.get(), [sessionId]: Boolean(allowed) })
}

async function readAllowed(sessionId) {
  const answer = await restApi(`/allow?session_id=${encodeURIComponent(sessionId)}`)
  const allowed = Boolean(answer && answer.allowed)
  remember(sessionId, allowed)

  return allowed
}

async function writeAllowed(sessionId, allowed) {
  const answer = await restApi('/allow', { method: 'POST', body: { session_id: sessionId, allowed } })
  const next = Boolean(answer && answer.allowed)
  remember(sessionId, next)

  return next
}

/** Кнопка «Компьютер» над полем ввода: состояние доступа для чата этого композера. */
function ChatComputerButton() {
  const t = usePluginI18n(ID)
  const { storedSessionId } = useComposerSession()
  const states = useValue(stateBySession)
  const known = storedSessionId ? states[storedSessionId] : undefined
  const allowed = Boolean(known)
  const ready = known !== undefined
  const [busy, setBusy] = useState(false)
  const [loadError, setLoadError] = useState(false)

  useEffect(() => {
    let alive = true

    setBusy(false)
    setLoadError(false)

    if (!storedSessionId) {
      return undefined
    }

    readAllowed(storedSessionId)
      .then(() => {
        if (alive) {
          setLoadError(false)
        }
      })
      .catch(() => {
        if (alive) {
          setLoadError(true)
        }
      })

    return () => {
      alive = false
    }
  }, [storedSessionId])

  if (!storedSessionId) {
    return null
  }

  const label = loadError ? t('loadFailed') : !ready ? t('checking') : allowed ? t('onHint') : t('offHint')

  const toggle = () => {
    if (busy || !ready) {
      return
    }

    const sid = storedSessionId

    setBusy(true)
    writeAllowed(sid, !allowed)
      .then(next => {
        haptic('tap')
        host.notify({ kind: 'info', message: next ? t('enabled') : t('disabled') })
      })
      .catch(error => {
        host.notify({ kind: 'error', message: t('failed', error instanceof Error ? error.message : String(error)) })
      })
      .finally(() => setBusy(false))
  }

  return jsx('div', {
    className: 'flex items-center px-1 pb-1',
    children: jsx(Tip, {
      label,
      children: jsx('button', {
        type: 'button',
        'aria-label': label,
        'aria-pressed': allowed,
        'data-slot': 'device-chat-gate-toggle',
        disabled: !ready || busy,
        onClick: toggle,
        className: cn(
          'inline-flex h-6 items-center gap-1 rounded-md px-1.5 text-[0.6875rem] transition-colors',
          allowed ? 'text-(--ui-accent)' : 'text-(--ui-text-tertiary) hover:text-(--ui-text-primary)'
        ),
        children: jsxs('span', {
          className: 'inline-flex items-center gap-1',
          children: [jsx(Codicon, { name: 'device-desktop' }), jsx('span', { children: t('chip') })]
        })
      })
    })
  })
}

/** Переключает доступ для чата в фокусе — общая логика команды ⌘K. */
async function toggleFocusedChat(ctx) {
  const sessionId = host.state.focusedStoredSessionId.get()

  if (!sessionId) {
    host.notify({ kind: 'info', message: ctx.i18n.t('noChat') })

    return
  }

  try {
    const current = await readAllowed(sessionId)
    const next = await writeAllowed(sessionId, !current)
    haptic('tap')
    host.notify({ kind: 'info', message: next ? ctx.i18n.t('enabled') : ctx.i18n.t('disabled') })
  } catch (error) {
    host.notify({
      kind: 'error',
      message: ctx.i18n.t('failed', error instanceof Error ? error.message : String(error))
    })
  }
}

export default {
  id: ID,
  name: 'Компьютер по чатам',
  description: 'Кнопка и команда: разрешить этому чату доступ к компьютеру (device="user")',
  register(ctx) {
    restApi = (path, options) => ctx.rest(path, options)

    ctx.i18n.register({
      ru: {
        chip: 'Компьютер',
        checking: 'Проверяем доступ к компьютеру…',
        loadFailed: 'Не удалось узнать состояние доступа к компьютеру',
        onHint: 'Доступ к компьютеру в этом чате включён. Нажмите, чтобы выключить.',
        offHint: 'Доступ к компьютеру в этом чате выключен. Нажмите, чтобы включить.',
        enabled: 'Доступ к компьютеру для этого чата включён',
        disabled: 'Доступ к компьютеру для этого чата выключен',
        failed: message => `Не удалось изменить доступ: ${message}`,
        noChat: 'Откройте чат, затем повторите команду',
        commandLabel: 'Компьютер для этого чата: включить/выключить',
        stateOn: 'вкл',
        stateOff: 'выкл'
      },
      en: {
        chip: 'Computer',
        checking: 'Checking computer access…',
        loadFailed: 'Could not read computer access state',
        onHint: 'Computer access is on for this chat. Click to turn it off.',
        offHint: 'Computer access is off for this chat. Click to turn it on.',
        enabled: 'Computer access is on for this chat',
        disabled: 'Computer access is off for this chat',
        failed: message => `Could not change access: ${message}`,
        noChat: 'Open a chat, then run the command again',
        commandLabel: 'Computer for this chat: on/off',
        stateOn: 'on',
        stateOff: 'off'
      }
    })

    ctx.register({
      id: 'composer-toggle',
      area: COMPOSER_AREAS.top,
      render: () => jsx(ChatComputerButton, {})
    })

    ctx.register({
      id: 'palette-toggle',
      area: PALETTE_AREA,
      data: {
        id: `${ID}.toggle`,
        label: ctx.i18n.t('commandLabel'),
        keywords: ['computer', 'device', 'компьютер', 'доступ', 'devallow', 'device-chat-gate'],
        detail: () => {
          const sessionId = host.state.focusedStoredSessionId.get()
          const state = sessionId ? stateBySession.get()[sessionId] : undefined

          return state === undefined ? '' : state ? ctx.i18n.t('stateOn') : ctx.i18n.t('stateOff')
        },
        detailVariant: 'state',
        run: () => void toggleFocusedChat(ctx)
      }
    })
  }
}
