/** Formatting helpers shared by pages and components. */

import type { EventFields } from '../api/types'

/** "Fri 12 Dec 2026 · 14:00 · Engineering Lab 3" */
export function formatEvent(e: EventFields): string {
  const parts: string[] = []
  if (e.event_date) {
    const d = new Date(`${e.event_date}T00:00:00`)
    parts.push(
      d.toLocaleDateString(undefined, {
        weekday: 'short',
        day: 'numeric',
        month: 'short',
        year: 'numeric',
      }),
    )
  }
  if (e.event_time) parts.push(e.event_time)
  if (e.event_venue) parts.push(e.event_venue)
  return parts.join(' · ') || 'Details to be announced'
}

/** Relative time for recent items, a date for older ones. */
export function timeAgo(iso: string): string {
  const seconds = Math.round((Date.now() - new Date(iso).getTime()) / 1000)
  if (seconds < 60) return 'just now'
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${minutes} min ago`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours} h ago`
  return new Date(iso).toLocaleDateString()
}

/** Comma-separated text to tags, normalised the same way as the backend. */
export function parseTags(text: string): string[] {
  const tags = text
    .split(',')
    .map((t) =>
      t
        .trim()
        .toLowerCase()
        .replace(/[^a-z0-9-]+/g, '-')
        .replace(/^-+|-+$/g, ''),
    )
    .filter(Boolean)
  return [...new Set(tags)].slice(0, 5)
}
