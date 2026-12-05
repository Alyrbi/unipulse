import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api/client'
import type { Audience, Community, PostList } from '../api/types'
import { AUDIENCE_LABELS } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { PostCard } from '../components/PostCard'
import { ErrorBanner, Loading, Notice } from '../components/ui'

/**
 * The campus feed. The server decides what each user may see; filters only
 * narrow that set further (A1 FR-FEED-02, reach vs. noise).
 */
export function FeedPage() {
  const { user } = useAuth()
  const [params, setParams] = useSearchParams()
  // Results are stored with the query they answer, so a new query shows
  // "Loading" until its own answer arrives (no state reset in the effect).
  const [result, setResult] = useState<{ key: string; data: PostList } | null>(null)
  const [communities, setCommunities] = useState<Community[]>([])
  const [error, setError] = useState<unknown>(null)
  const [search, setSearch] = useState(params.get('q') ?? '')

  const query = {
    q: params.get('q'),
    audience: params.get('audience'),
    community_id: params.get('community_id'),
    tag: params.get('tag'),
    events_only: params.get('events_only') === 'true',
  }
  const key = `${params.toString()}|${user?.id ?? ''}`
  const data = result?.key === key ? result.data : null

  useEffect(() => {
    const p = new URLSearchParams(key.split('|')[0])
    api<PostList>('/api/posts', {
      query: {
        q: p.get('q'),
        audience: p.get('audience'),
        community_id: p.get('community_id'),
        tag: p.get('tag'),
        events_only: p.get('events_only') === 'true',
        limit: 50,
      },
    })
      .then((list) => setResult({ key, data: list }))
      .catch(setError)
  }, [key])

  useEffect(() => {
    if (user)
      api<Community[]>('/api/communities', { query: { mine: true } })
        .then(setCommunities)
        .catch(() => setCommunities([])) // optional list; the page works without it
  }, [user])

  const set = (name: string, value: string | boolean) => {
    const next = new URLSearchParams(params)
    if (value === '' || value === false) next.delete(name)
    else next.set(name, String(value))
    setParams(next)
  }

  return (
    <>
      <div className="row between">
        <h1>Campus feed</h1>
        {user && (
          <Link className="button primary" to="/posts/new">
            New post
          </Link>
        )}
      </div>
      {!user && (
        <Notice>
          You are seeing public posts only. <Link to="/login">Sign in</Link> to see campus and
          community posts.
        </Notice>
      )}

      <form
        className="filters"
        role="search"
        onSubmit={(e) => {
          e.preventDefault()
          set('q', search.trim())
        }}
      >
        <label className="sr-only" htmlFor="q">
          Search
        </label>
        <input
          id="q"
          placeholder="Search posts…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <label className="sr-only" htmlFor="audience">
          Audience
        </label>
        <select
          id="audience"
          value={query.audience ?? ''}
          onChange={(e) => set('audience', e.target.value)}
        >
          <option value="">All audiences</option>
          {(Object.keys(AUDIENCE_LABELS) as Audience[]).map((a) => (
            <option key={a} value={a}>
              {AUDIENCE_LABELS[a]}
            </option>
          ))}
        </select>
        {user && (
          <>
            <label className="sr-only" htmlFor="community">
              Community
            </label>
            <select
              id="community"
              value={query.community_id ?? ''}
              onChange={(e) => set('community_id', e.target.value)}
            >
              <option value="">All my communities</option>
              {communities.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </>
        )}
        <label className="inline">
          <input
            type="checkbox"
            checked={query.events_only}
            onChange={(e) => set('events_only', e.target.checked)}
          />{' '}
          Events only
        </label>
        <button type="submit">Search</button>
        {params.toString() && (
          <button
            type="button"
            className="link-button"
            onClick={() => {
              setSearch('')
              setParams({})
            }}
          >
            Clear filters
          </button>
        )}
      </form>
      {query.tag && (
        <p className="muted">
          Tag: #{query.tag}{' '}
          <button type="button" className="link-button" onClick={() => set('tag', '')}>
            remove
          </button>
        </p>
      )}

      <ErrorBanner error={error} />
      {!data && !error && <Loading />}
      {data && data.items.length === 0 && <p className="muted">No posts match.</p>}
      <div className="stack">
        {data?.items.map((post) => (
          <PostCard key={post.id} post={post} />
        ))}
      </div>
    </>
  )
}
