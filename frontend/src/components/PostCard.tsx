import { Link } from 'react-router'
import type { Post } from '../api/types'
import { AudienceBadge, EventBadge, PostMeta, StatusBadge } from './ui'

/** A post in a list: title, summary (or excerpt), event badge and counts. */
export function PostCard({ post }: { post: Post }) {
  const excerpt = post.body_html
    .replace(/<[^>]+>/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
  return (
    <article className="card post-card">
      <div className="row between">
        <h2 className="h3">
          <Link to={`/posts/${post.id}`}>{post.title}</Link>
        </h2>
        <span>
          <StatusBadge status={post.status} /> <AudienceBadge audience={post.audience} />
        </span>
      </div>
      <PostMeta post={post} />
      <EventBadge event={post} />
      {post.summary ? (
        <p className="summary">
          {post.summary}
          {post.summary_source === 'ai' && (
            <span
              className="badge badge-ai"
              title="Summary suggested by PulseDigest and accepted by the author"
            >
              AI-assisted
            </span>
          )}
        </p>
      ) : (
        <p className="excerpt">{excerpt.length > 220 ? `${excerpt.slice(0, 220)}…` : excerpt}</p>
      )}
      <p className="meta">
        {post.tags.map((t) => (
          <span key={t} className="tag">
            #{t}
          </span>
        ))}
        <span>💬 {post.comment_count}</span>
        {post.is_event && <span>✅ {post.rsvp_counts.attending} going</span>}
      </p>
    </article>
  )
}
