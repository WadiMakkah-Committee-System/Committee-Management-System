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
