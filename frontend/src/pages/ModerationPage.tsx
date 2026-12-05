import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router'
import { api } from '../api/client'
import type { AppealQueueItem, AuditEntry, QueueItem, UserMe } from '../api/types'
import { FLAG_REASONS } from '../api/types'
import { RichTextView } from '../components/RichTextView'
import { ErrorBanner, Loading, StatusBadge } from '../components/ui'
import { timeAgo } from '../lib/format'

type Tab = 'queue' | 'appeals' | 'users' | 'audit'

/** Moderator tools: flagged posts, appeals, suspensions and the audit log. */
export function ModerationPage() {
  const [tab, setTab] = useState<Tab>('queue')
  const tabs: [Tab, string][] = [
    ['queue', 'Flagged posts'],
    ['appeals', 'Appeals'],
    ['users', 'Users'],
    ['audit', 'Audit log'],
  ]
  return (
    <>
      <h1>Moderation</h1>
      <div className="tabs" role="tablist">
        {tabs.map(([id, label]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            className={tab === id ? 'active' : ''}
            onClick={() => setTab(id)}
          >
            {label}
          </button>
        ))}
      </div>
      <div role="tabpanel">
        {tab === 'queue' && <Queue />}
        {tab === 'appeals' && <Appeals />}
        {tab === 'users' && <Users />}
        {tab === 'audit' && <AuditLog />}
      </div>
    </>
  )
}

/** Ask for the reason that goes into the audit log. */
function askNote(question: string): string | null {
  const note = window.prompt(question)
  if (note === null) return null
  return note.trim().length >= 3
    ? note.trim()
    : (window.alert('Please give a reason (3+ characters).'), null)
}

function Queue() {
  const [items, setItems] = useState<QueueItem[] | null>(null)
  const [error, setError] = useState<unknown>(null)
  const load = useCallback(() => {
    api<QueueItem[]>('/api/moderation/queue').then(setItems).catch(setError)
  }, [])
  useEffect(load, [load])

  const decide = async (postId: string, action: 'restore' | 'remove') => {
    const note = askNote(action === 'restore' ? 'Why restore this post?' : 'Why remove this post?')
    if (!note) return
    try {
      await api(`/api/moderation/posts/${postId}/${action}`, { method: 'POST', body: { note } })
      load()
    } catch (err) {
      setError(err)
    }
  }

  if (!items) return error ? <ErrorBanner error={error} /> : <Loading />
  return (
    <div className="stack">
      <ErrorBanner error={error} onDismiss={() => setError(null)} />
      {items.length === 0 && <p className="muted">Nothing to review.</p>}
      {items.map(({ post, flags, open_flag_count }) => (
        <article key={post.id} className="card stack">
          <div className="row between">
            <h2 className="h3">
              <Link to={`/posts/${post.id}`}>{post.title}</Link>{' '}
              <StatusBadge status={post.status} />
            </h2>
            <span className="badge">{open_flag_count} open flags</span>
          </div>
          <p className="muted small">by {post.author.name}</p>
          <details>
            <summary>Show post</summary>
            <RichTextView html={post.body_html} />
          </details>
          <ul className="small">
            {flags.map((f) => (
              <li key={f.id}>
                {FLAG_REASONS[f.reason]} by {f.reporter.name} ({f.status})
                {f.note && `: “${f.note}”`}
              </li>
            ))}
          </ul>
          <div className="row">
            <button type="button" onClick={() => void decide(post.id, 'restore')}>
              Restore
            </button>
            <button type="button" className="danger" onClick={() => void decide(post.id, 'remove')}>
              Remove
            </button>
          </div>
        </article>
      ))}
    </div>
  )
}

function Appeals() {
  const [items, setItems] = useState<AppealQueueItem[] | null>(null)
  const [error, setError] = useState<unknown>(null)
  const load = useCallback(() => {
    api<AppealQueueItem[]>('/api/moderation/appeals').then(setItems).catch(setError)
  }, [])
  useEffect(load, [load])

  const decide = async (id: string, decision: 'approve' | 'reject') => {
    const note = askNote(
      decision === 'approve' ? 'Why reinstate the post?' : 'Why reject the appeal?',
    )
    if (!note) return
    try {
      await api(`/api/moderation/appeals/${id}/decision`, {
        method: 'POST',
        body: { decision, note },
      })
      load()
    } catch (err) {
      setError(err)
    }
  }

  if (!items) return error ? <ErrorBanner error={error} /> : <Loading />
  return (
    <div className="stack">
      <ErrorBanner error={error} onDismiss={() => setError(null)} />
      {items.length === 0 && <p className="muted">No pending appeals.</p>}
      {items.map((a) => (
        <article key={a.id} className="card stack">
          <h2 className="h3">
            <Link to={`/posts/${a.post.id}`}>{a.post.title}</Link>{' '}
            <StatusBadge status={a.post.status} />
          </h2>
          <p className="muted small">
            Appeal by {a.post.author.name} · {timeAgo(a.created_at)}
          </p>
          <blockquote>{a.justification}</blockquote>
          <div className="row">
            <button type="button" className="primary" onClick={() => void decide(a.id, 'approve')}>
              Approve (reinstate)
            </button>
            <button type="button" className="danger" onClick={() => void decide(a.id, 'reject')}>
              Reject
            </button>
          </div>
        </article>
      ))}
    </div>
  )
}

function Users() {
  const [users, setUsers] = useState<UserMe[] | null>(null)
  const [error, setError] = useState<unknown>(null)
  const load = useCallback(() => {
    api<UserMe[]>('/api/moderation/users').then(setUsers).catch(setError)
  }, [])
  useEffect(load, [load])

  const toggle = async (u: UserMe) => {
    try {
      if (u.is_suspended) {
        await api(`/api/moderation/users/${u.id}/unsuspend`, { method: 'POST' })
      } else {
        const reason = window.prompt(`Why suspend ${u.name}? (at least 5 characters)`)
        if (!reason) return
        await api(`/api/moderation/users/${u.id}/suspend`, { method: 'POST', body: { reason } })
      }
      load()
    } catch (err) {
      setError(err)
    }
  }

  if (!users) return error ? <ErrorBanner error={error} /> : <Loading />
  return (
    <>
      <ErrorBanner error={error} onDismiss={() => setError(null)} />
      <table>
        <thead>
          <tr>
            <th scope="col">Name</th>
            <th scope="col">Email</th>
            <th scope="col">Role</th>
            <th scope="col">Status</th>
            <th scope="col">
              <span className="sr-only">Action</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {users.map((u) => (
            <tr key={u.id}>
              <td>{u.name}</td>
              <td>{u.email}</td>
              <td>{u.role}</td>
              <td>{u.is_suspended ? 'Suspended' : 'Active'}</td>
              <td>
                {u.role !== 'moderator' && (
                  <button
                    type="button"
                    className={u.is_suspended ? '' : 'danger'}
                    onClick={() => void toggle(u)}
                  >
                    {u.is_suspended ? 'Unsuspend' : 'Suspend'}
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  )
}

function AuditLog() {
  const [entries, setEntries] = useState<AuditEntry[] | null>(null)
  const [error, setError] = useState<unknown>(null)
  useEffect(() => {
    api<AuditEntry[]>('/api/moderation/audit-log').then(setEntries).catch(setError)
  }, [])
  if (!entries) return error ? <ErrorBanner error={error} /> : <Loading />
  return (
    <table>
      <thead>
        <tr>
          <th scope="col">When</th>
          <th scope="col">Who</th>
          <th scope="col">Action</th>
          <th scope="col">Details</th>
        </tr>
      </thead>
      <tbody>
        {entries.map((e) => (
          <tr key={e.id}>
            <td>{new Date(e.created_at).toLocaleString()}</td>
            <td>{e.actor?.name ?? 'system'}</td>
            <td>
              <code>{e.action}</code>
            </td>
            <td className="small">
              {Object.entries(e.details)
                .map(([k, v]) => `${k}: ${String(v)}`)
                .join('; ')}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
