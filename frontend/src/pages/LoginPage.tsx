import { useState } from 'react'
import type { FormEvent } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router'
import { useAuth } from '../auth/AuthContext'
import { ErrorBanner } from '../components/ui'

// Fictional accounts created by `uv run python -m app.seed` (see README).
const DEMO_ACCOUNTS = [
  ['amira@unipulse.example', 'Student · Robotics admin'],
  ['ben@unipulse.example', 'Student · Robotics member'],
  ['chloe@unipulse.example', 'Student'],
  ['farah@unipulse.example', 'Faculty · CS admin'],
  ['sam@unipulse.example', 'Moderator'],
] as const
const DEMO_PASSWORD = 'unipulse-demo'

/** Sign-in form. */
export function LoginPage() {
  const { user, login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)

  const from = (location.state as { from?: string } | null)?.from ?? '/'
  if (user) return <Navigate to={from} replace />

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await login(email, password)
      navigate(from, { replace: true })
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="narrow">
      <h1>Sign in</h1>
      <form onSubmit={submit} className="card stack">
        <ErrorBanner error={error} />
        <label htmlFor="email">Campus email</label>
        <input
          id="email"
          type="email"
          autoComplete="username"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
        <label htmlFor="password">Password</label>
        <input
          id="password"
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <button className="primary" type="submit" disabled={busy}>
          {busy ? 'Signing in…' : 'Sign in'}
        </button>
      </form>

      <section className="card">
        <h2 className="h3">Demo accounts</h2>
        <p className="muted small">
          Fictional users from the seed script. Password for all: <code>{DEMO_PASSWORD}</code>. Tip:
          sign in as a different user in a second tab to try live co-editing.
        </p>
        <ul className="plain">
          {DEMO_ACCOUNTS.map(([address, description]) => (
            <li key={address}>
              <button
                type="button"
                className="link-button"
                onClick={() => {
                  setEmail(address)
                  setPassword(DEMO_PASSWORD)
                }}
              >
                {address}
              </button>{' '}
              <span className="muted small">{description}</span>
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}
