/** أنواع بيانات وحدة الحوكمة — تطابق app/modules/governance/schemas.py بالباك-إند. */

export type GovEntityType = 'committee' | 'user' | 'department'

export interface GovEntity {
  entity_id: string
  entity_type: GovEntityType
  name_ar: string
  committee_id: string | null
  user_id: string | null
  department_id: string | null
  is_active: boolean
  created_at: string
}

export interface GovEntityCreatePayload {
  entity_type: GovEntityType
  committee_id?: string
  user_id?: string
  department_id?: string
  name_ar?: string
}

export interface GovEntityUpdatePayload {
  name_ar?: string
  is_active?: boolean
  user_id?: string
}

export interface GovEntityBrief {
  entity_id: string
  entity_type: GovEntityType
  name_ar: string
}

export interface GovRoutingRule {
  rule_id: string
  from_entity: GovEntityBrief
  to_entity: GovEntityBrief
  allow_task: boolean
  allow_decision: boolean
  is_active: boolean
  created_at: string
}

export interface GovRoutingRuleCreatePayload {
  from_entity_id: string
  to_entity_id: string
  allow_task: boolean
  allow_decision: boolean
}

export interface GovRoutingRuleUpdatePayload {
  allow_task?: boolean
  allow_decision?: boolean
  is_active?: boolean
}

export const GOV_ENTITY_TYPE_LABEL: Record<GovEntityType, string> = {
  committee: 'لجنة دائمة',
  user: 'شخص',
  department: 'إدارة',
}

// ------------------------------------------------------------ المرحلة 2: مهام الجهات

export type GovTaskStatus = 'todo' | 'in_progress' | 'on_hold' | 'completed'
export type GovTaskPriority = 'low' | 'medium' | 'high'

export interface GovPerson {
  user_id: string
  full_name: string
}

/** مهمة جهة: من (الجهة + المرسل) ← إلى (الجهة + المسؤول). */
export interface GovTask {
  task_id: string
  title: string
  description: string | null
  priority: GovTaskPriority
  status: GovTaskStatus
  start_date: string | null
  end_date: string | null
  from_entity: GovEntityBrief
  to_entity: GovEntityBrief
  sender: GovPerson | null
  responsible: GovPerson | null
  my_side: 'incoming' | 'outgoing'
  can_respond: boolean
  can_reply: boolean
  replies_count: number
  completed_at: string | null
  created_at: string
}

export interface GovTaskReply {
  reply_id: string
  body: string | null
  author: GovPerson | null
  author_side: 'incoming' | 'outgoing'
  is_edited: boolean
  is_deleted: boolean
  can_edit: boolean
  editable_until: string | null
  created_at: string
}

export interface GovTaskAttachment {
  attachment_id: string
  reply_id: string | null
  file_name: string
  mime_type: string
  size_bytes: number
  uploaded_by_name: string | null
  created_at: string
}

export interface GovTaskEvent {
  event_type: 'created' | 'status_changed' | 'replied' | 'reply_edited' | 'reply_deleted' | 'attachment_added'
  actor_name: string | null
  details: Record<string, string>
  created_at: string
}

export interface GovTaskDetail extends GovTask {
  replies: GovTaskReply[]
  attachments: GovTaskAttachment[]
  events: GovTaskEvent[]
}

export interface GovAssignOption {
  committee_id: string
  committee_name: string
  targets: GovEntityBrief[]
}

export interface GovTaskCreatePayload {
  from_committee_id: string
  to_entity_id: string
  title: string
  description?: string
  priority: GovTaskPriority
  start_date?: string | null
  end_date?: string | null
}

// ------------------------------------------------------------ إسناد القرارات وتعميمها (g0004)
// تطابق app/modules/governance/decision_schemas.py — بدل إحالة القرارات اللي انشالت.

export type GovAssignmentStatus = GovTaskStatus

export interface GovDecisionBrief {
  decision_id: string
  title: string
  committee_id: string
  committee_name: string
  classification: string
  start_date: string | null
  end_date: string | null
  meeting_id: string | null
  meeting_title: string | null
  approved_at: string | null
}

export interface GovAttachment {
  attachment_id: string
  file_name: string
  mime_type: string
  size_bytes: number
  uploaded_by_name: string | null
  created_at: string
}

export interface GovDecisionAssignment {
  assignment_id: string
  decision: GovDecisionBrief
  from_entity: GovEntityBrief
  to_entity: GovEntityBrief
  sender: GovPerson | null
  /** صفة المرسل في لجنته وقت الإرسال، مثل "أمين السر". */
  sender_role: string | null
  responsible: GovPerson | null
  note: string | null
  status: GovAssignmentStatus
  my_side: 'incoming' | 'outgoing'
  can_respond: boolean
  can_reply: boolean
  replies_count: number
  attachments_count: number
  completed_at: string | null
  created_at: string
}

export interface GovReply {
  reply_id: string
  body: string | null
  author: GovPerson | null
  author_side: 'incoming' | 'outgoing'
  attachments: GovAttachment[]
  is_edited: boolean
  is_deleted: boolean
  can_edit: boolean
  editable_until: string | null
  created_at: string
}

export interface GovAssignmentEvent {
  event_type: 'created' | 'status_changed' | 'replied' | 'reply_edited' | 'reply_deleted' | 'attachment_added'
  actor_name: string | null
  details: Record<string, unknown>
  created_at: string
}

export interface GovDecisionDocument {
  document_id: string
  file_name: string
  mime_type: string
  size_bytes: number
}

export interface GovDecisionAssignmentDetail extends GovDecisionAssignment {
  attachments: GovAttachment[]
  decision_documents: GovDecisionDocument[]
  replies: GovReply[]
  events: GovAssignmentEvent[]
}

export interface GovNewDecisionInput {
  title: string
  start_date?: string | null
  end_date?: string | null
}

export interface GovDecisionAssignPayload {
  committee_id: string
  mode: 'existing' | 'new'
  decision_ids?: string[]
  new_decision?: GovNewDecisionInput
  to_entity_ids: string[]
  note?: string | null
}

export interface GovAssignResult {
  created: GovDecisionAssignment[]
  skipped: number
  new_decision_id: string | null
}

export interface GovShare {
  share_id: string
  decision: GovDecisionBrief
  shared_by: GovPerson | null
  created_at: string
}

export interface GovSharePayload {
  decision_id: string
  all_members?: boolean
  user_ids?: string[]
}

export interface GovShareResult {
  shared: number
  skipped: number
}

export interface GovMemberOption {
  user_id: string
  full_name: string
  already_shared: boolean
}

export interface GovDecisionAssignOption {
  committee_id: string
  committee_name: string
  targets: GovEntityBrief[]
  can_create_new: boolean
  can_share: boolean
}

export interface GovMeetingDecisionItem {
  decision_id: string
  title: string
  status: string
  classification: string
  awaiting_approval: boolean
  selectable: boolean
}

export interface GovMeetingDecisionsGroup {
  meeting_id: string
  meeting_title: string
  scheduled_at: string
  committee_id: string
  committee_name: string
  decisions: GovMeetingDecisionItem[]
}

export interface GovDecisionPanel {
  decision_id: string | null
  decision_title: string | null
  committee_id: string | null
  can_assign: boolean
  can_share: boolean
  targets: GovEntityBrief[]
  members: GovMemberOption[]
  assignments: GovDecisionAssignment[]
  shared_with: GovMemberOption[]
}

/** حدود ثابتة (نفس الخادم — decision_schemas.py). */
export const GOV_DECISION_LIMITS = { files: 5, note: 2000, reply: 5000, editMinutes: 10 } as const

export const GOV_TASK_LIMITS = { reply: 5000, editMinutes: 10 } as const
