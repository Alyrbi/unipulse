/** TypeScript mirror of the backend's response models (backend/app/schemas.py). */

export type Role = 'student' | 'faculty' | 'moderator'
export type Audience = 'public' | 'campus' | 'community' | 'faculty_only'
export type PostStatus = 'published' | 'quarantined' | 'removed'
export type RsvpStatus = 'attending' | 'maybe' | 'declined'
export type MemberRole = 'admin' | 'member'
export type FlagReason = 'spam' | 'harassment' | 'policy_violation' | 'misinformation'
export type DraftField = 'title' | 'body' | 'details'

export interface UserPublic {
  id: string
  name: string
  role: Role
  department: string | null
}

export interface UserMe extends UserPublic {
  email: string
  is_suspended: boolean
}

export interface UserLookup extends UserPublic {
  email: string
}

export interface TokenResponse {
  access_token: string
  token_type: 'bearer'
  user: UserMe
}

export interface CommunityRef {
  id: string
  name: string
}

export interface Community {
  id: string
  name: string
  description: string
  type: 'club' | 'department' | 'interest'
  join_policy: 'open' | 'invite_only'
  member_count: number
  my_role: MemberRole | null
  created_at: string
}

export interface Member {
  user: UserPublic
  role: MemberRole
  joined_at: string
}

export interface CommunityDetail extends Community {
  members: Member[] | null
}

export interface RsvpCounts {
  attending: number
  maybe: number
  declined: number
}

export interface Appeal {
  id: string
  post_id: string
  status: 'pending' | 'approved' | 'rejected'
  justification: string
  decision_note: string | null
  created_at: string
  decided_at: string | null
}

export interface EventFields {
  is_event: boolean
  event_date: string | null
  event_time: string | null
  event_venue: string | null
}

export interface Post extends EventFields {
  id: string
  title: string
  body_html: string
  audience: Audience
  status: PostStatus
  community: CommunityRef | null
  author: UserPublic
  tags: string[]
  summary: string | null
  summary_source: 'ai' | 'author' | null
  created_at: string
  updated_at: string
  edited: boolean
  comment_count: number
  rsvp_counts: RsvpCounts
  my_rsvp: RsvpStatus | null
  can_edit: boolean
  can_delete: boolean
  appeal: Appeal | null
  appeal_deadline: string | null
  can_appeal: boolean
}

export interface PostList {
  items: Post[]
  total: number
}

export interface Comment {
  id: string
  author: UserPublic
  body: string | null
  status: 'visible' | 'removed'
  created_at: string
  can_remove: boolean
}

export interface Flag {
  id: string
  reason: FlagReason
  note: string | null
  status: 'open' | 'dismissed' | 'upheld'
  reporter: UserPublic
  created_at: string
}

export interface QueueItem {
  post: Post
  open_flag_count: number
  flags: Flag[]
}

export interface AppealQueueItem extends Appeal {
  post: Post
}

export interface AuditEntry {
  id: string
  created_at: string
  actor: UserPublic | null
  action: string
  target_type: string
  target_id: string
  details: Record<string, unknown>
}

export interface DraftDetails extends EventFields {
  audience: Audience
  community_id: string | null
  tags: string[]
  summary: string | null
  summary_source: 'ai' | 'author' | null
}

export interface Draft {
  id: string
  author: UserPublic
  status: 'open' | 'published'
  title: string
  body_html: string
  details: DraftDetails
  versions: Record<DraftField, number>
  coeditors: UserPublic[]
  published_post_id: string | null
  updated_at: string
  can_manage: boolean
}

export interface DraftSummary {
  id: string
  title: string
  status: 'open' | 'published'
  author: UserPublic
  updated_at: string
  is_author: boolean
}

export interface DigestSuggestion extends EventFields {
  summary: string
  tags: string[]
  removed: { field: string; value: string; reason: string }[]
  model: string
}

export interface AIStatus {
  configured: boolean
  model: string | null
  available: boolean
  message: string
}

export const AUDIENCE_LABELS: Record<Audience, string> = {
  public: 'Public (anyone)',
  campus: 'Campus (signed-in users)',
  community: 'Community members',
  faculty_only: 'Faculty only',
}

export const FLAG_REASONS: Record<FlagReason, string> = {
  spam: 'Spam',
  harassment: 'Harassment',
  policy_violation: 'Policy violation',
  misinformation: 'Misinformation',
}

export interface PublishResult {
  post_id: string
}
