import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { api, errorText } from '../api/client'
import type { Comment, FlagReason, Post, RsvpCounts, RsvpStatus } from '../api/types'
import { FLAG_REASONS } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { RichTextView } from '../components/RichTextView'
import {
  AudienceBadge,
  ErrorBanner,
  EventBadge,
  Loading,
  Notice,
  PostMeta,
  StatusBadge,
} from '../components/ui'
import { timeAgo } from '../lib/format'

/** One post with comments, RSVP, flagging and (for its author) appeals. */
export function PostPage() {
  const { postId = '' } = useParams()
  const { user } = useAuth()
  const navigate = useNavigate()
  const [post, setPost] = useState<Post | null>(null)
  const [comments, setComments] = useState<Comment[]>([])
  const [error, setError] = useState<unknown>(null)
  const [actionError, setActionError] = useState<unknown>(null)

  const load = useCallback(() => {
    api<Post>(`/api/posts/${postId}`).then(setPost).catch(setError)
    api<Comment[]>(`/api/posts/${postId}/comments`)
      .then(setComments)
      .catch(() => setComments([]))
  }, [postId])

  useEffect(load, [load])

  if (error) {
    return (
      <>
        <ErrorBanner error={error} />
        <p>
          This post does not exist or you do not have access to it.{' '}
          <Link to="/">Back to the feed</Link>
        </p>
      </>
    )
  }
  if (!post) return <Loading />

  const isAuthor = user?.id === post.author.id

  const remove = async () => {
    if (!window.confirm('Delete this post permanently?')) return
    try {
      await api(`/api/posts/${post.id}`, { method: 'DELETE' })
      navigate('/')
    } catch (err) {
      setActionError(err)
    }
  }

  return (
    <article className="stack">
      <div className="row between">
        <h1>{post.title}</h1>
        <span>
          <StatusBadge status={post.status} /> <AudienceBadge audience={post.audience} />
        </span>
      </div>
      <PostMeta post={post} />
      <ErrorBanner error={actionError} onDismiss={() => setActionError(null)} />

      {post.status !== 'published' && <ModerationStatus post={post} onChange={load} />}

      {post.summary && (
        <p className="summary">
          <strong>Summary: </strong>
          {post.summary}
          {post.summary_source === 'ai' && <span className="badge badge-ai">AI-assisted</span>}
        </p>
      )}
      <EventBadge event={post} />
      <div className="card">
        <RichTextView html={post.body_html} />
      </div>
      <p className="meta">
        {post.tags.map((t) => (
          <Link key={t} className="tag" to={`/?tag=${t}`}>
            #{t}
          </Link>
        ))}
      </p>

      <div className="row">
        {post.can_edit && (
          <Link className="button" to={`/posts/${post.id}/edit`}>
            Edit
          </Link>
        )}
        {post.can_delete && (
          <button type="button" className="danger" onClick={remove}>
            Delete
          </button>
        )}
        {user && !isAuthor && post.status === 'published' && <FlagButton postId={post.id} />}
      </div>

      {post.is_event && post.status === 'published' && (
        <Rsvp
          post={post}
          canAnswer={Boolean(user)}
          onChange={(counts, mine) => setPost({ ...post, rsvp_counts: counts, my_rsvp: mine })}
        />
      )}

      <Comments
        postId={post.id}
        comments={comments}
        canComment={Boolean(user) && post.status === 'published'}
        onChange={load}
      />
    </article>
  )
}

function Rsvp({
  post,
  canAnswer,
  onChange,
}: {
  post: Post
  canAnswer: boolean
  onChange: (counts: RsvpCounts, mine: RsvpStatus | null) => void
}) {
  const [error, setError] = useState<unknown>(null)
  const answer = async (status: RsvpStatus) => {
    try {
      const result = await api<{ my_rsvp: RsvpStatus | null; rsvp_counts: RsvpCounts }>(
        `/api/posts/${post.id}/rsvp`,
        post.my_rsvp === status ? { method: 'DELETE' } : { method: 'PUT', body: { status } },
      )
      onChange(result.rsvp_counts, result.my_rsvp)
    } catch (err) {
      setError(err)
    }
  }
  const labels: Record<RsvpStatus, string> = {
    attending: 'Going',
    maybe: 'Maybe',
    declined: 'Can’t go',
  }
  return (
    <section className="card" aria-labelledby="rsvp-title">
      <h2 id="rsvp-title" className="h3">
        RSVP
      </h2>
      <ErrorBanner error={error} />
      <div className="row" role="group" aria-label="Your answer">
        {(Object.keys(labels) as RsvpStatus[]).map((s) => (
          <button
            key={s}
            type="button"
            disabled={!canAnswer}
            aria-pressed={post.my_rsvp === s}
            className={post.my_rsvp === s ? 'primary' : ''}
            onClick={() => void answer(s)}
          >
            {labels[s]} ({post.rsvp_counts[s]})
          </button>
        ))}
      </div>
      {!canAnswer && <p className="muted small">Sign in to RSVP.</p>}
    </section>
  )
}

function Comments({
  postId,
  comments,
  canComment,
  onChange,
}: {
  postId: string
  comments: Comment[]
  canComment: boolean
  onChange: () => void
}) {
  const [text, setText] = useState('')
  const [error, setError] = useState<unknown>(null)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setError(null)
    try {
      await api(`/api/posts/${postId}/comments`, { method: 'POST', body: { body: text } })
      setText('')
      onChange()
    } catch (err) {
      setError(err)
    }
  }

  const removeComment = async (id: string) => {
    try {
      await api(`/api/comments/${id}`, { method: 'DELETE' })
      onChange()
    } catch (err) {
      setError(err)
    }
  }

  return (
    <section aria-labelledby="comments-title" className="stack">
      <h2 id="comments-title" className="h3">
        Comments ({comments.filter((c) => c.status === 'visible').length})
      </h2>
      <ErrorBanner error={error} />
      <ul className="plain stack">
        {comments.map((c) => (
          <li key={c.id} className="comment">
            <p className="meta">
              {c.author.name} · <time dateTime={c.created_at}>{timeAgo(c.created_at)}</time>
            </p>
            {c.body !== null ? <p>{c.body}</p> : <p className="muted">[removed by moderation]</p>}
            {c.can_remove && (
              <button
                type="button"
                className="link-button small"
                onClick={() => void removeComment(c.id)}
              >
                Remove
              </button>
            )}
          </li>
        ))}
      </ul>
      {canComment && (
        <form onSubmit={submit} className="stack">
          <label htmlFor="comment">Add a comment</label>
          <textarea
            id="comment"
            rows={2}
            maxLength={1000}
            required
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          <div>
            <button type="submit" className="primary" disabled={!text.trim()}>
              Comment
            </button>{' '}
            <span className="muted small">{text.length}/1000</span>
          </div>
        </form>
      )}
    </section>
  )
}

function FlagButton({ postId }: { postId: string }) {
  const [open, setOpen] = useState(false)
  const [reason, setReason] = useState<FlagReason>('spam')
  const [note, setNote] = useState('')
  const [result, setResult] = useState<string | null>(null)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    try {
      const response = await api<{ post_status: string }>(`/api/posts/${postId}/flags`, {
        method: 'POST',
        body: { reason, note: note || null },
      })
      setResult(
        response.post_status === 'quarantined'
          ? 'Thanks. The post has been hidden pending moderator review.'
          : 'Thanks. A moderator will review your report.',
      )
      setOpen(false)
    } catch (err) {
      setResult(errorText(err))
      setOpen(false)
    }
  }

  if (result)
    return (
      <span className="muted small" role="status">
        {result}
      </span>
    )
  if (!open) {
    return (
      <button type="button" onClick={() => setOpen(true)}>
        Report
      </button>
    )
  }
  return (
    <form onSubmit={submit} className="card stack flag-form">
      <label htmlFor="flag-reason">Reason</label>
      <select
        id="flag-reason"
        value={reason}
        onChange={(e) => setReason(e.target.value as FlagReason)}
      >
        {(Object.keys(FLAG_REASONS) as FlagReason[]).map((r) => (
          <option key={r} value={r}>
            {FLAG_REASONS[r]}
          </option>
        ))}
      </select>
      <label htmlFor="flag-note">Details (optional)</label>
      <input
        id="flag-note"
        maxLength={300}
        value={note}
        onChange={(e) => setNote(e.target.value)}
      />
      <div className="row">
        <button type="submit" className="danger">
          Send report
        </button>
        <button type="button" onClick={() => setOpen(false)}>
          Cancel
        </button>
      </div>
    </form>
  )
}

/** What the author (or a moderator) sees on a quarantined or removed post. */
function ModerationStatus({ post, onChange }: { post: Post; onChange: () => void }) {
  const { user } = useAuth()
  const [text, setText] = useState('')
  const [error, setError] = useState<unknown>(null)
  const isAuthor = user?.id === post.author.id
  const deadline = post.appeal_deadline ? new Date(post.appeal_deadline) : null
  const appeal = post.appeal
  const canAppeal = isAuthor && post.can_appeal // decided by the server

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    try {
      await api(`/api/posts/${post.id}/appeals`, { method: 'POST', body: { justification: text } })
      onChange()
    } catch (err) {
      setError(err)
    }
  }

  return (
    <Notice kind="warn">
      <p>
        <strong>
          {post.status === 'quarantined'
            ? 'This post is hidden while moderators review reports about it.'
            : 'A moderator removed this post.'}
        </strong>{' '}
        Only you and moderators can see it.
      </p>
      {appeal && (
        <p>
          Appeal {appeal.status}
          {appeal.decision_note && `: “${appeal.decision_note}”`}
        </p>
      )}
      {canAppeal && (
        <form onSubmit={submit} className="stack">
          <label htmlFor="appeal">
            Appeal (until {deadline?.toLocaleString()}). Explain why the post should be reinstated.
          </label>
          <textarea
            id="appeal"
            rows={3}
            minLength={20}
            maxLength={2000}
            required
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          <ErrorBanner error={error} />
          <div>
            <button type="submit" className="primary" disabled={text.trim().length < 20}>
              Submit appeal
            </button>
          </div>
        </form>
      )}
      {isAuthor && !canAppeal && !appeal && <p>The 7-day appeal window has closed.</p>}
    </Notice>
  )
}
