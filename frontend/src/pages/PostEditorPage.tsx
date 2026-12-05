import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate, useParams } from 'react-router'
import { api } from '../api/client'
import type { Audience, Community, Post } from '../api/types'
import { AUDIENCE_LABELS } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { PulseDigestPanel } from '../components/PulseDigestPanel'
import { RichTextEditor } from '../components/RichTextEditor'
import { ErrorBanner, Loading, Notice, TagsInput } from '../components/ui'

interface Form {
  title: string
  body_html: string
  audience: Audience
  community_id: string
  tags: string[]
  is_event: boolean
  event_date: string
  event_time: string
  event_venue: string
  summary: string
  summary_source: 'ai' | 'author' | null
}

const EMPTY: Form = {
  title: '',
  body_html: '',
  audience: 'campus',
  community_id: '',
  tags: [],
  is_event: false,
  event_date: '',
  event_time: '',
  event_venue: '',
  summary: '',
  summary_source: null,
}

/** Write a new post or edit one of your own. */
export function PostEditorPage() {
  const { postId } = useParams()
  const { user } = useAuth()
  const navigate = useNavigate()
  const [form, setForm] = useState<Form | null>(postId ? null : EMPTY)
  const [communities, setCommunities] = useState<Community[]>([])
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api<Community[]>('/api/communities', { query: { mine: true } })
      .then(setCommunities)
      .catch(() => setCommunities([])) // optional list; the page works without it
    if (!postId) return
    api<Post>(`/api/posts/${postId}`)
      .then((p) =>
        setForm({
          title: p.title,
          body_html: p.body_html,
          audience: p.audience,
          community_id: p.community?.id ?? '',
          tags: p.tags,
          is_event: p.is_event,
          event_date: p.event_date ?? '',
          event_time: p.event_time ?? '',
          event_venue: p.event_venue ?? '',
          summary: p.summary ?? '',
          summary_source: p.summary_source,
        }),
      )
      .catch(setError)
  }, [postId])

  if (!form) return error ? <ErrorBanner error={error} /> : <Loading />

  const update = (patch: Partial<Form>) => setForm({ ...form, ...patch })
  const selectedCommunity = communities.find((c) => c.id === form.community_id)
  const canPublic = user?.role === 'faculty' || selectedCommunity?.my_role === 'admin'

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    const body = {
      title: form.title,
      body_html: form.body_html,
      audience: form.audience,
      tags: form.tags,
      is_event: form.is_event,
      event_date: form.is_event ? form.event_date || null : null,
      event_time: form.is_event ? form.event_time || null : null,
      event_venue: form.is_event ? form.event_venue || null : null,
      summary: form.summary.trim() || null,
      summary_source: form.summary.trim() ? (form.summary_source ?? 'author') : null,
      ...(postId ? {} : { community_id: form.community_id || null }),
    }
    try {
      const saved = await api<Post>(postId ? `/api/posts/${postId}` : '/api/posts', {
        method: postId ? 'PATCH' : 'POST',
        body,
      })
      navigate(`/posts/${saved.id}`)
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="editor-layout">
      <form onSubmit={submit} className="stack">
        <h1>{postId ? 'Edit post' : 'New post'}</h1>
        <ErrorBanner error={error} onDismiss={() => setError(null)} />

        <label htmlFor="title">Title</label>
        <input
          id="title"
          required
          minLength={3}
          maxLength={120}
          value={form.title}
          onChange={(e) => update({ title: e.target.value })}
        />

        <span className="label" id="body-label">
          Body
        </span>
        <RichTextEditor
          label="Post body"
          value={form.body_html}
          onChange={(html) => update({ body_html: html })}
        />

        <div className="grid-2">
          <div>
            <label htmlFor="community">Community</label>
            <select
              id="community"
              value={form.community_id}
              disabled={Boolean(postId)}
              onChange={(e) => update({ community_id: e.target.value })}
            >
              <option value="">None (general feed)</option>
              {communities.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="audience">Who can see it</label>
            <select
              id="audience"
              value={form.audience}
              onChange={(e) => update({ audience: e.target.value as Audience })}
            >
              {(Object.keys(AUDIENCE_LABELS) as Audience[]).map((a) => (
                <option
                  key={a}
                  value={a}
                  disabled={
                    (a === 'faculty_only' && user?.role !== 'faculty') ||
                    (a === 'public' && !canPublic) ||
                    (a === 'community' && !form.community_id)
                  }
                >
                  {AUDIENCE_LABELS[a]}
                </option>
              ))}
            </select>
          </div>
        </div>
        <p className="muted small">
          Public posts need faculty or a community admin; faculty-only posts need faculty. The
          server enforces these rules too.
        </p>

        <label htmlFor="tags">Tags</label>
        <TagsInput id="tags" value={form.tags} onChange={(tags) => update({ tags })} />

        <EventFieldsEditor value={form} onChange={(patch) => update(patch)} />

        <label htmlFor="summary">Short summary (optional, shown in the feed)</label>
        <textarea
          id="summary"
          rows={2}
          maxLength={400}
          value={form.summary}
          onChange={(e) => update({ summary: e.target.value, summary_source: 'author' })}
        />
        {form.summary_source === 'ai' && (
          <p className="muted small">This summary came from PulseDigest and you accepted it.</p>
        )}

        <div className="row">
          <button type="submit" className="primary" disabled={busy}>
            {busy ? 'Saving…' : postId ? 'Save changes' : 'Publish'}
          </button>
          <button type="button" onClick={() => navigate(-1)}>
            Cancel
          </button>
        </div>
      </form>

      <aside>
        {postId ? (
          <PulseDigestPanel
            target={{ post_id: postId }}
            onAccept={(s) =>
              update({
                summary: s.summary,
                summary_source: 'ai',
                is_event: s.is_event,
                event_date: s.event_date ?? form.event_date,
                event_time: s.event_time ?? form.event_time,
                event_venue: s.event_venue ?? form.event_venue,
                tags: [...new Set([...form.tags, ...s.tags])].slice(0, 5),
              })
            }
          />
        ) : (
          <Notice>
            PulseDigest works on saved text: publish first and use it from “Edit”, or write in a
            shared draft.
          </Notice>
        )}
      </aside>
    </div>
  )
}

/** Event checkbox and date/time/venue inputs (shared with the draft editor). */
export function EventFieldsEditor({
  value,
  onChange,
  idPrefix = '',
}: {
  value: {
    is_event: boolean
    event_date: string | null
    event_time: string | null
    event_venue: string | null
  }
  onChange: (patch: {
    is_event?: boolean
    event_date?: string
    event_time?: string
    event_venue?: string
  }) => void
  idPrefix?: string
}) {
  return (
    <fieldset>
      <legend>
        <label className="inline">
          <input
            type="checkbox"
            checked={value.is_event}
            onChange={(e) => onChange({ is_event: e.target.checked })}
          />{' '}
          This is an event
        </label>
      </legend>
      {value.is_event && (
        <div className="grid-3">
          <div>
            <label htmlFor={`${idPrefix}date`}>Date</label>
            <input
              id={`${idPrefix}date`}
              type="date"
              value={value.event_date ?? ''}
              onChange={(e) => onChange({ event_date: e.target.value })}
            />
          </div>
          <div>
            <label htmlFor={`${idPrefix}time`}>Time</label>
            <input
              id={`${idPrefix}time`}
              type="time"
              value={value.event_time ?? ''}
              onChange={(e) => onChange({ event_time: e.target.value })}
            />
          </div>
          <div>
            <label htmlFor={`${idPrefix}venue`}>Venue</label>
            <input
              id={`${idPrefix}venue`}
              maxLength={120}
              value={value.event_venue ?? ''}
              onChange={(e) => onChange({ event_venue: e.target.value })}
            />
          </div>
        </div>
      )}
    </fieldset>
  )
}
