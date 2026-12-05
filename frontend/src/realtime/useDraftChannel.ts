/**
 * Live connection to /ws/drafts/{id} (protocol: docs/websocket.md).
 *
 * Editing model
 * - Each field group (title, body, details) is versioned separately.
 * - Local edits are sent ~300 ms after typing pauses, with the version the
 *   edit was based on. One message per field is in flight at a time.
 * - If someone else saves the same field first, the server refuses ours with
 *   `conflict`; the field is paused and the user chooses "keep mine" (re-send
 *   on top of their version) or "use theirs". Nothing is overwritten silently.
 *
 * Connection model
 * - Auth token goes in the first message, never in the URL.
 * - Ping every 20 s; if nothing arrives for 45 s the socket is recycled.
 * - Unexpected closes reconnect with backoff (1, 2, 4 … 15 s). The new
 *   snapshot replaces untouched fields; edits made while offline are re-sent
 *   with their original base version, so they still conflict if someone else
 *   changed that field meanwhile.
 * - Close 4401 → signed out, 4403 → access refused/revoked, 4404 → draft
 *   published or deleted. None of these reconnect.
 */

import { useCallback, useEffect, useRef, useState } from 'react'
import { getToken } from '../api/client'
import type { Draft, DraftDetails, DraftField, UserPublic } from '../api/types'

export type ChannelStatus =
  'connecting' | 'live' | 'reconnecting' | 'unauthenticated' | 'forbidden' | 'closed'

export interface FieldValues {
  title: string
  body: string
  details: DraftDetails
}

export interface Conflict {
  theirs: unknown
  theirVersion: number
  by: string | null
}

export interface PresenceUser {
  id: string
  name: string
  editing: DraftField | null
}

export type FieldState = 'saved' | 'unsaved' | 'saving' | 'conflict'

export interface ClosedInfo {
  reason: 'published' | 'deleted' | 'revoked'
  message: string
  postId?: string
}

const FIELDS: DraftField[] = ['title', 'body', 'details']
const SEND_DELAY_MS = 300 // batches keystrokes; keeps co-editor updates under 500 ms (A1 US-01)
const PING_EVERY_MS = 20_000
const SILENCE_LIMIT_MS = 45_000

function same(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b)
}

function socketUrl(draftId: string): string {
  const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws'
  return `${scheme}://${window.location.host}/ws/drafts/${encodeURIComponent(draftId)}`
}

export function useDraftChannel(draftId: string) {
  // Render reads only this snapshot; the refs below hold the working state
  // that WebSocket handlers and timers update synchronously.
  const [view, setView] = useState<View>(EMPTY_VIEW)
  const [status, setStatus] = useState<ChannelStatus>('connecting')
  const [draft, setDraft] = useState<Draft | null>(null)
  const [presence, setPresence] = useState<PresenceUser[]>([])
  const [closed, setClosed] = useState<ClosedInfo | null>(null)
  const [lastError, setLastError] = useState<string | null>(null)

  const ws = useRef<WebSocket | null>(null)
  const stopped = useRef(false)
  const attempts = useRef(0)
  const lastMessageAt = useRef(0)
  const local = useRef<FieldValues | null>(null)
  const versions = useRef<Record<DraftField, number>>({ title: 1, body: 1, details: 1 })
  const base = useRef<Record<DraftField, number>>({ title: 1, body: 1, details: 1 })
  const dirty = useRef(new Set<DraftField>())
  const inflight = useRef(new Map<DraftField, { id: string; value: unknown }>())
  const conflicts = useRef(new Map<DraftField, Conflict>())
  const timers = useRef(new Map<DraftField, number>())

  const publish = useCallback(() => {
    const state = (f: DraftField): FieldState =>
      conflicts.current.has(f)
        ? 'conflict'
        : inflight.current.has(f)
          ? 'saving'
          : dirty.current.has(f)
            ? 'unsaved'
            : 'saved'
    setView({
      values: local.current,
      conflicts: Object.fromEntries(conflicts.current),
      fieldStates: { title: state('title'), body: state('body'), details: state('details') },
    })
  }, [])

  const setLocal = useCallback((field: DraftField, value: unknown) => {
    if (local.current) local.current = { ...local.current, [field]: value }
  }, [])

  const send = useCallback((message: object) => {
    if (ws.current?.readyState === WebSocket.OPEN) ws.current.send(JSON.stringify(message))
  }, [])

  const flush = useCallback(
    (field: DraftField) => {
      timers.current.delete(field)
      if (!local.current || inflight.current.has(field) || conflicts.current.has(field)) return
      if (!dirty.current.has(field) || ws.current?.readyState !== WebSocket.OPEN) return
      const id = crypto.randomUUID()
      const value = local.current[field]
      inflight.current.set(field, { id, value })
      send({ type: 'update', field, base_version: base.current[field], value, client_msg_id: id })
      publish()
    },
    [send, publish],
  )

  const schedule = useCallback(
    (field: DraftField, delay = SEND_DELAY_MS) => {
      window.clearTimeout(timers.current.get(field))
      timers.current.set(
        field,
        window.setTimeout(() => flush(field), delay),
      )
    },
    [flush],
  )

  const handleMessage = useCallback(
    (msg: Record<string, unknown>) => {
      lastMessageAt.current = Date.now()
      const field = msg.field as DraftField
      switch (msg.type) {
        case 'snapshot': {
          const snap = msg.draft as Draft
          const firstLoad = local.current === null
          const previous = local.current
          // Untouched fields take the server's value; edits made offline are kept.
          const keep = (f: DraftField) => !firstLoad && dirty.current.has(f)
          local.current = {
            title: keep('title') && previous ? previous.title : snap.title,
            body: keep('body') && previous ? previous.body : snap.body_html,
            details: keep('details') && previous ? previous.details : snap.details,
          }
          // Anything in flight when the connection dropped is unconfirmed: resend it.
          inflight.current.clear()
          for (const f of FIELDS) {
            versions.current[f] = snap.versions[f]
            if (!keep(f)) base.current[f] = snap.versions[f]
          }
          setDraft(snap)
          setPresence(msg.presence as PresenceUser[])
          setStatus('live')
          attempts.current = 0
          for (const f of dirty.current) flush(f)
          break
        }
        case 'ack': {
          const pending = inflight.current.get(field)
          if (!pending || pending.id !== msg.client_msg_id) break
          inflight.current.delete(field)
          versions.current[field] = msg.version as number
          base.current[field] = msg.version as number
          setDraft((d) => (d ? applyField(d, field, msg.value, msg.version as number) : d))
          if (local.current && same(local.current[field], pending.value)) {
            setLocal(field, msg.value) // the server's sanitised copy
            dirty.current.delete(field)
          } else {
            schedule(field, 0) // the user kept typing: send the newer text
          }
          break
        }
        case 'updated': {
          versions.current[field] = msg.version as number
          setDraft((d) => (d ? applyField(d, field, msg.value, msg.version as number) : d))
          const by = (msg.by as UserPublic | undefined)?.name ?? null
          if (dirty.current.has(field) || inflight.current.has(field)) {
            window.clearTimeout(timers.current.get(field))
            conflicts.current.set(field, {
              theirs: msg.value,
              theirVersion: msg.version as number,
              by,
            })
          } else {
            setLocal(field, msg.value)
            base.current[field] = msg.version as number
          }
          break
        }
        case 'conflict': {
          inflight.current.delete(field)
          versions.current[field] = msg.current_version as number
          const previous = conflicts.current.get(field)
          conflicts.current.set(field, {
            theirs: msg.current_value,
            theirVersion: msg.current_version as number,
            by: previous?.by ?? null,
          })
          break
        }
        case 'presence':
          setPresence(msg.users as PresenceUser[])
          break
        case 'coeditors':
          setDraft((d) => (d ? { ...d, coeditors: msg.coeditors as UserPublic[] } : d))
          break
        case 'published':
        case 'deleted':
          stopped.current = true
          setClosed({
            reason: msg.type,
            message: msg.message as string,
            postId: msg.post_id as string | undefined,
          })
          break
        case 'error': {
          if (msg.code === 'ACCESS_REVOKED') {
            stopped.current = true
            setClosed({ reason: 'revoked', message: msg.message as string })
            break
          }
          setLastError(msg.message as string)
          for (const [f, pending] of inflight.current) {
            if (pending.id === msg.client_msg_id) {
              inflight.current.delete(f)
              // A save failure is retried; a validation error waits for the next edit.
              if (msg.code === 'SAVE_FAILED') schedule(f, 2000)
            }
          }
          break
        }
        default:
          break
      }
      publish()
    },
    [flush, schedule, setLocal, publish],
  )

  // Connection lifecycle.
  useEffect(() => {
    stopped.current = false
    let reconnectTimer = 0

    const connect = () => {
      const token = getToken()
      if (!token) {
        setStatus('unauthenticated')
        return
      }
      const socket = new WebSocket(socketUrl(draftId))
      ws.current = socket
      socket.onopen = () => {
        lastMessageAt.current = Date.now()
        socket.send(JSON.stringify({ type: 'auth', token }))
      }
      socket.onmessage = (event) => handleMessage(JSON.parse(event.data))
      socket.onclose = (event) => {
        if (ws.current !== socket) return
        ws.current = null
        if (event.code === 4401) {
          stopped.current = true
          setStatus('unauthenticated')
        } else if (event.code === 4403) {
          stopped.current = true
          setStatus('forbidden')
        } else if (event.code === 4404 || stopped.current) {
          stopped.current = true
          setStatus('closed')
        } else {
          setStatus('reconnecting')
          const delay = Math.min(15_000, 1000 * 2 ** attempts.current)
          attempts.current += 1
          reconnectTimer = window.setTimeout(connect, delay)
        }
      }
    }

    connect()

    const heartbeat = window.setInterval(() => {
      if (ws.current?.readyState !== WebSocket.OPEN) return
      if (Date.now() - lastMessageAt.current > SILENCE_LIMIT_MS) {
        ws.current.close() // half-open connection: recycle it
      } else {
        ws.current.send(JSON.stringify({ type: 'ping' }))
      }
    }, PING_EVERY_MS)

    const onOnline = () => {
      if (!ws.current && !stopped.current) {
        window.clearTimeout(reconnectTimer)
        attempts.current = 0
        connect()
      }
    }
    window.addEventListener('online', onOnline)

    const pendingTimers = timers.current
    return () => {
      stopped.current = true
      window.clearTimeout(reconnectTimer)
      window.clearInterval(heartbeat)
      window.removeEventListener('online', onOnline)
      pendingTimers.forEach((t) => window.clearTimeout(t))
      ws.current?.close(1000)
      ws.current = null
    }
  }, [draftId, handleMessage])

  /** Record a local edit; it is sent after a short pause in typing. */
  const edit = useCallback(
    <F extends DraftField>(field: F, value: FieldValues[F]) => {
      if (!local.current || same(local.current[field], value)) return
      if (!dirty.current.has(field) && !inflight.current.has(field)) {
        base.current[field] = versions.current[field]
      }
      local.current = { ...local.current, [field]: value }
      dirty.current.add(field)
      if (!conflicts.current.has(field)) schedule(field)
      publish()
    },
    [schedule, publish],
  )

  /** Settle a conflict by keeping the local text or adopting the other version. */
  const resolve = useCallback(
    (field: DraftField, choice: 'mine' | 'theirs') => {
      const conflict = conflicts.current.get(field)
      if (!conflict || !local.current) return
      conflicts.current.delete(field)
      base.current[field] = conflict.theirVersion
      versions.current[field] = conflict.theirVersion
      if (choice === 'theirs') {
        local.current = { ...local.current, [field]: conflict.theirs }
        dirty.current.delete(field)
      } else {
        dirty.current.add(field)
        flush(field)
      }
      publish()
    },
    [flush, publish],
  )

  const focus = useCallback((field: DraftField | null) => send({ type: 'focus', field }), [send])

  return {
    status,
    draft,
    values: view.values,
    presence,
    closed,
    lastError,
    clearError: () => setLastError(null),
    conflicts: view.conflicts,
    fieldState: (field: DraftField): FieldState => view.fieldStates[field],
    edit,
    resolve,
    focus,
  }
}

interface View {
  values: FieldValues | null
  conflicts: Partial<Record<DraftField, Conflict>>
  fieldStates: Record<DraftField, FieldState>
}

const EMPTY_VIEW: View = {
  values: null,
  conflicts: {},
  fieldStates: { title: 'saved', body: 'saved', details: 'saved' },
}

function applyField(draft: Draft, field: DraftField, value: unknown, version: number): Draft {
  const next: Draft = { ...draft, versions: { ...draft.versions, [field]: version } }
  if (field === 'title') next.title = value as string
  else if (field === 'body') next.body_html = value as string
  else next.details = value as DraftDetails
  return next
}
