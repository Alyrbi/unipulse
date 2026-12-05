import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { useParams } from 'react-router'
import { api } from '../api/client'
import type { CommunityDetail, MemberRole, PostList } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { PostCard } from '../components/PostCard'
import { ErrorBanner, Loading } from '../components/ui'

/** A community: its posts, and for members the member list and admin tools. */
export function CommunityPage() {
  const { communityId = '' } = useParams()
  const { user } = useAuth()
  const [community, setCommunity] = useState<CommunityDetail | null>(null)
  const [posts, setPosts] = useState<PostList | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [email, setEmail] = useState('')

  const load = useCallback(() => {
    api<CommunityDetail>(`/api/communities/${communityId}`).then(setCommunity).catch(setError)
    api<PostList>('/api/posts', { query: { community_id: communityId, limit: 50 } })
      .then(setPosts)
      .catch(setError)
  }, [communityId])
  useEffect(load, [load])

  if (!community) return error ? <ErrorBanner error={error} /> : <Loading />
  const isAdmin = community.my_role === 'admin'

  const run = async (request: Promise<unknown>) => {
    setError(null)
    try {
      await request
      load()
    } catch (err) {
      setError(err)
    }
  }

  const add = (e: FormEvent) => {
    e.preventDefault()
    void run(
      api(`/api/communities/${community.id}/members`, { method: 'POST', body: { email } }),
    ).then(() => setEmail(''))
  }

  return (
    <div className="editor-layout">
      <div className="stack">
        <h1>{community.name}</h1>
        <p className="muted">
          {community.type} · {community.member_count} members ·{' '}
          {community.join_policy === 'open' ? 'anyone can join' : 'invite only'}
        </p>
        <p>{community.description}</p>
        <ErrorBanner error={error} onDismiss={() => setError(null)} />
        <h2 className="h3">Posts you can see</h2>
        {posts?.items.length === 0 && <p className="muted">No posts visible to you.</p>}
        {posts?.items.map((p) => (
          <PostCard key={p.id} post={p} />
        ))}
      </div>

      <aside className="stack">
        {community.members ? (
          <section className="card stack" aria-labelledby="members-title">
            <h2 id="members-title" className="h3">
              Members
            </h2>
            <ul className="plain stack">
              {community.members.map((m) => (
                <li key={m.user.id} className="row between">
                  <span>
                    {m.user.name} <span className="muted small">{m.role}</span>
                  </span>
                  {isAdmin && m.user.id !== user?.id && (
                    <span className="row">
                      <button
                        type="button"
                        className="link-button small"
                        onClick={() =>
                          void run(
                            api(`/api/communities/${community.id}/members/${m.user.id}`, {
                              method: 'PATCH',
                              body: {
                                role: (m.role === 'admin' ? 'member' : 'admin') as MemberRole,
                              },
                            }),
                          )
                        }
                      >
                        {m.role === 'admin' ? 'Make member' : 'Make admin'}
                      </button>
                      <button
                        type="button"
                        className="link-button small"
                        onClick={() =>
                          void run(
                            api(`/api/communities/${community.id}/members/${m.user.id}`, {
                              method: 'DELETE',
                            }),
                          )
                        }
                      >
                        Remove
                      </button>
                    </span>
                  )}
                </li>
              ))}
            </ul>
            {isAdmin && (
              <form onSubmit={add} className="stack">
                <label htmlFor="add-member">Add member by email</label>
                <input
                  id="add-member"
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
                <button type="submit">Add</button>
              </form>
            )}
          </section>
        ) : (
          <p className="muted small">Join to see the member list and community-only posts.</p>
        )}
      </aside>
    </div>
  )
}
