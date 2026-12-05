import DOMPurify from 'dompurify'
import { useMemo } from 'react'

// Same allow-list as the backend (backend/app/services/rich_text.py).
const ALLOWED_TAGS = [
  'p', 'br', 'h1', 'h2', 'h3', 'strong', 'b', 'em', 'i', 'u', 's',
  'ul', 'ol', 'li', 'a', 'blockquote', 'code', 'pre', 'hr',
] // prettier-ignore
const ALLOWED_URI = /^(?:https?:|mailto:)/i

// Every surviving link opens in a new tab without access to this page
// (prevents reverse tabnabbing), whatever attributes the stored HTML had.
DOMPurify.addHook('afterSanitizeAttributes', (node) => {
  if (node.tagName === 'A' && node.hasAttribute('href')) {
    node.setAttribute('target', '_blank')
    node.setAttribute('rel', 'noopener noreferrer nofollow ugc')
  }
})

/**
 * Display stored rich text.
 *
 * The backend already sanitises with nh3 before saving; DOMPurify here is a
 * second, independent layer so a bug in one sanitiser alone cannot lead to
 * script running in a reader's browser.
 */
export function RichTextView({ html, className }: { html: string; className?: string }) {
  const clean = useMemo(
    () =>
      DOMPurify.sanitize(html, {
        ALLOWED_TAGS,
        ALLOWED_ATTR: ['href', 'title'],
        ALLOWED_URI_REGEXP: ALLOWED_URI,
      }),
    [html],
  )
  return (
    <div className={`rich-text ${className ?? ''}`} dangerouslySetInnerHTML={{ __html: clean }} />
  )
}
