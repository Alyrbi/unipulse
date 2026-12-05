import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link } from 'react-router'
import { api } from '../api/client'
import type { Community } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { ErrorBanner, Loading } from '../components/ui'

/** Browse, search, join and (faculty/moderators) create communities. */
export function CommunitiesPage() {
  const { user } = useAuth()
  const [items, setItems] = useState<Community[] | null>(null)
  const [q, setQ] = useState('')
  const [error, setError] = useState<unknown>(null)

  const load = useCallback((search = '') => {
    api<Community[]>('/api/communities', { query: { q: search } })
      .then(setItems)
      .catch(setError)
  }, [])
  useEffect(() => load(), [load])

  const act = async (community: Community, action: 'join' | 'leave') => {
    setError(null)
    try {
      await api(`/api/communities/${community.id}/${action}`, { method: 'POST' })
      load(q)
    } catch (err) {
      setError(err)
    }
  }

  return (
    <>
      <h1>Communities</h1>
      <form
        className="filters"
        role="search"
        onSubmit={(e) => {
          e.preventDefault()
          load(q)
        }}
      >
        <label className="sr-only" htmlFor="cq">
          Search communities
        </label>
        <input
          id="cq"
          placeholder="Search communities…"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
        <button type="submit">Search</button>
      </form>
      <ErrorBanner error={error} onDismiss={() => setError(null)} />
      {!items && <Loading />}
      <ul className="plain stack">
        {items?.map((c) => (
          <li key={c.id} className="card row between">
            <div>
              <h2 className="h3">
                <Link to={`/communities/${c.id}`}>{c.name}</Link>
              </h2>
              <p className="muted small">
                {c.type} · {c.member_count} members ·{' '}
                {c.join_policy === 'open' ? 'anyone can join' : 'invite only'}
                {c.my_role && ` · you are ${c.my_role === 'admin' ? 'an admin' : 'a member'}`}
              </p>
              <p>{c.description}</p>
            </div>
            {c.my_role ? (
              <button type="button" onClick={() => void act(c, 'leave')}>
                Leave
              </button>
            ) : c.join_policy === 'open' ? (
              <button type="button" className="primary" onClick={() => void act(c, 'join')}>
                Join
              </button>
            ) : null}
          </li>
        ))}
      </ul>
      {(user?.role === 'faculty' || user?.role === 'moderator') && (
        <CreateCommunity onCreated={() => load()} />
      )}
    </>
  )
}

function CreateCommunity({ onCreated }: { onCreated: () => void }) {
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [type, setType] = useState('club')
  const [policy, setPolicy] = useState('open')
  const [error, setError] = useState<unknown>(null)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setError(null)
    try {
      await api('/api/communities', {
        method: 'POST',
        body: { name, description, type, join_policy: policy },
      })
      setName('')
      setDescription('')
      onCreated()
    } catch (err) {
      setError(err)
    }
  }

  return (
    <form onSubmit={submit} className="card stack">
      <h2 className="h3">Create a community</h2>
      <ErrorBanner error={error} />
      <label htmlFor="cname">Name</label>
      <input
        id="cname"
        required
        minLength={3}
        maxLength={100}
        value={name}
        onChange={(e) => setName(e.target.value)}
      />
      <label htmlFor="cdesc">Description</label>
      <input
        id="cdesc"
        maxLength={500}
        value={description}
        onChange={(e) => setDescription(e.target.value)}
      />
      <div className="grid-2">
        <div>
          <label htmlFor="ctype">Type</label>
          <select id="ctype" value={type} onChange={(e) => setType(e.target.value)}>
            <option value="club">Club</option>
            <option value="department">Department</option>
            <option value="interest">Interest group</option>
          </select>
        </div>
        <div>
          <label htmlFor="cpolicy">Joining</label>
          <select id="cpolicy" value={policy} onChange={(e) => setPolicy(e.target.value)}>
            <option value="open">Anyone can join</option>
            <option value="invite_only">Invite only</option>
          </select>
        </div>
      </div>
      <div>
        <button type="submit" className="primary">
          Create
        </button>
      </div>
    </form>
  )
}
