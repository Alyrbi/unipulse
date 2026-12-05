import { useEffect, useState } from 'react'
import { api, errorText } from '../api/client'
import type { AIStatus, DigestSuggestion } from '../api/types'

export interface AcceptedDigest {
  summary: string
  is_event: boolean
  event_date: string | null
  event_time: string | null
  event_venue: string | null
  tags: string[]
}

interface Props {
  target: { draft_id: string } | { post_id: string }
  /** Called only when the author explicitly accepts the (edited) suggestion. */
  onAccept: (accepted: AcceptedDigest) => void
  disabled?: boolean
}

/**
 * PulseDigest: ask the backend for a summary + event details suggestion.
 *
 * "AI drafts, human verifies": the suggestion is shown in editable fields,
 * along with anything the server's checks removed, and nothing is saved until
 * the author presses Accept. Accepted values then go through the normal save
 * path and its validation.
 */
export function PulseDigestPanel({ target, onAccept, disabled }: Props) {
  const [status, setStatus] = useState<AIStatus | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [suggestion, setSuggestion] = useState<DigestSuggestion | null>(null)
  const [edited, setEdited] = useState<AcceptedDigest | null>(null)

  useEffect(() => {
    api<AIStatus>('/api/ai/status')
      .then(setStatus)
      .catch(() => setStatus(null))
  }, [])

  const ask = async () => {
    setBusy(true)
    setError(null)
    setSuggestion(null)
    try {
      const result = await api<DigestSuggestion>('/api/ai/pulsedigest', {
        method: 'POST',
        body: target,
      })
      setSuggestion(result)
      setEdited({
        summary: result.summary,
        is_event: result.is_event,
        event_date: result.event_date,
        event_time: result.event_time,
        event_venue: result.event_venue,
        tags: result.tags,
      })
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  const unavailable = status !== null && !status.available

  return (
    <section className="ai-panel" aria-labelledby="ai-title">
      <h3 id="ai-title">
        PulseDigest <span className="muted small">AI summary &amp; event details</span>
      </h3>
      <p className="muted small">
        Uses only the saved title and text. You review and edit the result before anything is saved.
      </p>
      <button
        type="button"
        onClick={ask}
        disabled={busy || disabled || unavailable}
        title={unavailable ? status?.message : undefined}
      >
        {busy ? 'Asking the AI…' : 'Suggest summary'}
      </button>
      {unavailable && <p className="muted small">{status?.message}</p>}
      {busy && (
        <p className="muted small" role="status">
          This can take a few seconds.
        </p>
      )}
      {error && (
        <p className="banner banner-error" role="alert">
          {error}
        </p>
      )}

      {suggestion && edited && (
        <div className="ai-suggestion">
          <label htmlFor="ai-summary">Suggested summary (edit if needed)</label>
          <textarea
            id="ai-summary"
            rows={3}
            maxLength={400}
            value={edited.summary}
            onChange={(e) => setEdited({ ...edited, summary: e.target.value })}
          />
          <div className="grid-3">
            <div>
              <label htmlFor="ai-date">Date</label>
              <input
                id="ai-date"
                type="date"
                value={edited.event_date ?? ''}
                onChange={(e) => setEdited({ ...edited, event_date: e.target.value || null })}
              />
            </div>
            <div>
              <label htmlFor="ai-time">Time</label>
              <input
                id="ai-time"
                type="time"
                value={edited.event_time ?? ''}
                onChange={(e) => setEdited({ ...edited, event_time: e.target.value || null })}
              />
            </div>
            <div>
              <label htmlFor="ai-venue">Venue</label>
              <input
                id="ai-venue"
                value={edited.event_venue ?? ''}
                maxLength={120}
                onChange={(e) => setEdited({ ...edited, event_venue: e.target.value || null })}
              />
            </div>
          </div>
          <label className="inline">
            <input
              type="checkbox"
              checked={edited.is_event}
              onChange={(e) => setEdited({ ...edited, is_event: e.target.checked })}
            />{' '}
            This is an event
          </label>
          <p className="small">Suggested tags: {edited.tags.join(', ') || 'none'}</p>
          {suggestion.removed.length > 0 && (
            <div className="banner banner-warn small">
              <strong>Changed by the checks:</strong>
              <ul>
                {suggestion.removed.map((r) => (
                  <li key={`${r.field}-${r.value}`}>
                    {r.field.replace('event_', '')} “{r.value}”: {r.reason}
                  </li>
                ))}
              </ul>
            </div>
          )}
          <p className="muted small">Generated by {suggestion.model}. Check it before accepting.</p>
          <div className="row">
            <button
              type="button"
              className="primary"
              disabled={edited.summary.trim().length < 3}
              onClick={() => {
                onAccept({ ...edited, summary: edited.summary.trim() })
                setSuggestion(null)
              }}
            >
              Accept
            </button>
            <button type="button" onClick={() => setSuggestion(null)}>
              Discard
            </button>
          </div>
        </div>
      )}
    </section>
  )
}
