/** Small presentational building blocks shared by the pages. */

import { useState } from 'react'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { errorText } from '../api/client'
import type { Audience, EventFields, Post } from '../api/types'
import { AUDIENCE_LABELS } from '../api/types'
import { formatEvent, parseTags, timeAgo } from '../lib/format'

export function ErrorBanner({ error, onDismiss }: { error: unknown; onDismiss?: () => void }) {
  if (!error) return null
  return (
    <div className="banner banner-error" role="alert">
      <span>{errorText(error)}</span>
      {onDismiss && (
        <button type="button" className="link-button" onClick={onDismiss}>
          Dismiss
        </button>
      )}
    </div>
  )
}

export function Notice({
  kind = 'info',
  children,
}: {
  kind?: 'info' | 'warn' | 'ok'
  children: ReactNode
}) {
  return (
    <div className={`banner banner-${kind}`} role="status">
      {children}
    </div>
  )
}

export function Loading({ label = 'Loading…' }: { label?: string }) {
  return (
    <p className="muted" role="status" aria-live="polite">
      {label}
    </p>
  )
}

export function AudienceBadge({ audience }: { audience: Audience }) {
  return <span className={`badge badge-${audience}`}>{AUDIENCE_LABELS[audience]}</span>
}

export function StatusBadge({ status }: { status: Post['status'] }) {
  if (status === 'published') return null
  return <span className={`badge badge-status-${status}`}>{status}</span>
}

export function EventBadge({ event }: { event: EventFields }) {
  if (!event.is_event) return null
  return (
    <p className="event-badge">
      <span aria-hidden="true">📅</span> {formatEvent(event)}
    </p>
  )
}

export function PostMeta({ post }: { post: Post }) {
  return (
    <p className="meta">
      {post.author.name}
      {post.community && (
        <>
          {' in '}
          <Link to={`/communities/${post.community.id}`}>{post.community.name}</Link>
        </>
      )}
      {' · '}
      <time dateTime={post.created_at}>{timeAgo(post.created_at)}</time>
      {post.edited && ' · edited'}
    </p>
  )
}

/** Tag list editor: comma-separated text, normalised like the backend. */
export function TagsInput({
  value,
  onChange,
  id,
}: {
  value: string[]
  onChange: (tags: string[]) => void
  id: string
}) {
  const [text, setText] = useState(value.join(', '))
  const [seen, setSeen] = useState(value.join(','))
  // Follow outside changes (co-editors, AI suggestions) while keeping what the
  // user is typing: adjust state during render when the incoming value changes.
  const incoming = value.join(',')
  if (incoming !== seen) {
    setSeen(incoming)
    if (parseTags(text).join(',') !== incoming) setText(value.join(', '))
  }
  return (
    <input
      id={id}
      value={text}
      placeholder="e.g. robotics, workshop"
      onChange={(e) => {
        setText(e.target.value)
        onChange(parseTags(e.target.value))
      }}
    />
  )
}
