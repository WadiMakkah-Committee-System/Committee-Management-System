/**
 * الهدف:
 * صفحة "مسارات الإسناد" — وحدة الحوكمة، المرحلة 1 (تحت قسم "اللجان").
 *
 * المسؤولية:
 * - إدارة الجهات: إضافة، تعديل الاسم/الشخص، تعطيل وتفعيل، حذف.
 * - إدارة المسارات: إضافة (من لجنة ← إلى جهة)، تحديد ما يسمح به، تعطيل، حذف.
 *
 * الصلاحية: gov.routes.manage (الحماية الفعلية في الباك-إند).
 * حالات الواجهة: تحميل، خطأ مع إعادة المحاولة، فارغ، نجاح (Toast)، تأكيد قبل الحذف.
 */
import { useState } from 'react'
import { ArrowLeft, Building2, Pencil, Plus, Power, Route as RouteIcon, Trash2, User, Users2 } from 'lucide-react'
import { Card } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { EmptyState } from '@/components/ui/EmptyState'
import { ErrorState } from '@/components/ui/ErrorState'
import { CardSkeleton } from '@/components/ui/Skeleton'
import { ActionMenu } from '@/components/ui/ActionMenu'
import { ConfirmDialog } from '@/components/ui/ConfirmDialog'
import { Badge } from '@/components/ui/StatusBadge'
import { useToast } from '@/components/ui/Toast'
import { extractErrorMessage } from '@/lib/utils'
import {
  useCreateGovEntity,
  useCreateGovRoute,
  useDeleteGovEntity,
  useDeleteGovRoute,
  useGovEntities,
  useGovRoutes,
  useUpdateGovEntity,
  useUpdateGovRoute,
} from '../hooks'
import { GOV_ENTITY_TYPE_LABEL, type GovEntity, type GovEntityType, type GovRoutingRule } from '../types'
import { EntityFormModal } from './EntityFormModal'
import { RouteFormModal } from './RouteFormModal'

const TYPE_ICON: Record<GovEntityType, typeof User> = { committee: Users2, user: User, department: Building2 }

type DeleteTarget = { kind: 'entity'; item: GovEntity } | { kind: 'route'; item: GovRoutingRule }

export function RoutingRulesPage() {
  const entitiesQuery = useGovEntities()
  const routesQuery = useGovRoutes()
  const createEntity = useCreateGovEntity()
  const updateEntity = useUpdateGovEntity()
  const deleteEntity = useDeleteGovEntity()
  const createRoute = useCreateGovRoute()
  const updateRoute = useUpdateGovRoute()
  const deleteRoute = useDeleteGovRoute()
  const { showToast } = useToast()

  const [entityFormOpen, setEntityFormOpen] = useState(false)
  const [editingEntity, setEditingEntity] = useState<GovEntity | null>(null)
  const [routeFormOpen, setRouteFormOpen] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<DeleteTarget | null>(null)
  const [deleteError, setDeleteError] = useState<string | null>(null)

  const entities = entitiesQuery.data ?? []
  const routes = routesQuery.data ?? []

  function toastError(err: unknown) {
    showToast(extractErrorMessage(err), 'error')
  }

  function openEntityForm(entity: GovEntity | null) {
    setEditingEntity(entity)
    setFormError(null)
    setEntityFormOpen(true)
  }

  function toggleEntity(entity: GovEntity) {
    updateEntity.mutate(
      { entityId: entity.entity_id, payload: { is_active: !entity.is_active } },
      {
        onSuccess: () => showToast(entity.is_active ? 'تم تعطيل الجهة' : 'تم تفعيل الجهة', 'success'),
        onError: toastError,
      },
    )
  }

  function toggleRoute(route: GovRoutingRule, field: 'allow_task' | 'allow_decision' | 'is_active') {
    updateRoute.mutate(
      { ruleId: route.rule_id, payload: { [field]: !route[field] } },
      { onSuccess: () => showToast('تم تحديث المسار', 'success'), onError: toastError },
    )
  }

  function handleDelete() {
    if (!deleteTarget) return
    setDeleteError(null)
    const onError = (err: unknown) => setDeleteError(extractErrorMessage(err))
    if (deleteTarget.kind === 'entity') {
      deleteEntity.mutate(deleteTarget.item.entity_id, {
        onSuccess: () => {
          setDeleteTarget(null)
          showToast('تم حذف الجهة ومساراتها', 'success')
        },
        onError,
      })
    } else {
      deleteRoute.mutate(deleteTarget.item.rule_id, {
        onSuccess: () => {
          setDeleteTarget(null)
          showToast('تم حذف المسار', 'success')
        },
        onError,
      })
    }
  }

  const isLoading = entitiesQuery.isLoading || routesQuery.isLoading
  const isError = entitiesQuery.isError || routesQuery.isError

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h2 className="text-base font-bold text-text-primary">مسارات الإسناد</h2>
        <p className="mt-1 text-sm text-text-muted">
          حدّد الجهات، ومن يملك صلاحية إسناد المهام وإحالة القرارات وإلى من. المسار باتجاه واحد، والرد إلى الجهة الأعلى يكون داخل المهمة فقط.
        </p>
      </div>

      {isLoading ? (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <CardSkeleton />
          <CardSkeleton />
        </div>
      ) : isError ? (
        <ErrorState
          onRetry={() => {
            entitiesQuery.refetch()
            routesQuery.refetch()
          }}
        />
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <Card className="flex flex-col gap-4">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-text-primary">الجهات ({entities.length})</h3>
              <Button size="sm" icon={<Plus size={14} />} onClick={() => openEntityForm(null)}>
                إضافة جهة
              </Button>
            </div>
            {entities.length === 0 ? (
              <EmptyState
                icon={<Users2 size={26} />}
                title="لا توجد جهات بعد"
                description="ابدأ بإضافة مجلس الإدارة واللجان الدائمة والرئيس التنفيذي"
              />
            ) : (
              <ul className="divide-y divide-border-default">
                {entities.map((entity) => {
                  const Icon = TYPE_ICON[entity.entity_type]
                  return (
                    <li key={entity.entity_id} className="flex items-center gap-3 py-3">
                      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-sm bg-brand-primary/10 text-brand-primary">
                        <Icon size={16} />
                      </div>
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm font-medium text-text-primary">{entity.name_ar}</p>
                        <p className="text-xs text-text-muted">{GOV_ENTITY_TYPE_LABEL[entity.entity_type]}</p>
                      </div>
                      {!entity.is_active && <Badge tone="neutral">معطّلة</Badge>}
                      <ActionMenu
                        items={[
                          { label: 'تعديل', icon: <Pencil size={14} />, onClick: () => openEntityForm(entity) },
                          {
                            label: entity.is_active ? 'تعطيل' : 'تفعيل',
                            icon: <Power size={14} />,
                            onClick: () => toggleEntity(entity),
                          },
                          {
                            label: 'حذف',
                            icon: <Trash2 size={14} />,
                            tone: 'danger',
                            onClick: () => {
                              setDeleteError(null)
                              setDeleteTarget({ kind: 'entity', item: entity })
                            },
                          },
                        ]}
                      />
                    </li>
                  )
                })}
              </ul>
            )}
          </Card>

          <Card className="flex flex-col gap-4">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-text-primary">المسارات ({routes.length})</h3>
              <Button
                size="sm"
                icon={<Plus size={14} />}
                onClick={() => {
                  setFormError(null)
                  setRouteFormOpen(true)
                }}
                disabled={entities.length < 2}
              >
                إضافة مسار
              </Button>
            </div>
            {routes.length === 0 ? (
              <EmptyState
                icon={<RouteIcon size={26} />}
                title="لا توجد مسارات بعد"
                description="بدون مسار لا تستطيع أي لجنة الإسناد لجهة أخرى"
              />
            ) : (
              <ul className="divide-y divide-border-default">
                {routes.map((route) => (
                  <li key={route.rule_id} className="flex flex-col gap-2 py-3">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium text-text-primary">{route.from_entity.name_ar}</span>
                      <ArrowLeft size={14} className="shrink-0 text-text-muted" aria-label="إلى" />
                      <span className="flex-1 text-sm font-medium text-text-primary">{route.to_entity.name_ar}</span>
                      {!route.is_active && <Badge tone="neutral">معطّل</Badge>}
                      <ActionMenu
                        items={[
                          {
                            label: route.is_active ? 'تعطيل' : 'تفعيل',
                            icon: <Power size={14} />,
                            onClick: () => toggleRoute(route, 'is_active'),
                          },
                          {
                            label: 'حذف',
                            icon: <Trash2 size={14} />,
                            tone: 'danger',
                            onClick: () => {
                              setDeleteError(null)
                              setDeleteTarget({ kind: 'route', item: route })
                            },
                          },
                        ]}
                      />
                    </div>
                    <div className="flex flex-wrap gap-4 text-xs text-text-muted">
                      <label className="flex items-center gap-1.5">
                        <input
                          type="checkbox"
                          checked={route.allow_task}
                          onChange={() => toggleRoute(route, 'allow_task')}
                          disabled={updateRoute.isPending}
                        />
                        المهام
                      </label>
                      <label className="flex items-center gap-1.5">
                        <input
                          type="checkbox"
                          checked={route.allow_decision}
                          onChange={() => toggleRoute(route, 'allow_decision')}
                          disabled={updateRoute.isPending}
                        />
                        القرارات المعتمدة
                      </label>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      )}

      <EntityFormModal
        open={entityFormOpen}
        onClose={() => setEntityFormOpen(false)}
        entity={editingEntity}
        loading={createEntity.isPending || updateEntity.isPending}
        serverError={formError}
        onCreate={(payload) =>
          createEntity.mutate(payload, {
            onSuccess: () => {
              setEntityFormOpen(false)
              showToast('تمت إضافة الجهة', 'success')
            },
            onError: (err) => setFormError(extractErrorMessage(err)),
          })
        }
        onUpdate={(payload) => {
          if (!editingEntity) return
          updateEntity.mutate(
            { entityId: editingEntity.entity_id, payload },
            {
              onSuccess: () => {
                setEntityFormOpen(false)
                showToast('تم حفظ التعديلات', 'success')
              },
              onError: (err) => setFormError(extractErrorMessage(err)),
            },
          )
        }}
      />

      <RouteFormModal
        open={routeFormOpen}
        onClose={() => setRouteFormOpen(false)}
        entities={entities}
        loading={createRoute.isPending}
        serverError={formError}
        onSubmit={(payload) =>
          createRoute.mutate(payload, {
            onSuccess: () => {
              setRouteFormOpen(false)
              showToast('تمت إضافة المسار', 'success')
            },
            onError: (err) => setFormError(extractErrorMessage(err)),
          })
        }
      />

      <ConfirmDialog
        open={!!deleteTarget}
        onClose={() => setDeleteTarget(null)}
        onConfirm={handleDelete}
        title={deleteTarget?.kind === 'entity' ? 'حذف الجهة' : 'حذف المسار'}
        description={
          deleteTarget?.kind === 'entity'
            ? `حذف "${deleteTarget.item.name_ar}" يحذف جميع مساراتها. للإيقاف المؤقت استخدم "تعطيل".`
            : deleteTarget
              ? `حذف المسار "${deleteTarget.item.from_entity.name_ar} ← ${deleteTarget.item.to_entity.name_ar}"؟`
              : ''
        }
        confirmLabel="حذف"
        loading={deleteEntity.isPending || deleteRoute.isPending}
        errorMessage={deleteError}
      />
    </div>
  )
}
