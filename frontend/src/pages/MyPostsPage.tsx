import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { PostList } from '../api/types'
import { PostCard } from '../components/PostCard'
import { ErrorBanner, Loading } from '../components/ui'

/** The user's own posts in every moderation state, so quarantines are visible. */
export function MyPostsPage() {
  const [data, setData] = useState<PostList | null>(null)
  const [error, setError] = useState<unknown>(null)

  useEffect(() => {
    api<PostList>('/api/posts', { query: { mine: true, limit: 50 } })
      .then(setData)
      .catch(setError)
  }, [])

  return (
    <>
      <h1>My posts</h1>
      <p className="muted">
        Quarantined or removed posts appear here with their status. Open one to appeal.
      </p>
      <ErrorBanner error={error} />
      {!data && !error && <Loading />}
      {data?.items.length === 0 && <p className="muted">You have not posted yet.</p>}
      <div className="stack">
        {data?.items.map((p) => (
          <PostCard key={p.id} post={p} />
        ))}
      </div>
    </>
  )
}
