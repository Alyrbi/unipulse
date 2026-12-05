import type { ReactNode } from 'react'
import { Navigate, NavLink, Route, Routes, useLocation } from 'react-router'
import { useAuth } from './auth/AuthContext'
import { Loading } from './components/ui'
import { CommunitiesPage } from './pages/CommunitiesPage'
import { CommunityPage } from './pages/CommunityPage'
import { DraftEditorPage } from './pages/DraftEditorPage'
import { DraftsPage } from './pages/DraftsPage'
import { FeedPage } from './pages/FeedPage'
import { LoginPage } from './pages/LoginPage'
import { ModerationPage } from './pages/ModerationPage'
import { MyPostsPage } from './pages/MyPostsPage'
import { PostEditorPage } from './pages/PostEditorPage'
import { PostPage } from './pages/PostPage'

function RequireAuth({ children, moderator }: { children: ReactNode; moderator?: boolean }) {
  const { user, loading } = useAuth()
  const location = useLocation()
  if (loading) return <Loading />
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />
  if (moderator && user.role !== 'moderator') return <p>This page is for moderators.</p>
  return <>{children}</>
}

function Header() {
  const { user, logout } = useAuth()
  return (
    <header className="topbar">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <NavLink to="/" className="brand">
        UniPulse
      </NavLink>
      <nav aria-label="Main">
        <NavLink to="/" end>
          Feed
        </NavLink>
        {user && (
          <>
            <NavLink to="/communities">Communities</NavLink>
            <NavLink to="/drafts">Shared drafts</NavLink>
            <NavLink to="/mine">My posts</NavLink>
            {user.role === 'moderator' && <NavLink to="/moderation">Moderation</NavLink>}
          </>
        )}
      </nav>
      <div className="session">
        {user ? (
          <>
            <span className="muted small">
              {user.name} · {user.role}
            </span>
            <button type="button" className="link-button" onClick={() => void logout()}>
              Sign out
            </button>
          </>
        ) : (
          <NavLink to="/login">Sign in</NavLink>
        )}
      </div>
    </header>
  )
}

/** Routes and page layout. */
export default function App() {
  const auth = (page: ReactNode) => <RequireAuth>{page}</RequireAuth>
  return (
    <>
      <Header />
      <main id="main" className="container">
        <Routes>
          <Route path="/" element={<FeedPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/posts/new" element={auth(<PostEditorPage />)} />
          <Route path="/posts/:postId" element={<PostPage />} />
          <Route path="/posts/:postId/edit" element={auth(<PostEditorPage />)} />
          <Route path="/communities" element={auth(<CommunitiesPage />)} />
          <Route path="/communities/:communityId" element={auth(<CommunityPage />)} />
          <Route path="/drafts" element={auth(<DraftsPage />)} />
          <Route path="/drafts/:draftId" element={auth(<DraftEditorPage />)} />
          <Route path="/mine" element={auth(<MyPostsPage />)} />
          <Route
            path="/moderation"
            element={
              <RequireAuth moderator>
                <ModerationPage />
              </RequireAuth>
            }
          />
          <Route path="*" element={<p>Page not found.</p>} />
        </Routes>
      </main>
    </>
  )
}
