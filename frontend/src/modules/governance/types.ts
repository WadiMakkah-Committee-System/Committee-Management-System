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
  body: string
  author: GovPerson | null
  author_side: 'incoming' | 'outgoing'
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
  event_type: 'created' | 'status_changed' | 'replied' | 'attachment_added'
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

// ------------------------------------------------------------ المرحلة 3: إحالة القرارات المعتمدة

export interface GovDecisionBrief {
  decision_id: string
  title: string
  committee_name: string
  classification: string
  start_date: string
  end_date: string
  approved_at: string | null
}

export interface GovReferral {
  referral_id: string
  decision: GovDecisionBrief
  from_entity: GovEntityBrief
  to_entity: GovEntityBrief
  referrer: GovPerson | null
  note: string | null
  my_side: 'incoming' | 'outgoing'
  can_attach: boolean
  attachments_count: number
  created_at: string
}

export interface GovReferralAttachment {
  attachment_id: string
  file_name: string
  mime_type: string
  size_bytes: number
  uploaded_by_name: string | null
  created_at: string
}

export interface GovReferralDetail extends GovReferral {
  attachments: GovReferralAttachment[]
}

export interface GovDecisionReferralPanel {
  can_refer: boolean
  targets: GovEntityBrief[]
  referrals: GovReferral[]
}

export interface GovReferralCreatePayload {
  decision_id: string
  to_entity_id: string
  note?: string
}
