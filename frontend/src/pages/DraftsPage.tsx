import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { api } from '../api/client'
import type { Draft, DraftSummary } from '../api/types'
import { ErrorBanner, Loading } from '../components/ui'
import { timeAgo } from '../lib/format'

/** Drafts you wrote or were invited to co-edit. */
export function DraftsPage() {
  const navigate = useNavigate()
  const [drafts, setDrafts] = useState<DraftSummary[] | null>(null)
  const [error, setError] = useState<unknown>(null)

  useEffect(() => {
    api<DraftSummary[]>('/api/drafts').then(setDrafts).catch(setError)
  }, [])

  const create = async () => {
    try {
      const draft = await api<Draft>('/api/drafts', { method: 'POST', body: { title: '' } })
      navigate(`/drafts/${draft.id}`)
    } catch (err) {
      setError(err)
    }
  }

  return (
    <>
      <div className="row between">
        <h1>Shared drafts</h1>
        <button type="button" className="primary" onClick={create}>
          New draft
        </button>
      </div>
      <p className="muted">
        Write announcements together in real time. Invite co-editors from inside a draft.
      </p>
      <ErrorBanner error={error} />
      {!drafts && !error && <Loading />}
      {drafts?.length === 0 && <p className="muted">No drafts yet.</p>}
      <ul className="plain stack">
        {drafts?.map((d) => (
          <li key={d.id} className="card row between">
            <span>
              <Link to={`/drafts/${d.id}`}>{d.title || 'Untitled draft'}</Link>
              <span className="muted small">
                {' '}
                · {d.is_author ? 'yours' : `by ${d.author.name}`} · updated {timeAgo(d.updated_at)}
              </span>
            </span>
            {d.status === 'published' && <span className="badge">published</span>}
          </li>
        ))}
      </ul>
    </>
  )
}
