import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { api, errorText } from '../api/client'
import type { Audience, Community, DraftDetails, DraftField, PublishResult } from '../api/types'
import { AUDIENCE_LABELS } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { PulseDigestPanel } from '../components/PulseDigestPanel'
import { RichTextEditor } from '../components/RichTextEditor'
import { RichTextView } from '../components/RichTextView'
import { ErrorBanner, Loading, Notice, TagsInput } from '../components/ui'
import type { ChannelStatus, Conflict, FieldState } from '../realtime/useDraftChannel'
import { useDraftChannel } from '../realtime/useDraftChannel'
import { EventFieldsEditor } from './PostEditorPage'

const STATUS_TEXT: Record<ChannelStatus, string> = {
  connecting: 'Connecting…',
  live: 'Live',
  reconnecting: 'Connection lost, reconnecting… your edits are kept',
  unauthenticated: 'Signed out',
  forbidden: 'No access',
  closed: 'Closed',
}

const FIELD_TEXT: Record<FieldState, string> = {
  saved: 'Saved',
  unsaved: 'Unsaved',
  saving: 'Saving…',
  conflict: 'Conflict',
}

const FIELD_NAMES: Record<DraftField, string> = { title: 'title', body: 'text', details: 'details' }

/** Live co-editing of one draft over the /ws/drafts channel. */
export function DraftEditorPage() {
  const { draftId = '' } = useParams()
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const channel = useDraftChannel(draftId)
  const [communities, setCommunities] = useState<Community[]>([])
  const [publishError, setPublishError] = useState<unknown>(null)

  useEffect(() => {
    api<Community[]>('/api/communities', { query: { mine: true } })
      .then(setCommunities)
      .catch(() => setCommunities([])) // optional list; the page works without it
  }, [])

  const { status, draft, values, presence, closed, conflicts } = channel

  // The channel was closed with 4401: drop the stale session so the route
  // guard sends the user to sign in (and back here afterwards).
  useEffect(() => {
    if (status === 'unauthenticated') void logout()
  }, [status, logout])

  if (status === 'forbidden' && !closed) {
    return (
      <Notice kind="warn">
        You cannot open this draft: it does not exist or you are not one of its editors.{' '}
        <Link to="/drafts">Back to drafts</Link>
      </Notice>
    )
  }
  if (status === 'unauthenticated')
    return <Notice kind="warn">Your session ended. Please sign in again.</Notice>
  if (closed) {
    return (
      <Notice kind={closed.reason === 'revoked' ? 'warn' : 'ok'}>
        {closed.message}{' '}
        {closed.postId ? (
          <Link to={`/posts/${closed.postId}`}>View the post</Link>
        ) : (
          <Link to="/drafts">Back to drafts</Link>
        )}
      </Notice>
    )
  }
  if (!draft || !values) return <Loading label={STATUS_TEXT[status]} />

  const editable = status === 'live' || status === 'reconnecting'
  const details = values.details
  const setDetails = (patch: Partial<DraftDetails>) =>
    channel.edit('details', { ...details, ...patch })
  const isAuthor = draft.can_manage
  const selectedCommunity = communities.find((c) => c.id === details.community_id)

  const publish = async () => {
    setPublishError(null)
    try {
      const result = await api<PublishResult>(`/api/drafts/${draft.id}/publish`, { method: 'POST' })
      navigate(`/posts/${result.post_id}`)
    } catch (err) {
      setPublishError(err)
    }
  }

  const unsaved = (['title', 'body', 'details'] as DraftField[]).some(
    (f) => channel.fieldState(f) !== 'saved',
  )

  return (
    <div className="editor-layout">
      <div className="stack">
        <div className="row between">
          <h1>Shared draft</h1>
          <span className={`chip chip-${status}`} role="status" aria-live="polite">
            {STATUS_TEXT[status]}
          </span>
        </div>
        <Presence users={presence} me={user?.id} />
        {channel.lastError && (
          <p className="banner banner-error" role="alert">
            {channel.lastError}{' '}
            <button type="button" className="link-button" onClick={channel.clearError}>
              Dismiss
            </button>
          </p>
        )}

        {(Object.entries(conflicts) as [DraftField, Conflict][]).map(([field, conflict]) => (
          <ConflictBanner
            key={field}
            field={field}
            conflict={conflict}
            onResolve={(choice) => channel.resolve(field, choice)}
          />
        ))}

        <FieldLabel htmlFor="draft-title" text="Title" state={channel.fieldState('title')} />
        <input
          id="draft-title"
          maxLength={120}
          value={values.title}
          disabled={!editable}
          onChange={(e) => channel.edit('title', e.target.value)}
          onFocus={() => channel.focus('title')}
          onBlur={() => channel.focus(null)}
        />

        <FieldLabel text="Text" state={channel.fieldState('body')} />
        <RichTextEditor
          label="Draft text"
          value={values.body}
          editable={editable}
          onChange={(html) => channel.edit('body', html)}
          onFocus={() => channel.focus('body')}
          onBlur={() => channel.focus(null)}
        />

        {/* oxlint-disable-next-line jsx-a11y/no-noninteractive-element-interactions -- focus bubbles up from the form controls inside */}
        <fieldset
          className="stack"
          onFocus={() => channel.focus('details')}
          onBlur={() => channel.focus(null)}
          disabled={!editable}
        >
          <legend>
            Details{' '}
            <span className="muted small">({FIELD_TEXT[channel.fieldState('details')]})</span>
          </legend>
          <div className="grid-2">
            <div>
              <label htmlFor="d-community">Community</label>
              <select
                id="d-community"
                value={details.community_id ?? ''}
                onChange={(e) => setDetails({ community_id: e.target.value || null })}
              >
                <option value="">None (general feed)</option>
                {communities.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
                {details.community_id && !selectedCommunity && (
                  <option value={details.community_id}>(a community you are not in)</option>
                )}
              </select>
            </div>
            <div>
              <label htmlFor="d-audience">Who can see it</label>
              <select
                id="d-audience"
                value={details.audience}
                onChange={(e) => setDetails({ audience: e.target.value as Audience })}
              >
                {(Object.keys(AUDIENCE_LABELS) as Audience[]).map((a) => (
                  <option key={a} value={a}>
                    {AUDIENCE_LABELS[a]}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <label htmlFor="d-tags">Tags</label>
          <TagsInput id="d-tags" value={details.tags} onChange={(tags) => setDetails({ tags })} />
          <EventFieldsEditor
            idPrefix="d-"
            value={details}
            onChange={(patch) =>
              setDetails({
                ...patch,
                event_date:
                  patch.event_date === undefined ? details.event_date : patch.event_date || null,
                event_time:
                  patch.event_time === undefined ? details.event_time : patch.event_time || null,
                event_venue:
                  patch.event_venue === undefined ? details.event_venue : patch.event_venue || null,
              })
            }
          />
          <label htmlFor="d-summary">Short summary</label>
          <textarea
            id="d-summary"
            rows={2}
            maxLength={400}
            value={details.summary ?? ''}
            onChange={(e) =>
              setDetails({ summary: e.target.value || null, summary_source: 'author' })
            }
          />
          {details.summary_source === 'ai' && (
            <p className="muted small">Summary from PulseDigest, accepted by an editor.</p>
          )}
        </fieldset>

        {isAuthor ? (
          <div className="stack">
            <ErrorBanner error={publishError} onDismiss={() => setPublishError(null)} />
            <div className="row">
              <button
                type="button"
                className="primary"
                onClick={publish}
                disabled={unsaved || status !== 'live'}
              >
                Publish post
              </button>
              {unsaved && <span className="muted small">Wait until every field is saved.</span>}
            </div>
          </div>
        ) : (
          <p className="muted small">
            Only {draft.author.name} (the author) can publish this draft.
          </p>
        )}

        <details>
          <summary>Preview</summary>
          <div className="card">
            <h2>{values.title || 'Untitled'}</h2>
            <RichTextView html={values.body} />
          </div>
        </details>
      </div>

      <aside className="stack">
        <Coeditors
          draftId={draft.id}
          canManage={isAuthor}
          author={draft.author.name}
          coeditors={draft.coeditors}
        />
        <PulseDigestPanel
          target={{ draft_id: draft.id }}
          disabled={channel.fieldState('body') !== 'saved' || !editable}
          onAccept={(s) =>
            setDetails({
              summary: s.summary,
              summary_source: 'ai',
              is_event: s.is_event,
              event_date: s.event_date ?? details.event_date,
              event_time: s.event_time ?? details.event_time,
              event_venue: s.event_venue ?? details.event_venue,
              tags: [...new Set([...details.tags, ...s.tags])].slice(0, 5),
            })
          }
        />
      </aside>
    </div>
  )
}

function FieldLabel({
  text,
  state,
  htmlFor,
}: {
  text: string
  state: FieldState
  htmlFor?: string
}) {
  const Tag = htmlFor ? 'label' : 'span'
  return (
    <Tag className="label" {...(htmlFor ? { htmlFor } : {})}>
      {text} <span className={`field-state field-${state}`}>{FIELD_TEXT[state]}</span>
    </Tag>
  )
}

function Presence({
  users,
  me,
}: {
  users: { id: string; name: string; editing: DraftField | null }[]
  me?: string
}) {
  return (
    <p className="presence" aria-live="polite">
      <span className="muted small">Here now: </span>
      {users.map((u) => (
        <span
          key={u.id}
          className="avatar"
          title={u.editing ? `Editing ${FIELD_NAMES[u.editing]}` : 'Viewing'}
        >
          {u.name}
          {u.id === me && ' (you)'}
          {u.editing && <em className="small"> · editing {FIELD_NAMES[u.editing]}</em>}
        </span>
      ))}
    </p>
  )
}

function ConflictBanner({
  field,
  conflict,
  onResolve,
}: {
  field: DraftField
  conflict: Conflict
  onResolve: (choice: 'mine' | 'theirs') => void
}) {
  const theirs =
    field === 'details' ? null : field === 'body' ? (
      <RichTextView html={String(conflict.theirs)} />
    ) : (
      <q>{String(conflict.theirs)}</q>
    )
  return (
    <div className="banner banner-warn" role="alert">
      <p>
        <strong>
          {conflict.by ?? 'Someone'} changed the {FIELD_NAMES[field]} while you were editing it.
        </strong>{' '}
        Your version has not been saved. Choose which one to keep:
      </p>
      {theirs && <div className="their-version">Their version: {theirs}</div>}
      <div className="row">
        <button type="button" onClick={() => onResolve('theirs')}>
          Use theirs
        </button>
        <button type="button" className="primary" onClick={() => onResolve('mine')}>
          Keep mine (replace theirs)
        </button>
      </div>
    </div>
  )
}

function Coeditors({
  draftId,
  canManage,
  author,
  coeditors,
}: {
  draftId: string
  canManage: boolean
  author: string
  coeditors: { id: string; name: string }[]
}) {
  const [email, setEmail] = useState('')
  const [message, setMessage] = useState<string | null>(null)

  const invite = async (e: FormEvent) => {
    e.preventDefault()
    setMessage(null)
    try {
      await api(`/api/drafts/${draftId}/coeditors`, { method: 'POST', body: { email } })
      setEmail('')
    } catch (err) {
      setMessage(errorText(err))
    }
  }

  const remove = async (userId: string, name: string) => {
    if (!window.confirm(`Remove ${name}? They will be disconnected at once.`)) return
    try {
      await api(`/api/drafts/${draftId}/coeditors/${userId}`, { method: 'DELETE' })
    } catch (err) {
      setMessage(errorText(err))
    }
  }

  return (
    <section className="card stack" aria-labelledby="coeditors-title">
      <h2 id="coeditors-title" className="h3">
        Editors
      </h2>
      <ul className="plain">
        <li>
          {author} <span className="muted small">(author)</span>
        </li>
        {coeditors.map((c) => (
          <li key={c.id} className="row between">
            <span>{c.name}</span>
            {canManage && (
              <button
                type="button"
                className="link-button small"
                onClick={() => void remove(c.id, c.name)}
              >
                Remove
              </button>
            )}
          </li>
        ))}
      </ul>
      {canManage && (
        <form onSubmit={invite} className="stack">
          <label htmlFor="invite">Invite by campus email</label>
          <input
            id="invite"
            type="email"
            required
            placeholder="ben@unipulse.example"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
          <button type="submit">Invite</button>
        </form>
      )}
      {message && (
        <p className="banner banner-error small" role="alert">
          {message}
        </p>
      )}
    </section>
  )
}
