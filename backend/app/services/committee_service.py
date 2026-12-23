"""
الهدف:
منطق العمل (Business Logic) لوحدة "طلبات تشكيل اللجان" — RF-COM-100 →
RF-COM-700 (SRS)، يطبّق دورة الحياة الكاملة للطلب حسب التدفق الموثّق في
BRS (ص12) وSRS (Use Cases 1-8، ص19)، بعد تصحيحه بقرارات موثّقة مع
المستخدمة (Lama) — آخرها بتاريخ 2026-08-24 (تصحيح مسار الإرجاع). راجعي
project_memory: phase2-committee-formation-requests.md لتفاصيل القرارات
كاملة.

آلة الحالات المعتمدة (Requirements & Business Rules — موثّقة، وليست
اختراعًا، وصفتها المستخدمة حرفيًا):

    draft ──submit──> submitted ──edit(مباشر)──> submitted (نفس الحالة)
      ^                  │  │
      │        return_to_admin  escalate
      │                  │       │
      └──returned<───────┘       v
              (الادمن يعدّل    under_review ──edit/escalate──> under_review/pending_approval
               ويعيد الإرسال)                                    │        │
                                                          return_to_office   approve/reject
                                                                   │             │
                                                                   v             v
                                                            under_review   approved (نهائية)
                                                                          rejected (نهائية)

من يقدر يفعل ماذا (RBAC مفروض هنا + على مستوى الراوت):
- draft/returned: يعدّله فقط مقدّم الطلب نفسه (requested_by) — صلاحية
  committees.request.create تكفي. submit_request يرسله من أي من الحالتين
  إلى submitted.
- submitted/under_review: يعدّله (تعديل مباشر)، أو يرجعه لمقدّم الطلب مع
  سبب (return_to_admin_request → returned)، أو يرفعه للرئيس التنفيذي
  (escalate_request → pending_approval) — كلها حصرًا لمن يملك الصلاحية
  المناسبة (المكتب التنفيذي). **لا يقدر مقدّم الطلب يعدّله إطلاقًا بعد
  الإرسال** — التعديل حصرًا للمكتب التنفيذي، أو الإرجاع الصريح له بسبب.
- pending_approval: **مقفول تمامًا على الجميع** — ولا حتى المكتب التنفيذي
  يعدّل بهذه الحالة (قرار موثّق صراحة 2026-08-24، يصحّح افتراضًا سابقًا).
  الرئيس التنفيذي حصرًا (committees.request.approve) يقرر: يعتمد (approved
  — تُنشئ تلقائيًا سجل committees + committee_members، Use Case #6)، يرفض
  نهائيًا (rejected، مع rejection_reason إلزامي)، أو يرجعه للمكتب التنفيذي
  مع سبب (return_to_office_request → under_review، ليعدّل المكتب ويرفعه
  مرة ثانية).

رفع الطلب عن طريق مدير الإدارة (قرار 2026-12-23 — migration 0057): طلب المستخدم
(dep_id معبّأ) يُرسل من draft/returned إلى department_review عند آدمن إدارته
المباشرة، وهو يرسله للمكتب أو يرجعه (committee_request_review_service). إرجاع
المكتب لهذا الطلب يذهب للآدمن وليس للمستخدم. الرؤية في committee_request_flow.

قرار موثّق مهم (يخالف SRS Use Case #5 وpermissions.xlsx عمدًا، بموافقة
المستخدمة): عضوية اللجنة وبياناتها بعد الاعتماد **مقفلة نهائيًا لكل
الأدوار بدون استثناء** — لا يوجد هنا ولا في طبقة الـAPI أي دالة تعدّل
committees/committee_members بعد approved.

تحديث 2026-09-13 (عكس جزئي متعمَّد ومحدود النطاق لهذا القرار — "قاعدة
فترة اللجنة"، بموافقة صريحة من صاحبة المشروع): الاسم/البيان/الرئيس/
الأعضاء تبقى مقفلة تمامًا كما أعلاه، **بدون أي استثناء** — لكن
start_date/end_date فقط أصبحا قابلين للتعديل عبر update_committee أدناه
(endpoint جديد: PATCH /committees/{id}، صلاحية committees.update، ممنوحة
فقط لأدوار المكتب التنفيذي — راجعي db/migrations/0032_committee_dates_
update_grant.sql). التعديل يُرفض إن وُجد اجتماع/مهمة/قرار مرتبط يقع
خارج الفترة الجديدة (راجعي _assert_no_linked_items_outside_period).

الإشعارات (RF-COM-700: إشعار الأعضاء فور الاعتماد) خارج نطاق هذه الخدمة
— لا يوجد جدول notifications عام بالمشروع بعد (قرار موثّق مسبقًا في Phase
1)، تُحل عند بناء تلك الوحدة.
"""

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, joinedload, noload, raiseload, selectinload

from app.models.committee import Committee, CommitteeMember, committee_members
from app.models.committee_request import (
    CommitteeDurationType,
    CommitteeFormationRequest,
    CommitteeRequestStatus,
)
from app.models.committee_request_step import CommitteeRequestStepAction
from app.models.decision import Decision
from app.models.department import Department
from app.models.meeting import Meeting
from app.models.role import BROAD_SCOPES, DEPARTMENT_SCOPES, Permission, Role, RolePermission
from app.models.task import Task
from app.models.user import User
from app.services import audit_service
from app.services import committee_request_flow as flow


class CommitteeRequestNotFoundError(Exception):
    """الطلب غير موجود — تُترجَم إلى 404 في طبقة الـ API."""


class CommitteeRequestForbiddenError(Exception):
    """
    محاولة إجراء غير مسموح بها لهذا المستخدم تحديدًا رغم امتلاكه صلاحية
    عامة ذات صلة (مثال: تعديل ادمن لطلب ادمن آخر وهو لسا draft) — تُترجَم
    إلى 403 في طبقة الـ API. مختلفة عمدًا عن ValueError (أخطاء تحقق/عمل
    عامة، تُترجَم إلى 400).
    """


class CommitteeForbiddenError(Exception):
    """
    محاولة عرض لجنة معتمدة خارج نطاق وصول المستخدم (نطاق own و ليس رئيسًا
    أو عضوًا فيها) — تُترجَم إلى 403. راجعي مراجعة لاما 2026-08-30 حول
    committees.view وتصحيح نطاقها لدور "ادمن".
    """


class CommitteeRequestInvalidTransitionError(Exception):
    """محاولة انتقال حالة غير صالح من الحالة الحالية — تُترجَم إلى 400."""


def _user_columns(path) -> tuple:
    """مستخدم بأعمدته فقط (CommitteeMemberUserOut) — بلا دوره/صلاحياته."""
    return (path, path.raiseload("*", sql_only=True))


def _request_load_options(*, with_committee: bool) -> tuple:
    """
    إعادة هيكلة 2026-10-24 (قِيس: قائمة الطلبات = 31 استعلامًا، تزيد مع كل
    طلب): requester/chair/proposed_members كانت تُحمَّل بـselectin ثم تجرّ
    علاقات User الافتراضية (role → role_permission_links → permission،
    job_title)، وcommittee تجرّ اللجنة الناتجة بأعضائها وأدوارهم. هنا ما
    يعرضه CommitteeFormationRequestOut فقط: أعمدة المستخدمين، + المسمى
    الوظيفي والإدارة للأعضاء المقترحين (ProposedMemberOut)، + معرّف اللجنة
    الناتجة. عدد الاستعلامات ثابت مهما كان عدد الطلبات (رئيسي + الأعضاء).
    """
    members = selectinload(CommitteeFormationRequest.proposed_members)
    options: list = [
        *_user_columns(joinedload(CommitteeFormationRequest.requester)),
        *_user_columns(joinedload(CommitteeFormationRequest.chair)),
        *_user_columns(joinedload(CommitteeFormationRequest.escalator)),
        *_user_columns(joinedload(CommitteeFormationRequest.forwarder)),
        *_user_columns(joinedload(CommitteeFormationRequest.department)),
        members,
        members.joinedload(User.department).raiseload("*", sql_only=True),
        members.joinedload(User.job_title).raiseload("*", sql_only=True),
        members.raiseload("*", sql_only=True),
    ]
    if with_committee:
        committee = joinedload(CommitteeFormationRequest.committee)
        options += [committee, committee.raiseload("*", sql_only=True)]
    options.append(raiseload("*", sql_only=True))
    return tuple(options)


async def _load_request(
    db: AsyncSession, request_id: uuid.UUID, *, lock: bool = False
) -> CommitteeFormationRequest | None:
    """lock=True يقفل صف الطلب حتى نهاية المعاملة (لكل انتقال حالة أو تعديل)."""
    stmt = (
        select(CommitteeFormationRequest)
        # إعادة هيكلة 2026-10-24: راجعي _request_load_options. committee
        # مُحمَّلة صراحةً لأن approve_request يستدعي _get_request_or_raise
        # مرتين: قبل إنشاء اللجنة (committee = None) وبعد commit() لإنشائها.
        .options(*_request_load_options(with_committee=True))
        # AsyncSessionLocal مُعرَّف بـexpire_on_commit=False (app/db/session.py)
        # — أي أن الكائن الذي حُمِّل بأول استدعاء لـ_get_request_or_raise
        # (حيث committee = None، قبل إنشاء اللجنة) يبقى في الـ Identity Map
        # لنفس الجلسة، ولن يُعاد تحميله تلقائيًا بعد commit() لأنه غير
        # "منتهي الصلاحية" (Expired). بدون populate_existing=True هنا،
        # الاستدعاء الثاني لـ_get_request_or_raise (بعد إنشاء اللجنة) كان
        # يعيد نفس القيمة القديمة (None) رغم وجود اللجنة فعليًا بقاعدة
        # البيانات — راجع اختبار test_chair_propagates_to_approved_committee.
        .execution_options(populate_existing=True)
        .where(CommitteeFormationRequest.request_id == request_id)
    )
    if lock:
        stmt = stmt.with_for_update(of=CommitteeFormationRequest)
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def _get_request_or_raise(
    db: AsyncSession, request_id: uuid.UUID, *, lock: bool = False
) -> CommitteeFormationRequest:
    request = await _load_request(db, request_id, lock=lock)
    if request is None:
        raise CommitteeRequestNotFoundError("طلب تشكيل اللجنة غير موجود")
    return request


async def _finish(db: AsyncSession, request_id: uuid.UUID) -> CommitteeFormationRequest:
    """flush ثم إعادة تحميل الطلب داخل نفس المعاملة ثم commit (نفس نمط بقية الدوال)."""
    await db.flush()
    result = await _get_request_or_raise(db, request_id)
    await db.commit()
    return result


async def _resolve_members(db: AsyncSession, member_ids: list[uuid.UUID]) -> list[User]:
    """
    يتحقق من أن كل الأعضاء المقترحين مستخدمون فعليون وغير محذوفين، ويرجعهم
    ككائنات User جاهزة للربط بعلاقة proposed_members. يرفع ValueError لو
    أي معرّف غير موجود (RF-COM-200: بيانات اللجنة يجب أن تكون صحيحة).
    """
    result = await db.execute(
        select(User).where(User.user_id.in_(member_ids), User.deleted_at.is_(None))
    )
    found = {u.user_id: u for u in result.scalars().all()}
    missing = [str(mid) for mid in member_ids if mid not in found]
    if missing:
        raise ValueError(f"أعضاء غير موجودين أو محذوفين: {', '.join(missing)}")
    # نحافظ على نفس ترتيب الإدخال
    return [found[mid] for mid in member_ids]


def _assert_dates_valid(start_date: date, end_date: date) -> None:
    if end_date <= start_date:
        raise ValueError("تاريخ نهاية عمل اللجنة يجب أن يكون بعد تاريخ البداية")


def _resolve_period(
    duration_type: CommitteeDurationType,
    start_date: date | None,
    end_date: date | None,
) -> tuple[date | None, date | None]:
    """
    الهدف: المصدر الوحيد لقاعدة "نوع مدة اللجنة" (الهجرة 0037، طلب صاحبة
    المشروع 2026-10-29) لطلبات التشكيل — إنشاءً وتعديلًا.

    المدخلات: نوع المدة والتاريخان النهائيان (بعد دمج القيم المحفوظة مع
    المُرسَلة عند التعديل).

    المخرجات: (start_date, end_date) كما تُحفظ — (None, None) للدائمة.

    قواعد العمل:
    - دائمة: تُمسح التواريخ دائمًا (حتى لو كانت محفوظة من نوع سابق).
    - مؤقتة: التاريخان إلزاميان، والنهاية بعد البداية.

    الأخطاء: ValueError (تُترجَم إلى 400) عند نقص تاريخ للمؤقتة أو ترتيب خاطئ.
    """
    # قرار لاما 2026-11-16 (migration 0050): الدائمة صار لها بداية ونهاية مثل
    # المؤقتة — الفرق بينهما الآن: الدائمة تُعدَّل عضويتها بعد الاعتماد
    # (committee_membership_service). duration_type يبقى معاملًا للتوثيق.
    del duration_type
    if start_date is None or end_date is None:
        raise ValueError("تاريخ البداية والنهاية مطلوبان")
    _assert_dates_valid(start_date, end_date)
    return start_date, end_date


def _iso(value: date | None) -> str | None:
    """تحويل تاريخ اختياري لنص ISO لسجل العمليات (None للجنة الدائمة)."""
    return value.isoformat() if value is not None else None


async def create_request(
    db: AsyncSession,
    *,
    actor: User,
    committee_name: str,
    statement: str | None,
    duration_type: CommitteeDurationType,
    start_date: date | None,
    end_date: date | None,
    proposed_member_ids: list[uuid.UUID],
    chair_user_id: uuid.UUID,
    secretary_user_id: uuid.UUID | None = None,
    dep_id: uuid.UUID | None = None,
) -> CommitteeFormationRequest:
    """
    إنشاء طلب تشكيل لجنة جديد بحالة draft (RF-COM-100/200) — لا يُرسل
    تلقائيًا للمكتب التنفيذي؛ الإرسال خطوة منفصلة صريحة (submit_request).

    chair_user_id يجب أن يكون أحد proposed_member_ids — Schema (Pydantic)
    يتحقق من هذا أصلًا عند وجود الحقلين معًا بنفس الطلب، لكن نعيد التحقق
    هنا أيضًا (طبقة الخدمة هي مصدر الحقيقة الفعلي، والـSchema مجرد تحقق
    مبكر لتجربة مستخدم أفضل).

    dep_id: لمن دوره الحالي يرفع الطلب لمدير الإدارة فقط (بلا
    committees.request.create). من يملك الإنشاء يبقى على المسار المباشر ويُتجاهل.
    """
    access = flow.RequestAccess.of(actor)
    actor_user_id = access.user_id
    request_dep_id = (
        None if flow.CREATE in access.codes else await flow.resolve_department(db, access, dep_id)
    )
    start_date, end_date = _resolve_period(duration_type, start_date, end_date)
    members = await _resolve_members(db, proposed_member_ids)
    if chair_user_id not in {m.user_id for m in members}:
        raise ValueError("رئيس اللجنة يجب أن يكون أحد الأعضاء المقترحين بالطلب")
    if secretary_user_id is not None and secretary_user_id not in {m.user_id for m in members}:
        raise ValueError("أمين سر اللجنة يجب أن يكون أحد الأعضاء المقترحين بالطلب")

    request = CommitteeFormationRequest(
        committee_name=committee_name,
        statement=statement,
        duration_type=duration_type,
        start_date=start_date,
        end_date=end_date,
        status=CommitteeRequestStatus.draft,
        requested_by=actor_user_id,
        dep_id=request_dep_id,
        proposed_members=members,
        chair_user_id=chair_user_id,
        secretary_user_id=secretary_user_id,
    )
    db.add(request)
    await db.flush()

    await audit_service.log_action(
        db,
        actor_user_id=actor_user_id,
        action_type="create",
        target_type="committee_formation_request",
        target_id=request.request_id,
        metadata={
            "committee_name": committee_name,
            "member_count": len(members),
            "duration_type": duration_type.value,
            "dep_id": str(request_dep_id) if request_dep_id else None,
        },
    )

    # تحسين أداء 2026-10-28: إعادة التحميل داخل نفس المعاملة قبل commit (بعد flush) بدل بعده — توفّر رحلتي BEGIN/ROLLBACK لمعاملة قراءة ثانية.
    await db.flush()
    result = await _get_request_or_raise(db, request.request_id)
    await db.commit()
    return result


async def list_requests(db: AsyncSession, *, actor: User) -> list[CommitteeFormationRequest]:
    """
    قائمة الطلبات الظاهرة للمستخدم بدوره الحالي: طلباته بكل حالاتها، وطلبات
    الإدارات اللي يراجعها (بلا المسودات)، وطلبات البقية لمن يملك
    committees.request.view بنطاق واسع حسب الحالات المسموحة له.
    القواعد كاملة في committee_request_flow.visibility_clause.
    """
    result = await db.execute(
        select(CommitteeFormationRequest)
        .options(*_request_load_options(with_committee=True))
        .where(flow.visibility_clause(flow.RequestAccess.of(actor)))
        .order_by(CommitteeFormationRequest.created_at.desc())
    )
    return list(result.scalars().all())


async def get_request(
    db: AsyncSession, *, request_id: uuid.UUID, actor: User
) -> CommitteeFormationRequest:
    """
    تفاصيل طلب واحد — نفس قاعدة الوصول في list_requests، حتى لا يصل أحد لطلب
    غير مسموح له بمعرفة الـ request_id مباشرة. الأخطاء: 404 و403.
    """
    access = flow.RequestAccess.of(actor)
    request = await _get_request_or_raise(db, request_id)
    if flow.viewer_level(access, request) is None:
        raise CommitteeRequestForbiddenError("ليست لديك صلاحية لعرض هذا الطلب")
    return request


async def update_request(
    db: AsyncSession,
    *,
    actor: User,
    request_id: uuid.UUID,
    committee_name: str | None,
    statement: str | None,
    duration_type: CommitteeDurationType | None,
    start_date: date | None,
    end_date: date | None,
    proposed_member_ids: list[uuid.UUID] | None,
    chair_user_id: uuid.UUID | None,
    secretary_user_id: uuid.UUID | None = None,
    dep_id: uuid.UUID | None = None,
) -> CommitteeFormationRequest:
    """
    تعديل طلب قائم. توحيد صلاحية التعديل (مراجعة لاما 2026-08-30 — "لا
    تنشئ صلاحية منفصلة لكل حالة/دور"): كل التعديل الآن تحت صلاحية واحدة
    committees.request.update (كانت مقسَّمة سابقًا بين .create للمسودة
    و.update للمُرسَل، وهو الخلط اللي رفضته المراجعة صراحة). النطاق
    (own/department/all) المسجَّل لدور actor على هذه الصلاحية + حالة
    الطلب الحالية هما ما يحددان "من يقدر يعدّل ومتى"، وليس صلاحية منفصلة:

    - draft/returned: **مقدّم الطلب فعليًا فقط** (ملكية حقيقية، بغض النظر
      عن اتساع نطاق actor على الصلاحية) — حتى صاحب نطاق 'all' (مثال:
      المكتب التنفيذي) لا يعدّل طلب غيره وهو draft/returned؛ هذه المرحلة
      حصرًا لصاحب الطلب (قرار عمل موثّق مسبقًا، لم يتغيّر بالتوحيد). returned
      تحديدًا تعني أن المكتب التنفيذي أرجع الطلب لصاحبه مع سبب — يعدّله
      صاحبه ويعيد إرساله (submit_request).
    - department_review: آدمن إدارة الطلب فقط (committees.request.department_review
      في نفس الإدارة) — لا مقدّم الطلب ولا المكتب التنفيذي.
    - submitted/under_review: نطاق department/all فقط (المكتب التنفيذي
      وما فوقه) — نطاق own وحده لا يكفي هنا، حتى لو كان actor هو نفسه
      مقدّم الطلب (لا يقدر يعدّله بعد إرساله، هذا القرار موثّق مسبقًا).
    - pending_approval: **مقفول على الجميع** — لا حتى المكتب التنفيذي.
      الرئيس التنفيذي يقدر يرجعه (return_to_office_request) لو احتاج تعديل،
      لا يعدّله مباشرة.
    - approved/rejected: نهائية، لا تعديل إطلاقًا.

    super_admin مستثنى دائمًا من فحص النطاق (نمط isOwner || isSuperAdmin
    الموثّق بالمشروع) — لا يُقفَل بسبب نطاق ضيق مسجَّل لدوره بالخطأ.
    """
    access = flow.RequestAccess.of(actor)
    request = await _get_request_or_raise(db, request_id, lock=True)
    scope = actor.scope_for("committees.request.update")

    if request.status in (CommitteeRequestStatus.draft, CommitteeRequestStatus.returned):
        is_owner = request.requested_by == actor.user_id
        if not actor.is_super_admin and not is_owner:
            raise CommitteeRequestForbiddenError(
                "لا يمكن تعديل الطلب في هذه الحالة إلا من مقدّمه"
            )
        if not access.can_work_as_owner(request):
            raise CommitteeRequestForbiddenError("دورك الحالي لا يسمح بتعديل هذا الطلب")
    elif request.status == CommitteeRequestStatus.department_review:
        if not access.reviews(request):
            raise CommitteeRequestForbiddenError(
                "الطلب لدى مدير الإدارة، ولا يمكن تعديله إلا منه"
            )
    elif request.status in (
        CommitteeRequestStatus.submitted,
        CommitteeRequestStatus.under_review,
    ):
        if scope not in BROAD_SCOPES and not actor.is_super_admin:
            raise CommitteeRequestForbiddenError(
                "تعديل الطلب بعد إرساله متاح فقط للمكتب التنفيذي"
            )
    elif request.status == CommitteeRequestStatus.pending_approval:
        raise CommitteeRequestInvalidTransitionError(
            "الطلب بانتظار اعتماد الرئيس التنفيذي، ولا يمكن تعديله إلا بعد إرجاعه"
        )
    else:
        raise CommitteeRequestInvalidTransitionError(
            "الطلب في حالة نهائية (معتمد أو مرفوض) ولا يمكن تعديله"
        )

    if dep_id is not None and dep_id != request.dep_id:
        if request.dep_id is None or request.status != CommitteeRequestStatus.draft:
            raise ValueError("لا يمكن تغيير إدارة الطلب بعد إرساله")
        request.dep_id = await flow.resolve_department(db, access, dep_id)

    new_type = duration_type if duration_type is not None else request.duration_type
    # بعد الإرسال للمكتب (مؤقتة حتمًا) لا يتغيّر النوع: تحويلها لدائمة هنا
    # كان بيخليها تمر بالاعتماد رغم أن الدائمة تُنشأ مباشرة (قرار 2026-12-03).
    if new_type != request.duration_type and request.status in (
        CommitteeRequestStatus.submitted,
        CommitteeRequestStatus.under_review,
    ):
        raise ValueError("لا يمكن تغيير نوع اللجنة بعد إرسال الطلب")
    new_start, new_end = _resolve_period(
        new_type,
        start_date if start_date is not None else request.start_date,
        end_date if end_date is not None else request.end_date,
    )

    before = {
        "committee_name": request.committee_name,
        "statement": request.statement,
        "duration_type": request.duration_type.value,
        "start_date": _iso(request.start_date),
        "end_date": _iso(request.end_date),
        "member_ids": sorted(str(u.user_id) for u in request.proposed_members),
        "chair_user_id": str(request.chair_user_id) if request.chair_user_id else None,
        "secretary_user_id": str(request.secretary_user_id) if request.secretary_user_id else None,
    }

    if committee_name is not None:
        request.committee_name = committee_name
    if statement is not None:
        request.statement = statement
    request.duration_type = new_type
    request.start_date = new_start
    request.end_date = new_end
    if proposed_member_ids is not None:
        request.proposed_members = await _resolve_members(db, proposed_member_ids)

    if chair_user_id is not None:
        request.chair_user_id = chair_user_id
    if secretary_user_id is not None:
        request.secretary_user_id = secretary_user_id

    # التحقق النهائي: الرئيس وأمين السر (سواء الجديدان أو المحفوظان سابقًا)
    # يجب أن يبقيا أحد الأعضاء الحاليين — يُعاد فحصه هنا لأن أيًّا من
    # proposed_member_ids أو chair_user_id/secretary_user_id قد يتغيّر
    # بمعزل عن الآخر بنفس طلب التعديل.
    current_member_ids = {u.user_id for u in request.proposed_members}
    if request.chair_user_id is not None and request.chair_user_id not in current_member_ids:
        raise ValueError("رئيس اللجنة يجب أن يكون أحد الأعضاء المقترحين بالطلب")
    if request.secretary_user_id is not None and request.secretary_user_id not in current_member_ids:
        raise ValueError("أمين سر اللجنة يجب أن يكون أحد الأعضاء المقترحين بالطلب")

    await audit_service.log_action(
        db,
        actor_user_id=actor.user_id,
        action_type="update",
        target_type="committee_formation_request",
        target_id=request.request_id,
        metadata={"before": before},
    )

    # تحسين أداء 2026-10-28: إعادة التحميل داخل نفس المعاملة قبل commit (بعد flush) بدل بعده — توفّر رحلتي BEGIN/ROLLBACK لمعاملة قراءة ثانية.
    await db.flush()
    result = await _get_request_or_raise(db, request.request_id)
    await db.commit()
    return result


async def submit_request(
    db: AsyncSession, *, actor: User, request_id: uuid.UUID, note: str | None = None
) -> CommitteeFormationRequest:
    """
    draft/returned → submitted (RF-COM-300). الصلاحية المطلوبة على مستوى
    الراوت أصبحت committees.request.update (بعد توحيد صلاحية التعديل —
    مراجعة لاما 2026-08-30)، لكن الإرسال نفسه يبقى فعلًا خاصًا بمالك
    الطلب حصرًا بغض النظر عن اتساع نطاقه — حتى صاحب نطاق 'all' يرسل طلبه
    هو فقط، وليس طلب غيره (الإرسال تسليم الطلب من صاحبه، وليس "مراجعة").
    returned مسموحة أيضًا (وليس فقط draft) — بعد إرجاع المكتب التنفيذي
    الطلب مع سبب، يعدّله مقدّم الطلب ثم يعيد إرساله بنفس هذا الإجراء.

    طلب الإدارة (dep_id معبّأ) يذهب لآدمن الإدارة (department_review) مهما كان
    نوع اللجنة، ويُرفض لو ما فيه آدمن نشط يستقبله (ValueError → 400).
    note: ملاحظة اختيارية تظهر في التسلسل.
    """
    access = flow.RequestAccess.of(actor)
    request = await _get_request_or_raise(db, request_id, lock=True)

    if request.status not in (CommitteeRequestStatus.draft, CommitteeRequestStatus.returned):
        raise CommitteeRequestInvalidTransitionError(
            "لا يمكن إرسال طلب ليس بحالة مسودة أو مُعاد"
        )
    if request.requested_by != actor.user_id and not actor.is_super_admin:
        raise CommitteeRequestForbiddenError("لا يمكن إرسال الطلب إلا من مقدّمه")
    if not access.can_work_as_owner(request):
        raise CommitteeRequestForbiddenError("دورك الحالي لا يسمح بإرسال هذا الطلب")

    from_status = request.status

    if request.dep_id is not None:
        if not await flow.department_reviewer_ids(db, request.dep_id):
            raise ValueError(
                "لا يوجد مدير لهذه الإدارة يستقبل الطلب حاليًا. يُرجى التواصل مع مسؤول النظام"
            )
        request.status = CommitteeRequestStatus.department_review
        request.return_reason = None
        flow.add_step(db, access, request_id, CommitteeRequestStepAction.sent_to_department, note)
        await audit_service.log_action(
            db,
            actor_user_id=access.user_id,
            action_type="submit",
            target_type="committee_formation_request",
            target_id=request_id,
            metadata={"from_status": from_status.value, "to_status": request.status.value},
        )
        return await _finish(db, request_id)

    # قرار لاما 2026-12-03: اللجنة الدائمة لا تمر على المكتب التنفيذي ولا
    # الرئيس التنفيذي — زر "إنشاء" بالواجهة يستدعي نفس هذا الإجراء، فتُنشأ
    # اللجنة مباشرة (draft/returned → approved). المؤقتة فقط تُرسل للمكتب.
    if request.duration_type == CommitteeDurationType.permanent:
        request.status = CommitteeRequestStatus.approved
        request.return_reason = None
        await _create_committee_from_request(db, request)
        flow.add_step(db, access, request_id, CommitteeRequestStepAction.approved, note)
        await audit_service.log_action(
            db,
            actor_user_id=actor.user_id,
            action_type="approve",
            target_type="committee_formation_request",
            target_id=request.request_id,
            # "approve" لأن enum audit_action بقاعدة البيانات لا يحوي قيمة
            # خاصة — direct_permanent يميّز الإنشاء المباشر بلا اعتماد.
            metadata={
                "from_status": from_status.value,
                "to_status": request.status.value,
                "direct_permanent": True,
            },
        )
        await db.flush()
        result = await _get_request_or_raise(db, request.request_id)
        await db.commit()
        return result

    request.status = CommitteeRequestStatus.submitted
    request.return_reason = None  # سبب الإرجاع لم يعد ساريًا بعد إعادة الإرسال (السجل الكامل في audit_logs)
    flow.add_step(db, access, request_id, CommitteeRequestStepAction.sent_to_office, note)

    await audit_service.log_action(
        db,
        actor_user_id=actor.user_id,
        action_type="submit",
        target_type="committee_formation_request",
        target_id=request.request_id,
        metadata={"from_status": from_status.value, "to_status": request.status.value},
    )

    # تحسين أداء 2026-10-28: إعادة التحميل داخل نفس المعاملة قبل commit (بعد flush) بدل بعده — توفّر رحلتي BEGIN/ROLLBACK لمعاملة قراءة ثانية.
    await db.flush()
    result = await _get_request_or_raise(db, request.request_id)
    await db.commit()
    return result


async def return_to_admin_request(
    db: AsyncSession, *, actor: User, request_id: uuid.UUID, return_reason: str
) -> CommitteeFormationRequest:
    """
    submitted/under_review → returned. المكتب التنفيذي يرجع الطلب لمقدّمه
    (الادمن) مع سبب إلزامي، بدل تعديله مباشرة — خيار ثانٍ متاح له إلى جانب
    التعديل المباشر (update_request) والرفع للاعتماد (escalate_request).
    مقدّم الطلب يعدّله ويعيد إرساله عبر submit_request.

    الراوت مقيَّد فقط بامتلاك committees.request.update (أي صلاحية، أي
    نطاق) — لكن بعد أن صار مقدّم الطلب نفسه (الادمن) يملك هذه الصلاحية
    أيضًا بنطاق own (منذ migration 0015، ليقدر يعدّل مسودته)، يجب فحص
    النطاق هنا صراحة: الإرجاع فعل مراجع (reviewer) حصرًا، وليس فعل مالك —
    نطاق own وحده لا يكفي (حتى لو كان actor هو مقدّم الطلب نفسه).

    طلب الإدارة (dep_id معبّأ) يرجع لآدمن الإدارة (department_review)، وهو يعدّله
    أو يرجعه لصاحبه (قرار 2026-12-23).
    """
    access = flow.RequestAccess.of(actor)
    request = await _get_request_or_raise(db, request_id, lock=True)

    scope = actor.scope_for("committees.request.update")
    if scope not in BROAD_SCOPES and not actor.is_super_admin:
        raise CommitteeRequestForbiddenError("إرجاع الطلب للادمن متاح فقط للمكتب التنفيذي")

    if request.status not in (
        CommitteeRequestStatus.submitted,
        CommitteeRequestStatus.under_review,
    ):
        raise CommitteeRequestInvalidTransitionError(
            "لا يمكن إرجاع طلب للادمن إلا وهو submitted أو under_review"
        )

    to_department = request.dep_id is not None
    request.status = (
        CommitteeRequestStatus.department_review if to_department else CommitteeRequestStatus.returned
    )
    request.return_reason = return_reason
    flow.add_step(
        db,
        access,
        request_id,
        CommitteeRequestStepAction.returned_to_department
        if to_department
        else CommitteeRequestStepAction.returned_to_requester,
        return_reason,
    )

    await audit_service.log_action(
        db,
        actor_user_id=actor.user_id,
        action_type="returned",
        target_type="committee_formation_request",
        target_id=request.request_id,
        metadata={"direction": "office_to_department" if to_department else "office_to_admin", "return_reason": return_reason},
    )

    # تحسين أداء 2026-10-28: إعادة التحميل داخل نفس المعاملة قبل commit (بعد flush) بدل بعده — توفّر رحلتي BEGIN/ROLLBACK لمعاملة قراءة ثانية.
    await db.flush()
    result = await _get_request_or_raise(db, request.request_id)
    await db.commit()
    return result


async def return_to_office_request(
    db: AsyncSession, *, actor: User, request_id: uuid.UUID, return_reason: str
) -> CommitteeFormationRequest:
    """
    pending_approval → under_review. الرئيس التنفيذي يرجع الطلب للمكتب
    التنفيذي مع سبب إلزامي، بدل اعتماده أو رفضه نهائيًا — المكتب يعدّل
    ويرفعه مرة ثانية عبر escalate_request. مختلف عمدًا عن reject_request
    (رفض نهائي، لا رجعة فيه) — هذا مسار غير نهائي.
    """
    access = flow.RequestAccess.of(actor)
    request = await _get_request_or_raise(db, request_id, lock=True)

    if request.status != CommitteeRequestStatus.pending_approval:
        raise CommitteeRequestInvalidTransitionError(
            "لا يمكن إرجاع طلب للمكتب التنفيذي إلا وهو بانتظار الاعتماد"
        )

    request.status = CommitteeRequestStatus.under_review
    request.return_reason = return_reason
    flow.add_step(db, access, request_id, CommitteeRequestStepAction.returned_to_office, return_reason)

    await audit_service.log_action(
        db,
        actor_user_id=actor.user_id,
        action_type="returned",
        target_type="committee_formation_request",
        target_id=request.request_id,
        metadata={"direction": "ceo_to_office", "return_reason": return_reason},
    )

    # تحسين أداء 2026-10-28: إعادة التحميل داخل نفس المعاملة قبل commit (بعد flush) بدل بعده — توفّر رحلتي BEGIN/ROLLBACK لمعاملة قراءة ثانية.
    await db.flush()
    result = await _get_request_or_raise(db, request.request_id)
    await db.commit()
    return result


async def escalate_request(
    db: AsyncSession, *, actor: User, request_id: uuid.UUID, note: str | None = None
) -> CommitteeFormationRequest:
    """
    submitted/under_review → pending_approval (RF-COM-400 / Use Case #4).
    المكتب التنفيذي فقط — الصلاحية مفروضة أصلًا على مستوى الراوت
    (committees.request.escalate)، هنا فقط نتحقق من صحة الحالة الحالية.
    """
    access = flow.RequestAccess.of(actor)
    request = await _get_request_or_raise(db, request_id, lock=True)

    if request.status not in (
        CommitteeRequestStatus.submitted,
        CommitteeRequestStatus.under_review,
    ):
        raise CommitteeRequestInvalidTransitionError(
            "لا يمكن رفع الطلب للاعتماد إلا بعد إرساله وقبل رفعه سابقًا"
        )

    request.status = CommitteeRequestStatus.pending_approval
    request.return_reason = None  # لو كان راجعًا من الرئيس التنفيذي سابقًا، السبب لم يعد ساريًا
    # طلب لاما 2026-11-01: يظهر بصفحة الطلب مَن رفعه من المكتب التنفيذي ومتى
    # (آخر رفع — يُستبدل لو أُرجع الطلب ثم رُفع مرة ثانية).
    request.escalated_by = actor.user_id
    request.escalated_at = datetime.now(timezone.utc)
    flow.add_step(db, access, request_id, CommitteeRequestStepAction.escalated, note)

    await audit_service.log_action(
        db,
        actor_user_id=actor.user_id,
        action_type="escalate",
        target_type="committee_formation_request",
        target_id=request.request_id,
        metadata={"to_status": request.status.value},
    )

    # تحسين أداء 2026-10-28: إعادة التحميل داخل نفس المعاملة قبل commit (بعد flush) بدل بعده — توفّر رحلتي BEGIN/ROLLBACK لمعاملة قراءة ثانية.
    await db.flush()
    result = await _get_request_or_raise(db, request.request_id)
    await db.commit()
    return result


async def _create_committee_from_request(
    db: AsyncSession, request: CommitteeFormationRequest
) -> Committee:
    """
    الهدف:
    إنشاء سجل اللجنة الرسمي (committees + committee_members) من طلب التشكيل —
    مصدر واحد يستخدمه مساران: اعتماد الرئيس التنفيذي للطلب المؤقت
    (approve_request)، والإنشاء المباشر للجنة الدائمة عند ضغط "إنشاء"
    (submit_request — قرار لاما 2026-12-03).

    المدخلات:
    - db: جلسة قاعدة البيانات (المعاملة يديرها المستدعي — لا commit هنا).
    - request: طلب التشكيل المحمَّل بأعضائه المقترحين.

    المخرجات: كائن Committee المضاف للجلسة (قبل flush/commit).

    التأثيرات الجانبية: يضيف اللجنة وأعضاءها للجلسة (db.add) فقط.

    قواعد العمل: رئيس اللجنة/أمين السر/عضو حسب chair_user_id وsecretary_user_id
    بالطلب؛ النوع والتواريخ تُنسَخ كما هي من الطلب.

    الأخطاء: NoResultFound لو أدوار اللجنة الثابتة (chair/member/secretary) غير موجودة.
    """
    # دور "رئيس اللجنة"/"عضو اللجنة" الثابتان (committee_role_slug — راجعي
    # db/migrations/0016 وapp/models/role.py) — يُمنحان هنا تلقائيًا حسب
    # chair_user_id، وليس عبر أي اختيار يدوي؛ عضو واحد رئيس، البقية أعضاء
    # (طلب لاما 2026-08-31: "عند تحديد الأعضاء... يتم تلقائيًا اعتبار كل
    # الأعضاء الآخرين المختارين أعضاء عاديين"). هذا لا يغيّر System Role
    # للمستخدم إطلاقًا — فقط committee_members.committee_role_id.
    # معرّفا الدورين فقط (select(Role) كان يجرّ كل صلاحيات الدورين تلقائيًا).
    chair_role_id = (
        await db.execute(select(Role.role_id).where(Role.committee_role_slug == "chair"))
    ).scalar_one()
    member_role_id = (
        await db.execute(select(Role.role_id).where(Role.committee_role_slug == "member"))
    ).scalar_one()
    # أمين سر اللجنة (طلب المدير 2026-11-08) — نفس نمط رئيس/عضو
    # بالضبط، لكنه اختياري (secretary_user_id قد يكون None).
    secretary_role_id = (
        await db.execute(select(Role.role_id).where(Role.committee_role_slug == "secretary"))
    ).scalar_one()

    def _role_for(member_user_id: uuid.UUID) -> uuid.UUID:
        if member_user_id == request.chair_user_id:
            return chair_role_id
        if request.secretary_user_id is not None and member_user_id == request.secretary_user_id:
            return secretary_role_id
        return member_role_id

    committee = Committee(
        name=request.committee_name,
        statement=request.statement,
        # النوع يُنسَخ مرة واحدة هنا ولا يتغيّر بعد الاعتماد (قرار 2026-10-29).
        duration_type=request.duration_type,
        start_date=request.start_date,
        end_date=request.end_date,
        source_request_id=request.request_id,
        member_roles=[
            CommitteeMember(
                user_id=member.user_id,
                committee_role_id=_role_for(member.user_id),
            )
            for member in request.proposed_members
        ],
        chair_user_id=request.chair_user_id,
        secretary_user_id=request.secretary_user_id,
    )
    db.add(committee)
    return committee


async def approve_request(
    db: AsyncSession, *, actor: User, request_id: uuid.UUID
) -> CommitteeFormationRequest:
    """
    pending_approval → approved (RF-COM-500 / Use Case #6). ينشئ سجل
    committees وcommittee_members تلقائيًا من الأعضاء المقترحين اللحظيين
    (BRS ص12: "فتتشكل اللجنة بشكل رسمي"). الرئيس التنفيذي فقط.
    """
    access = flow.RequestAccess.of(actor)
    request = await _get_request_or_raise(db, request_id, lock=True)

    if request.status != CommitteeRequestStatus.pending_approval:
        raise CommitteeRequestInvalidTransitionError(
            "لا يمكن اعتماد طلب ليس بانتظار الاعتماد"
        )

    request.status = CommitteeRequestStatus.approved

    await _create_committee_from_request(db, request)
    flow.add_step(db, access, request_id, CommitteeRequestStepAction.approved)

    await audit_service.log_action(
        db,
        actor_user_id=actor.user_id,
        action_type="approve",
        target_type="committee_formation_request",
        target_id=request.request_id,
        metadata={"to_status": request.status.value},
    )

    # تحسين أداء 2026-10-28: إعادة التحميل داخل نفس المعاملة قبل commit (بعد flush) بدل بعده — توفّر رحلتي BEGIN/ROLLBACK لمعاملة قراءة ثانية.
    await db.flush()
    result = await _get_request_or_raise(db, request.request_id)
    await db.commit()
    return result


class CommitteeNotFoundError(Exception):
    """اللجنة المعتمدة غير موجودة — تُترجَم إلى 404 في طبقة الـ API."""


def _committee_detail_load_options() -> tuple:
    """
    تحقيق أداء لاما 2026-09-15 (تحليل.pdf — بند "Committee detail relies
    on implicit loader behavior"، مؤكَّد بتتبّع GET /committees/{id} الفعلي:
    14,894ms): User.role/User.job_title وRole.role_permission_links كلها
    lazy="selectin" على مستوى الـmapper (لضمان عمل خصائص متزامنة مثل
    User.permission_codes بمعظم أنحاء المشروع بلا استعلام إضافي صريح —
    راجعي app/models/user.py وapp/models/role.py). الأثر: تحميل لجنة واحدة
    يجرّ تلقائيًا صلاحيات + مسمى وظيفي كل عضو، وكل من في member_roles
    (عضو + دور لجنته)، بصرف النظر هل تحتاجها الاستجابة أو لا.

    تحقّقت من schemas/committee.py::CommitteeOut فعليًا قبل هذا التعديل:
    members/member_roles.user تُسلسَل عبر CommitteeMemberUserOut (user_id/
    first_name/middle_name/last_name/email فقط — بلا role ولا job_title)،
    وmember_roles.committee_role عبر CommitteeRoleSummaryOut (role_id/name/
    committee_role_slug فقط — بلا permission_codes). وتحقّقت أيضًا أن لا
    شيء آخر بهذا الملف أو بـapi/v1/committees.py يقرأ member.role/
    member.job_title/committee_role.role_permission_links — فالـnoload هنا
    يقطع فقط تحميلًا لا يُستخدَم إطلاقًا بأي من الدوال الثلاث التي تستدعي
    هذه الدالة (list_committees/get_committee/update_committee — الثلاثة
    تُرجع نفس CommitteeOut بالضبط).
    """
    # إعادة هيكلة 2026-10-24: نفس البيانات، باستعلامات أقل — رئيس اللجنة
    # وuser/committee_role لكل عضوية علاقات many-to-one تُدمَج بـJOIN داخل
    # استعلامها بدل استعلام selectin مستقل لكل منها (6 → 3 استعلامات)،
    # وraiseload بدل noload: أي قراءة مستقبلية لعلاقة غير محمَّلة تفشل بخطأ
    # واضح بدل أن تُرجع قائمة فارغة/None بصمت.
    member_roles = selectinload(Committee.member_roles)
    members = selectinload(Committee.members)
    chair = joinedload(Committee.chair)
    return (
        members,
        members.raiseload("*", sql_only=True),
        member_roles,
        member_roles.joinedload(CommitteeMember.user).raiseload("*", sql_only=True),
        member_roles.joinedload(CommitteeMember.committee_role).raiseload("*", sql_only=True),
        member_roles.raiseload("*", sql_only=True),
        chair,
        chair.raiseload("*", sql_only=True),
        raiseload("*", sql_only=True),
    )


async def list_committees(
    db: AsyncSession, *, actor: User, scope: str, summary: bool = False
) -> list[Committee]:
    """
    عرض اللجان المعتمدة (صلاحية committees.view، بعد إعادة تسمية
    committees.view_authorized — migration 0014). سطح قراءة بسيط فقط
    ليثبت أن الاعتماد أنشأ اللجنة فعليًا — إدارة اللجان الكاملة (مناصب،
    صلاحيات الأعضاء...) خارج نطاق Phase 2 (نطاق مختلف موثّق في BRS بند 6:
    "إدارة أعضاء اللجان والمناصب والصلاحيات").

    النطاق ثلاثي فعليًا الآن (مراجعة لاما 2026-08-30 — الجولة الثالثة،
    "مسؤول إدارة يشوف لجان إدارته بس، مو كل لجان النظام، ومو أي لجنة له
    فيها موظف بس"):
    - own: اللجان التي actor رئيسها أو عضو فيها فعليًا فقط (تصحيح سابق —
      الاسم القديم "عرض اللجان المصرح بها" كان يوهم بهذا الفلتر دون
      تطبيقه فعليًا).
    - department: اللجان التي **رئيسها** من نفس إدارة actor فقط — "لجان
      إدارتي" تعني اللجان اللي إدارتي تقودها، وليس أي لجنة فيها أحد
      موظفيها (ذاك سطح منفصل أخف، راجعي list_department_members_elsewhere
      أدناه). actor بدون إدارة (dep_id=None) يرجع له قائمة فارغة — ما
      فيه إدارة يُقارَن بها أصلًا.
    - all: كل اللجان بدون تصفية.
    """
    # summary=True (لوحة التحكم — تعرض الاسم والمعرّف فقط): أعمدة اللجنة وحدها
    # بلا الأعضاء/أدوارهم/الرئيس (3 استعلامات أقل). التصفية بالنطاق أدناه شروط
    # SQL لا تحتاج تحميل أي علاقة (تحسين أداء 2026-10-24).
    load_options = (
        (raiseload("*", sql_only=True),) if summary else _committee_detail_load_options()
    )
    stmt = select(Committee).options(*load_options).order_by(Committee.created_at.desc())
    if scope == "own":
        stmt = stmt.where(
            or_(
                Committee.chair_user_id == actor.user_id,
                Committee.members.any(User.user_id == actor.user_id),
            )
        )
    elif scope in DEPARTMENT_SCOPES:
        # department: إدارته فقط — department_tree: إدارته وكل إداراتها
        # التابعة (migration 0048). بلا إدارة = لا شيء يُقارَن به.
        scope_dep_ids = actor.department_ids_for_scope(scope)
        if not scope_dep_ids:
            return []
        chair = aliased(User)
        stmt = stmt.join(chair, Committee.chair_user_id == chair.user_id).where(
            chair.dep_id.in_(scope_dep_ids)
        )
    # scope == "all": بدون أي تصفية.
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def get_committee(
    db: AsyncSession, committee_id: uuid.UUID, *, actor: User, scope: str
) -> Committee:
    """راجعي list_committees أعلاه لتفصيل النطاقات الثلاثة — نفس القاعدة هنا لعنصر واحد."""
    result = await db.execute(
        select(Committee)
        .options(*_committee_detail_load_options())
        .where(Committee.committee_id == committee_id)
    )
    committee = result.scalar_one_or_none()
    if committee is None:
        raise CommitteeNotFoundError("اللجنة غير موجودة")
    if scope == "own":
        is_member = committee.chair_user_id == actor.user_id or any(
            m.user_id == actor.user_id for m in committee.members
        )
        if not is_member:
            raise CommitteeForbiddenError("ليست لديك صلاحية لعرض هذه اللجنة")
    elif scope in DEPARTMENT_SCOPES:
        # committee.chair مُحمَّل تلقائيًا (lazy="selectin" على مستوى الـ mapper).
        committee_dep_id = committee.chair.dep_id if committee.chair else None
        if not actor.scope_covers_department(scope, committee_dep_id):
            raise CommitteeForbiddenError("ليست لديك صلاحية لعرض هذه اللجنة")
    return committee


async def _assert_no_linked_items_outside_period(
    db: AsyncSession, *, committee_id: uuid.UUID, new_start: date, new_end: date
) -> None:
    """
    فحص جزء من "قاعدة فترة اللجنة" (طلب صاحبة المشروع 2026-09-13):
    تضييق فترة لجنة قائمة يُرفض إن وُجد اجتماع/مهمة/قرار مرتبط (غير محذوف)
    يقع خارج الفترة الجديدة — راجعي update_committee أدناه.
    """
    meeting_exists = (
        await db.execute(
            select(Meeting.meeting_id)
            .where(
                Meeting.committee_id == committee_id,
                Meeting.deleted_at.is_(None),
                or_(
                    func.date(Meeting.scheduled_at) < new_start,
                    func.date(Meeting.scheduled_at) > new_end,
                ),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    task_exists = (
        await db.execute(
            select(Task.task_id)
            .where(
                Task.committee_id == committee_id,
                Task.deleted_at.is_(None),
                or_(Task.start_date < new_start, Task.end_date > new_end),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    decision_exists = (
        await db.execute(
            select(Decision.decision_id)
            .where(
                Decision.committee_id == committee_id,
                Decision.deleted_at.is_(None),
                or_(Decision.start_date < new_start, Decision.end_date > new_end),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if meeting_exists or task_exists or decision_exists:
        raise ValueError(
            "لا يمكن تعديل فترة اللجنة لأن هناك عناصر مرتبطة بها تقع خارج الفترة الجديدة."
        )


async def update_committee(
    db: AsyncSession,
    *,
    actor: User,
    committee_id: uuid.UUID,
    start_date: date | None,
    end_date: date | None,
) -> Committee:
    """
    تعديل فترة اللجنة (start_date/end_date فقط) — راجعي التحديث المؤرَّخ
    2026-09-13 بأعلى docstring هذا الملف للسياق الكامل. actor هنا مضمون
    مسبقًا (على مستوى الـ API dependency) أنه يملك committees.update —
    صلاحية نظامية بسيطة، بلا حاجة لفحص نطاق (دائمًا 'all' للأدوار
    الممنوحة لها، راجعي 0032_committee_dates_update_grant.sql).
    """
    # أعمدة اللجنة فقط هنا (التواريخ) — الشكل الكامل يُحمَّل بعد commit.
    result = await db.execute(
        select(Committee)
        .where(Committee.committee_id == committee_id)
        .options(raiseload("*", sql_only=True))
    )
    committee = result.scalar_one_or_none()
    if committee is None or committee.is_deleted:
        raise CommitteeNotFoundError("اللجنة غير موجودة")
    # migration 0050 (قرار لاما 2026-11-16): الدائمة صار لها فترة قابلة
    # للتعديل أيضًا. دائمة قديمة بلا تواريخ: يلزم إرسال التاريخين معًا.
    new_start = start_date if start_date is not None else committee.start_date
    new_end = end_date if end_date is not None else committee.end_date
    if new_start is None or new_end is None:
        raise ValueError("تاريخ البداية والنهاية مطلوبان")
    if new_end <= new_start:
        raise ValueError("تاريخ نهاية عمل اللجنة يجب أن يكون بعد تاريخ البداية")
    # قرار لاما 2026-12-03: المؤقتة تنتهي بنهاية مدتها بلا أي تمديد — تعديل
    # الفترة هنا لا يقدر يأخّر نهايتها (تصحيح التواريخ للأبكر مسموح).
    if (
        not committee.is_permanent
        and committee.end_date is not None
        and new_end > committee.end_date
    ):
        raise ValueError("اللجنة المؤقتة لا يمكن تمديدها — تنتهي بنهاية مدتها")

    if new_start != committee.start_date or new_end != committee.end_date:
        await _assert_no_linked_items_outside_period(
            db, committee_id=committee_id, new_start=new_start, new_end=new_end
        )

    before = {
        "start_date": _iso(committee.start_date),
        "end_date": _iso(committee.end_date),
    }
    committee.start_date = new_start
    committee.end_date = new_end

    await audit_service.log_action(
        db,
        actor_user_id=actor.user_id,
        action_type="update",
        target_type="committee",
        target_id=committee.committee_id,
        metadata={
            "before": before,
            "after": {"start_date": new_start.isoformat(), "end_date": new_end.isoformat()},
        },
    )

    await db.commit()
    result = await db.execute(
        select(Committee)
        .options(*_committee_detail_load_options())
        .where(Committee.committee_id == committee_id)
        # الكائن موجود بالجلسة بأعمدته فقط (أعلاه) — populate_existing يحمّل
        # عليه شكل CommitteeOut الكامل فعلًا.
        .execution_options(populate_existing=True)
    )
    return result.unique().scalar_one()


async def get_committee_role_permission_codes(
    db: AsyncSession, *, user_id: uuid.UUID, committee_id: uuid.UUID
) -> set[str]:
    """
    أكواد صلاحيات "دور اللجنة" (رئيس/عضو) الفعلية لـuser_id **داخل هذه
    اللجنة تحديدًا فقط** — جوهر متطلب لاما 2026-08-31 (نطاق Committee Role
    ليس own/department/all، بل عضوية اللجنة نفسها). تُرجع مجموعة فارغة إن
    لم يكن user_id عضوًا في committee_id إطلاقًا (لا رئيسًا ولا عضوًا) —
    لا يُسمح باستخدام صلاحيات لجنة هو ليس عضوًا فيها (متطلب صريح).

    ملاحظة تصميم: صلاحيات دور اللجنة تُقرأ حيًا من role_permissions عبر
    Role.permission_codes (نفس مصدر الحقيقة لصلاحيات System Roles تمامًا،
    ولا يوجد أي نسخ/تجميد لها هنا) — فتعديل صلاحيات "رئيس اللجنة" من صفحة
    "الأدوار والصلاحيات" ينعكس فورًا على كل رؤساء اللجان بكل اللجان، بلا أي
    تعديل يدوي لكل لجنة/عضو (متطلب لاما الصريح: نفس الاختبار المطلوب).
    """
    # تحقيق أداء لاما 2026-09-13 — إصلاح N+1 الثالث (بعد _load_minutes_row
    # و_load_meeting/_load_meeting_and_committee): committee_role كان
    # lazy="selectin" افتراضي بدون تنسيق استعلام واحد. selectinload صريح
    # هنا يجمّع السلسلة (committee_role ثم role_permission_links ثم
    # permission) بدفعات ثابتة بدل واحد لكل صلاحية.
    #
    # إصلاح 2026-09-13 (الجذري، بعد إثبات بالـinstrumentation): تبيّن إن
    # CommitteeMember.user (لا علاقة له بـcommittee_role) كان يتحمّل هو
    # الآخر تلقائيًا (lazy="selectin" افتراضي بالموديل) بمجرد تحميل صف
    # CommitteeMember هذا — ويجرّ معه بدوره .role/.job_title الخاصين
    # بذاك المستخدم بالذات (لا علاقة بصلاحيات اللجنة المطلوبة). الدالة لا
    # تُرجع سوى set[str] (راجعي كل الاستخدامات الستة بالمشروع — meetings/
    # decisions/chat/tasks/committees/minutes — كلها تستهلك النتيجة فقط،
    # لا أحد يلمس كائن CommitteeMember نفسه) — فـ.user بكامل سلسلته غير
    # مُستخدَم إطلاقًا. noload صريح يمنع هذا التحميل التلقائي للجميع.
    #
    # v6 (2026-09-13، مرحلة "قلّلي round trips الفعلية لا الـN+1 فقط"):
    # v5 أعلاه كان لا يزال 3 round trips منفصلة لكل استدعاء واحد لهذي
    # الدالة (1: committee_members+committee_role مُدمَجة بـJOIN، 2:
    # role_permission_links عبر selectin، 3: permission عبر selectin
    # تالٍ) — رغم إن السلسلة الثلاثية كلها scalar/collection صغيرة جدًا
    # لعضوية لجنة واحدة فقط (صف CommitteeMember واحد → دور لجنة واحد →
    # عادة أقل من 10 صلاحيات). لا داعٍ إطلاقًا لهذا التقسيم — role
    # (many-to-one) → role_permission_links (one-to-many صغير جدًا) →
    # permission (many-to-one لكل صف) تندمج بأمان كاملةً بـJOIN واحد
    # ضمن نفس استعلام committee_members (سلسلة JOINs متداخلة قياسية
    # بتوثيق SQLAlchemy: contains_eager/joinedload على مستويات متعددة).
    # الاحتياط الوحيد المطلوب هنا: .unique() على النتيجة، لأن
    # role_permission_links collection مُحمَّلة بـjoinedload تحت مستوى
    # آخر (committee_role) — بدونها SQLAlchemy يرمي خطأ صراحةً لاحتمال
    # تكرار صف CommitteeMember الواحد بعدد صلاحيات دوره الخام من الـJOIN
    # (نفس النمط المطبَّق فعليًا بـuser_service.get_user لسلسلة
    # User.role→role_permission_links→permission — مُختبَر ويعمل هناك).
    # النتيجة: round trip واحد فقط بدل 3 لهذي الدالة، بلا أي تغيير على
    # الشكل المُرجَع (لا يزال set[str] فقط) ولا على أي سلوك تفويض.
    from app.core import perf_probe as _perf_probe

    _perf_probe.mark("committee_role.eager_load_v6_fully_joined_active")

    with _perf_probe.caller(
        "committee_service.get_committee_role_permission_codes"
        "[v6: fully joined committee_role->role_permission_links->permission (single round trip), noload(.user)]"
    ):
        result = await db.execute(
            select(CommitteeMember)
            .where(
                CommitteeMember.committee_id == committee_id,
                CommitteeMember.user_id == user_id,
            )
            .options(
                joinedload(CommitteeMember.committee_role)
                .joinedload(Role.role_permission_links)
                .joinedload(RolePermission.permission),
                noload(CommitteeMember.user),
            )
        )
    membership = result.unique().scalar_one_or_none()
    if membership is None:
        # ضيف مقبول باجتماع تابع لهذه اللجنة ⇒ صلاحيات "عضو اللجنة" (قرار لاما
        # 2026-11-10 — راجعي meeting_guest_service). استعلام إضافي لغير
        # الأعضاء فقط، والأعضاء الفعليون لا يمرّون هنا إطلاقًا.
        from app.services import meeting_guest_service

        return await meeting_guest_service.guest_committee_codes(
            db, user_id=user_id, committee_id=committee_id
        )
    return membership.committee_role.permission_codes


async def user_has_committee_role_view_access(db: AsyncSession, *, user_id: uuid.UUID) -> bool:
    """
    بلاغ لاما 2026-09-01: عضو لجنة (مثلًا "عضو اللجنة") بدون صلاحية
    committees.view على مستوى System Role كان لا يقدر يوصل إطلاقًا لقسم
    "اللجان" بالواجهة (لا القائمة الجانبية تظهر له، ولا GET /committees
    نفسه يرد له أي شيء غير 403) — رغم أنه عضو فعلي بلجنة معتمدة ودور
    لجنته (Committee Role) يملك صلاحية committees.view. السبب: get_committee
    (لجنة واحدة) عنده مسار OR يفحص دور اللجنة، لكن list_committees (القائمة
    كاملة، ونقطة الدخول الفعلية لظهور القسم أصلًا) كان يتطلب فقط
    committees.view على مستوى System Role، بلا أي مسار بديل عبر عضوية اللجنة.

    هذه الدالة تفحص: هل يملك user_id صلاحية committees.view ضمن دور أي
    لجنة هو عضو/رئيس فيها (بغض النظر عن أي لجنة تحديدًا) — تُستخدم كبديل
    لنطاق "own" على مستوى النظام حين لا يملكه المستخدم أصلًا (راجعي
    app/api/v1/committees.py::list_committees وGET /users/me أدناه، وكلاهما
    يحتاج فقط "نعم/لا" هنا، وليس أي لجنة بعينها — list_committees بنطاق
    own أصلًا يُرجع فقط اللجان التي هو رئيسها/عضو فيها، فلا حاجة لأي فلترة
    إضافية بعد التأكد من امتلاك الصلاحية في لجنة واحدة على الأقل).
    """
    stmt = (
        select(func.count())
        .select_from(committee_members)
        .join(RolePermission, RolePermission.role_id == committee_members.c.committee_role_id)
        .join(Permission, Permission.permission_id == RolePermission.permission_id)
        .where(
            committee_members.c.user_id == user_id,
            Permission.code == "committees.view",
        )
    )
    result = await db.execute(stmt)
    return (result.scalar() or 0) > 0


async def user_has_committee_role_documents_view_access(db: AsyncSession, *, user_id: uuid.UUID) -> bool:
    """
    نفس فكرة user_has_committee_role_view_access أعلاه بالضبط (بلاغ لجين
    2026-11-01: رئيس/عضو لجنة بدون صلاحية documents.view/documents.search
    على مستوى System Role لا يرى رابط "الوثائق" بالقائمة الجانبية، ولا
    يقدر يستدعي GET /documents إطلاقًا — رغم أن دور لجنته (رئيس/عضو) يملك
    فعليًا committee.documents.view افتراضيًا منذ migration 0016)، لكن
    بكود صلاحية مختلف (committee.documents.view بدل committees.view).

    تُستخدم بنمط "دقيق" مقصود هنا (تتحقق من كود الصلاحية الفعلي ضمن دور
    اللجنة، وليس فقط "هل هو عضو بأي لجنة" كما بـuser_has_any_committee_
    membership أدناه المستخدمة للاجتماعات/القرارات/المهام/المحاضر) — لأن
    الوثائق أكثر حساسية (راجعي docstring can_view_document بـ
    document_service.py)، فتعديل صلاحيات "عضو اللجنة" لاحقًا من شاشة
    الأدوار ينعكس هنا فورًا بلا أي مفاجآت. مُستدعاة فقط كبديل (fallback)
    بعد فشل فحص الصلاحية النظامية أولًا (قصيرة الدارة — استعلام واحد خفيف
    فقط لمن لا يملك الصلاحية النظامية أصلًا؛ راجعي app/api/v1/documents.py
    لمكان الاستدعاء). نسخة مدمجة بنفس الاستعلام الواحد مستخدَمة أيضًا
    داخل committee_membership_flags أدناه لمسار GET /users/me وauth.login
    تحديدًا (بلا استعلام رابع منفصل على ذاك المسار شائع الاستدعاء).
    """
    stmt = (
        select(func.count())
        .select_from(committee_members)
        .join(RolePermission, RolePermission.role_id == committee_members.c.committee_role_id)
        .join(Permission, Permission.permission_id == RolePermission.permission_id)
        .where(
            committee_members.c.user_id == user_id,
            Permission.code == "committee.documents.view",
        )
    )
    result = await db.execute(stmt)
    return (result.scalar() or 0) > 0


def committee_membership_flag_columns(user_id: uuid.UUID) -> tuple:
    """
    أعمدة الأعلام الثلاثة (scalar subqueries) لـcommittee_membership_flags —
    مفصولة عنها (تعدد الأدوار، migration 0046) حتى تقدر build_my_profile
    (/users/me وتسجيل الدخول) تدمجها مع عمود أدوار المستخدم بنفس الـSELECT
    الواحد، بدل استعلام إضافي على هذا المسار شائع الاستدعاء.

    المخرجات: (view_access, any_membership, documents_view_access) — أعداد
    (count)، وأي قيمة > 0 تعني True.
    """
    view_access = (
        select(func.count())
        .select_from(committee_members)
        .join(RolePermission, RolePermission.role_id == committee_members.c.committee_role_id)
        .join(Permission, Permission.permission_id == RolePermission.permission_id)
        .where(
            committee_members.c.user_id == user_id,
            Permission.code == "committees.view",
        )
        .scalar_subquery()
    )
    any_membership = (
        select(func.count())
        .select_from(committee_members)
        .where(committee_members.c.user_id == user_id)
        .scalar_subquery()
    )
    documents_view_access = (
        select(func.count())
        .select_from(committee_members)
        .join(RolePermission, RolePermission.role_id == committee_members.c.committee_role_id)
        .join(Permission, Permission.permission_id == RolePermission.permission_id)
        .where(
            committee_members.c.user_id == user_id,
            Permission.code == "committee.documents.view",
        )
        .scalar_subquery()
    )
    return view_access, any_membership, documents_view_access


async def committee_membership_flags(
    db: AsyncSession, *, user_id: uuid.UUID
) -> tuple[bool, bool, bool]:
    """
    (has_committee_membership_access, has_any_committee_membership,
    has_committee_documents_view_access) لـGET /users/me وauth.login
    باستعلام واحد بدل 3 استعلامات متتالية (تحسين أداء 2026-10-24، وُسِّع
    2026-11-01 ليشمل صلاحية الوثائق بنفس الاستعلام بدل استعلام رابع منفصل
    على هذا المسار شائع الاستدعاء تحديدًا) — نفس شروط
    user_has_committee_role_view_access وuser_has_any_committee_membership
    وuser_has_committee_role_documents_view_access أعلاه حرفيًا، كـscalar
    subqueries داخل SELECT واحد (committee_membership_flag_columns).
    """
    row = (await db.execute(select(*committee_membership_flag_columns(user_id)))).one()
    return (row[0] or 0) > 0, (row[1] or 0) > 0, (row[2] or 0) > 0


async def user_has_any_committee_membership(db: AsyncSession, *, user_id: uuid.UUID) -> bool:
    """
    قرار توحيد سلوك القائمة الجانبية بين "اللجان" و"الاجتماعات" (2026-09-01):
    هل user_id عضو أو رئيس بأي لجنة معتمدة إطلاقًا — وجود صف واحد على
    الأقل بـcommittee_members، بغض النظر عن أي كود صلاحية داخل دور عضويته.

    أبسط عمدًا من user_has_committee_role_view_access أعلاه (تلك تتحقق من
    امتلاك كود committees.view تحديدًا ضمن دور اللجنة): meeting_service.
    list_meetings/get_meeting يتحققان فعليًا من كود meetings.view الحقيقي
    داخل دور اللجنة قبل إرجاع أي بيانات — فلا حاجة لتكرار نفس الفحص هنا.
    هذه الدالة تُستخدم حصرًا لتحديد ظهور رابط/مسار "الاجتماعات" بالواجهة
    (راجعي Sidebar.tsx وProtectedRoute.tsx)، وليس أي تفويض فعلي على اجتماع
    بعينه — القائمة نفسها قد ترجع فارغة رغم ظهور الرابط، إن لم تُمنح
    meetings.view بعد لدور "رئيس اللجنة"/"عضو اللجنة"، وهذا سلوك مقصود
    (نفس فجوة own/scope الموجودة أصلًا بقسم اللجان قبل هذا القرار، مقبولة
    هنا لأنها أضيق بكثير من "يظهر الرابط للجميع بلا أي فحص" السابق).
    """
    stmt = (
        select(func.count())
        .select_from(committee_members)
        .where(committee_members.c.user_id == user_id)
    )
    result = await db.execute(stmt)
    return (result.scalar() or 0) > 0


async def list_department_members_elsewhere(
    db: AsyncSession, *, actor: User, search: str | None = None
) -> list[dict]:
    """
    موظفو إدارة actor المشاركون كأعضاء بلجان **لا تتبع إدارته** (رئيسها من
    إدارة ثانية، أو من غير إدارة معروفة) — مراجعة لاما 2026-08-30 (الجولة
    الثالثة): معلومة تعريفية خفيفة بس (اسم الموظف + اسم اللجنة + الإدارة
    التابعة لها)، وليست وصولًا كامل التفاصيل للجنة نفسها (ذاك محجوز لنطاق
    department الكامل في list_committees حين تكون إدارة actor هي القائدة).
    actor بدون إدارة يرجع له قائمة فارغة.

    نطاق department_tree على committees.view (migration 0048): "إدارته" هنا
    تصير إدارته وكل إداراتها التابعة — موظفو أي منها بلجان رئيسها خارجها.
    """
    view_scope = actor.scope_for("committees.view")
    scope_dep_ids = actor.department_ids_for_scope(
        "department_tree" if view_scope == "department_tree" else "department"
    )
    if not scope_dep_ids:
        return []

    member = aliased(User)
    chair = aliased(User)
    chair_dept = aliased(Department)

    stmt = (
        select(member, Committee.committee_id, Committee.name, chair_dept.name)
        .select_from(committee_members)
        .join(member, committee_members.c.user_id == member.user_id)
        .join(Committee, committee_members.c.committee_id == Committee.committee_id)
        .outerjoin(chair, Committee.chair_user_id == chair.user_id)
        .outerjoin(chair_dept, chair.dep_id == chair_dept.dep_id)
        .where(member.dep_id.in_(scope_dep_ids))
        .where(
            or_(
                Committee.chair_user_id.is_(None),
                chair.dep_id.is_(None),
                chair.dep_id.not_in(scope_dep_ids),
            )
        )
        .order_by(Committee.created_at.desc())
    )
    if search:
        pattern = f"%{search}%"
        stmt = stmt.where(
            or_(
                member.first_name.ilike(pattern),
                member.last_name.ilike(pattern),
                Committee.name.ilike(pattern),
                chair_dept.name.ilike(pattern),
            )
        )

    result = await db.execute(stmt)
    return [
        {
            "member": row_member,
            "committee_id": committee_id,
            "committee_name": committee_name,
            "department_name": department_name,
        }
        for row_member, committee_id, committee_name, department_name in result.all()
    ]


async def reject_request(
    db: AsyncSession, *, actor: User, request_id: uuid.UUID, rejection_reason: str
) -> CommitteeFormationRequest:
    """pending_approval → rejected (RF-COM-600 / Use Case #7). الرئيس التنفيذي فقط، مع سبب إلزامي."""
    access = flow.RequestAccess.of(actor)
    request = await _get_request_or_raise(db, request_id, lock=True)

    if request.status != CommitteeRequestStatus.pending_approval:
        raise CommitteeRequestInvalidTransitionError(
            "لا يمكن رفض طلب ليس بانتظار الاعتماد"
        )

    request.status = CommitteeRequestStatus.rejected
    request.rejection_reason = rejection_reason
    flow.add_step(db, access, request_id, CommitteeRequestStepAction.rejected, rejection_reason)

    await audit_service.log_action(
        db,
        actor_user_id=actor.user_id,
        action_type="reject",
        target_type="committee_formation_request",
        target_id=request.request_id,
        metadata={"to_status": request.status.value, "rejection_reason": rejection_reason},
    )

    # تحسين أداء 2026-10-28: إعادة التحميل داخل نفس المعاملة قبل commit (بعد flush) بدل بعده — توفّر رحلتي BEGIN/ROLLBACK لمعاملة قراءة ثانية.
    await db.flush()
    result = await _get_request_or_raise(db, request.request_id)
    await db.commit()
    return result
