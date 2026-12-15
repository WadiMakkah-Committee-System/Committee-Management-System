"""
الهدف:
منطق العمل لوحدة "المحاضر" (SRS §7 — المحاضر) — إعداد المحضر من قالب
معتمد، تحرير تعاوني (البث اللحظي نفسه مسؤولية app/api/v1/meetings.py::
meeting_live_socket + app/core/meeting_realtime.py، هذا الملف فقط يحفظ
الحالة بقاعدة البيانات)، مراجعة، اعتماد، وتوقيع إلكتروني بعد اكتماله
تلقائيًا يُقفَل ويُؤرشف. راجعي رأس db/migrations/0029_meeting_minutes.sql
وapp/models/meeting_minutes.py للتصميم الكامل والقرارات الموثّقة.

مرجع التصميم: تصميم Lovable المرفق من لمى (minutes.id.tsx) — آلة الحالة
والتدفق هنا مطابقان له حرفيًا، مع تبسيط واحد موثّق أدناه (submit_review
ينتظر كل المراجعين فعليًا بدل نسخة Lovable المبسّطة اللي تعتمد الكل
بضغطة واحدة).

التفويض: نفس النمط الهجين المستخدَم بـmeeting_service.py (System Role
scope **أو** Committee Role permission، عبر committee_service.
get_committee_role_permission_codes) — أكواد الصلاحيات (minutes.*) كانت
مزروعة أصلًا بكتالوج الصلاحيات منذ 0006_roles_permissions.sql، هذا أول
استخدام فعلي لها.
"""

import asyncio
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, noload, selectinload

from app.models.committee import Committee, committee_members
from app.models.meeting import Meeting, MeetingStatus
from app.models.meeting_minutes import (
    MeetingMinutes,
    MeetingMinutesReviewer,
    MeetingMinutesReviewStatus,
    MeetingMinutesSignature,
    MeetingMinutesStage,
)
from app.models.role import DEPARTMENT_SCOPES
from app.models.user import User
from app.services import committee_service, meeting_service, user_signature_service
from app.services.committee_access import CommitteeAccess
from app.services.minutes_general import sections as general_sections
from app.services.minutes_general import snapshot as general_snapshot

# ============================== القوالب الثابتة (Hardcoded) ==============================
# لا واجهة إدارة قوالب بعد (لمى أجّلت هذا القرار صراحة لمرحلة لاحقة) —
# ثلاثة قوالب فقط، بأسماء لمى الصريحة. الفرق بينها Layout فعلي لا مجرد
# اسم: executive/formal أقسامهما ثابتة (قائمة نصوص أدناه)، بينما detailed
# ليس له أقسام ثابتة إطلاقًا — أقسامه تُبنى ديناميكيًا بند بند من جدول
# أعمال الاجتماع الفعلي (_build_sections_from_template أدناه)، فكل محضر
# "تفصيلي" له عدد أقسام مختلف بحسب عدد بنود اجتماعه.

MINUTES_TEMPLATES: dict[str, dict] = {
    "executive": {
        "id": "executive",
        "name": "القالب التنفيذي",
        "description": "قالب مختصر وتنفيذي يركّز على الملخص التنفيذي وأبرز النقاط دون تفاصيل المداولات.",
        "sections": [
            "الملخص التنفيذي",
            "أبرز النقاط",
            "القرارات",
            "المهام",
            "النقاط المعلقة",
            "المتابعة القادمة",
        ],
    },
    "formal": {
        "id": "formal",
        "name": "القالب الرسمي",
        "description": "قالب رسمي كامل يوثّق كل مجريات الاجتماع من الحضور حتى التوقيعات.",
        "sections": [
            "بيانات الاجتماع",
            "الحضور",
            "جدول الأعمال",
            "مجريات المناقشة",
            "القرارات والتوصيات",
            "المهام والإجراءات",
            "التوصيات",
            "الاجتماع القادم",
            "التوقيعات",
        ],
    },
    "detailed": {
        "id": "detailed",
        "name": "القالب التفصيلي",
        "description": "يربط كل بند من جدول الأعمال بمناقشته وقراره ومهامه — قسم مستقل لكل بند فعلي بالاجتماع.",
        "sections": [],  # ديناميكي — راجعي _build_sections_from_template.
    },
    # القالب العام (طلب صاحب المشروع 2026-11-15) — بشكل محضر وادي مكة المعتمد.
    # أقسامه مُهيكلة (kind) وتتزامن مع بيانات الاجتماع حتى تُعدَّل يدويًا —
    # المنطق كاملًا في app/services/minutes_general (لا في هذا الملف).
    general_sections.TEMPLATE_ID: {
        "id": general_sections.TEMPLATE_ID,
        "name": general_sections.TEMPLATE_NAME,
        "description": general_sections.TEMPLATE_DESCRIPTION,
        "sections": [
            "الترويسة (التاريخ، المكان، الزمان، الموضوع)",
            "العنوان ورقم الاجتماع",
            "الفقرة الافتتاحية",
            "أعضاء اللجنة (الصفة، آلية الحضور، الحالة)",
            "الحاضرون من خارج اللجنة",
            "فقرة الافتتاح",
            "جدول الأعمال",
            "مناقشة أعضاء اللجنة",
            "لكل موضوع: الحيثيات والقرار المرقّم",
            "الختام",
            "التوقيعات",
        ],
    },
}


class MinutesNotFoundError(Exception):
    """المحضر (أو الاجتماع المرتبط به) غير موجود — تُترجَم إلى 404."""


class MinutesForbiddenError(Exception):
    """محاولة إجراء غير مسموح بها لهذا المستخدم تحديدًا — تُترجَم إلى 403."""


class MinutesInvalidStateError(Exception):
    """محاولة إجراء لا تناسب مرحلة المحضر الحالية — تُترجَم إلى 409."""


class MinutesValidationError(Exception):
    """خطأ تحقق من بيانات العمل — تُترجَم إلى 400."""


class MinutesSectionConflictError(MinutesInvalidStateError):
    """
    تعديل قسم في القالب العام بنسخة قديمة (rev) — تُترجَم إلى 409، وتحمل
    current_section (نسخة القسم الحالية) حتى تعرضها الواجهة وتعيد التعديل.
    """

    def __init__(self, message: str, current_section: dict):
        super().__init__(message)
        self.current_section = current_section


# ============================== تحميل وتحقق الصلاحية ==============================


async def _load_committee(db: AsyncSession, committee_id: uuid.UUID) -> Committee:
    result = await db.execute(select(Committee).where(Committee.committee_id == committee_id))
    committee = result.scalar_one_or_none()
    if committee is None:
        raise MinutesNotFoundError("اللجنة غير موجودة")
    return committee


async def _load_meeting(
    db: AsyncSession,
    meeting_id: uuid.UUID,
    *,
    with_committee_members: bool = False,
    with_agenda_items: bool = False,
    with_participants: bool = False,
) -> Meeting:
    # تحقيق أداء لاما 2026-09-13 — إصلاح N+1 الثاني (بعد _load_minutes_row
    # بتاريخ 2026-09-12): committee وchair/members الفرعيين كانوا يُحمَّلون
    # عبر lazy="selectin" الافتراضي بدون تنسيق استعلام واحد وقت الجلب.
    # الحل: .options(selectinload) صريح هنا لـchair.
    #
    # إصلاح 2026-09-13 (الجذري، بعد إثبات كامل بالـinstrumentation الجديد —
    # راجعي تقرير caller-tagged trace): تبيّن إن lazy="selectin" مو مجرد
    # "يحتاج .options() صريح ليتجمّع" — هي أصلًا EAGER STRATEGY افتراضية
    # على مستوى الـModel نفسه (User.role، User.job_title، Committee.members،
    # Committee.member_roles، Meeting.creator، Meeting.participants،
    # Meeting.agenda_items...) تنطلق تلقائيًا بمجرد تحميل أي Meeting/
    # Committee/User، بغض النظر عن .options() الصريحة اللي تغطي بس المسار
    # المطلوب ولا توقف الباقي. النتيجة المُثبَتة بالتتبّع: هذا الاستعلام
    # الواحد كان يجرّ تلقائيًا creator + participants + agenda_items +
    # committee.members + committee.member_roles + سلسلة role/job_title/
    # permissions كاملة لكل من: الرئيس، المُنشئ، وكل عضو لجنة — 30 استعلام
    # إضافي من أصل 32 بهذه الدالة وحدها، ولا شيء منها يُستخدَم فعليًا
    # بمسار GET /minutes (تحقّقتُ: _system_scope_allows تلمس فقط
    # committee.chair.dep_id، عمود خام لا علاقة).
    #
    # هذه دالة مشتركة بمواقع استخدام متعددة (راجعي grep _load_meeting_and_
    # committee) — قبل حذف أي شيء تحققتُ من كل موقع: _all_committee_members
    # (تستخدمها select_template وsend_for_signature فقط) تحتاج فعليًا
    # committee.members وcommittee.chair — لذا with_committee_members
    # صار معامل صريح يفعّلها بس لمن يحتاجها. list_templates_for_meeting
    # وحدها تحتاج meeting.agenda_items — with_agenda_items لنفس السبب.
    # لا أحد يلمس .chair.role أو .chair.job_title أو .creator أو
    # .member_roles بأي مكان بهذا الملف (تحقّقتُ بـgrep على الملف كامل) —
    # noload صريح وآمن لكل هذي بكل الحالات.
    #
    # إضافة 2026-09-14 (توحيد GET /{meeting_id}/minutes/detail — راجعي
    # get_minutes_detail أدناه): .participants كانت noload دومًا لأن لا
    # أحد بهذا الملف يلمسها — لكن صفحة المحضر (MeetingMinutesPage.tsx)
    # تعرض meeting.participants فعليًا بتبويبي "المحرر"/"عرض المحضر"، وكانت
    # تجيبهم عبر useMeetingDetailForMinutes (قسم الاجتماعات) بطلب منفصل.
    # with_participants صار معامل صريح بنفس نمط with_committee_members —
    # يفعّلها فقط get_minutes_detail، وselectinload (مو joinedload) لأنها
    # نفس نوع العلاقة many-to-many لـcommittee.members (تفادي أي ضرب
    # ديكارتي مع مجموعة agenda_items الشقيقة بنفس الاستعلام).
    from app.core import perf_probe as _perf_probe

    _perf_probe.mark("meeting.eager_load_v5_joined_scalars_active")

    # تحسين إضافي 2026-09-13 (بعد إثبات نجاح إزالة الـcascade — 65->15
    # استعلام): meeting->committee->chair سلسلة scalar بحتة (many-to-one
    # في الاتجاهين، بلا أي collection) — لا داعي لها تُجلَب بـselectinload
    # (round trip منفصل لكل مستوى)، تقدر تندمج بـJOIN واحد ضمن نفس استعلام
    # meetings عبر joinedload بدون أي خطر تكرار صفوف (collection واحدة =
    # صفر تكرار، فـ.unique() غير مطلوبة هنا).
    committee_load = joinedload(Meeting.committee)
    chair_load = committee_load.joinedload(Committee.chair)

    options = [
        chair_load,
        chair_load.noload(User.role),
        chair_load.noload(User.job_title),
        committee_load.noload(Committee.member_roles),
        noload(Meeting.creator),
    ]
    if with_committee_members:
        options.append(committee_load.selectinload(Committee.members))
    else:
        options.append(committee_load.noload(Committee.members))
    if with_agenda_items:
        options.append(selectinload(Meeting.agenda_items))
    else:
        options.append(noload(Meeting.agenda_items))
    if with_participants:
        participants_load = selectinload(Meeting.participants)
        options.append(participants_load)
        options.append(participants_load.noload(User.role))
        options.append(participants_load.noload(User.job_title))
    else:
        options.append(noload(Meeting.participants))

    with _perf_probe.caller(
        f"_load_meeting[v5: joined scalars (committee/chair) + no-cascade; with_committee_members={with_committee_members}, "
        f"with_agenda_items={with_agenda_items}, with_participants={with_participants}]"
    ):
        result = await db.execute(
            select(Meeting)
            .where(Meeting.meeting_id == meeting_id)
            .options(*options)
        )
    meeting = result.scalar_one_or_none()
    if meeting is None or meeting.is_deleted:
        raise MinutesNotFoundError("الاجتماع غير موجود")
    # إصلاح 2026-09-09 (بلاغ لاما — اجتماع منتهي وقته المجدول يظل يظهر
    # "الاجتماع لم ينتهِ بعد" بقسم المحاضر): بدون هذا السطر كان status
    # يُقرأ خامًا من القاعدة كما هو، وقد يبقى عالقًا على upcoming/ongoing
    # لو ما مرّ على نفس الاجتماع أي طلب كتابة (تعديل/انضمام) يُحدّثه —
    # meeting_service.sync_meeting_status هي نفس دالة التحويل الكسول
    # المستخدَمة بمسار "الاجتماعات" العادي (راجعي docstring هناك)،
    # أصبحت عامة تحديدًا عشان تُستدعى هنا وتُبقي الحالتين متطابقتين.
    meeting_service.sync_meeting_status(meeting)
    return meeting


def _all_committee_members(committee: Committee) -> list[User]:
    """كل أعضاء اللجنة بمن فيهم رئيسها — نفس مصدر التوقيع/المراجعة
    المتوقَّع (مطابق تمامًا لـmeeting_service._all_committee_members،
    نسخة محلية لأن دوال meeting_service بـ_ خاصة بملفها فقط)."""
    members = list(committee.members)
    if committee.chair is not None and committee.chair_user_id not in {m.user_id for m in members}:
        members.append(committee.chair)
    return members


def _system_scope_allows(actor: User, committee: Committee, code: str) -> bool:
    scope = actor.scope_for(code)
    if scope == "all":
        return True
    if scope in DEPARTMENT_SCOPES:
        # department: إدارته فقط — department_tree: إدارته وما تحتها (0048).
        committee_dep_id = committee.chair.dep_id if committee.chair else None
        return actor.scope_covers_department(scope, committee_dep_id)
    return False


async def _has_access(db: AsyncSession, actor: User, committee: Committee, code: str) -> bool:
    if _system_scope_allows(actor, committee, code):
        return True
    committee_role_codes = await committee_service.get_committee_role_permission_codes(
        db, user_id=actor.user_id, committee_id=committee.committee_id
    )
    return code in committee_role_codes


async def _require_access(
    db: AsyncSession, actor: User, committee: Committee, code: str, message: str
) -> None:
    if not await _has_access(db, actor, committee, code):
        raise MinutesForbiddenError(message)


async def _is_committee_member(db: AsyncSession, committee: Committee, user_id: uuid.UUID) -> bool:
    """
    الهدف:
    التحقق من أن المستخدم عضو في هذه اللجنة تحديدًا (رئيسها أو عضو فيها).

    المسؤولية:
    تُستخدم لبوابة المراجعة الاختيارية (submit_review / can_review) — المراجعة
    رأي من أعضاء اللجنة نفسها، فلا يكفي امتلاك صلاحية minutes.review بنطاق
    نظامي (مثل نائب الرئيس التنفيذي) لمن ليس عضوًا.

    المدخلات:
    - db: جلسة قاعدة البيانات.
    - committee: اللجنة (مُحمَّلة؛ يُقرأ منها chair_user_id فقط).
    - user_id: معرّف المستخدم المراد فحصه (يُؤخذ من التوكن، لا من الطلب).

    المخرجات:
    - bool: True لو المستخدم رئيس اللجنة أو له صف بـcommittee_members.

    التأثيرات الجانبية:
    - قراءة فقط (استعلام EXISTS واحد، ولا شيء لو كان هو الرئيس).
    """
    if committee.chair_user_id == user_id:
        return True
    result = await db.execute(
        select(committee_members.c.user_id)
        .where(
            committee_members.c.committee_id == committee.committee_id,
            committee_members.c.user_id == user_id,
        )
        .limit(1)
    )
    return result.first() is not None


async def _can_review(db: AsyncSession, actor: User, committee: Committee, access: CommitteeAccess | None = None) -> bool:
    """
    الهدف:
    مصدر الحقيقة الواحد لسؤال "هل يقدر هذا المستخدم يسجّل مراجعة على محضر
    هذه اللجنة؟" — تستخدمه submit_review (للمنع) وget_minutes_detail (لإرجاع
    can_review للواجهة) بنفس القاعدة حرفيًا.

    قواعد العمل (قرار لاما 2026-11-17 — المراجعة اختيارية):
    - صلاحية minutes.review (نظامية أو دور لجنة) — يتحكم بها الأدمن من شاشة
      الأدوار والصلاحيات.
    - و عضوية اللجنة نفسها (راجعي _is_committee_member).

    المدخلات:
    - access: فاحص صلاحيات موجود مسبقًا (اختياري) لإعادة استخدام أكواد أدوار
      اللجان المجلوبة بنفس الطلب بدل استعلام جديد.

    المخرجات:
    - bool.
    """
    has_permission = (
        await access.has(committee, "minutes.review")
        if access is not None
        else await _has_access(db, actor, committee, "minutes.review")
    )
    if not has_permission:
        return False
    return await _is_committee_member(db, committee, actor.user_id)


async def _load_meeting_and_committee(
    db: AsyncSession,
    meeting_id: uuid.UUID,
    *,
    with_committee_members: bool = False,
    with_agenda_items: bool = False,
    with_participants: bool = False,
) -> tuple[Meeting, Committee]:
    # تصحيح 2026-09-13: التعليق القديم هنا كان يفترض أن committee تُحمَّل
    # ضمن نفس استعلام meeting تلقائيًا بمجرد lazy="selectin" — تبيّن بالقياس
    # الفعلي إن هذا غير صحيح. الإصلاح الحقيقي داخل _load_meeting نفسها.
    # with_committee_members/with_agenda_items/with_participants يُمرَّران
    # لمن يحتاجها فعليًا (select_template تحتاج الأولين، send_for_signature
    # تحتاج الأول فقط، get_minutes_detail تحتاج الأخيرين) — راجعي التعليق
    # الكامل بـ_load_meeting.
    meeting = await _load_meeting(
        db,
        meeting_id,
        with_committee_members=with_committee_members,
        with_agenda_items=with_agenda_items,
        with_participants=with_participants,
    )
    committee = meeting.committee
    return meeting, committee


# استثناء مقصود من FR-MIN-001 (قرار لاما 2026-11-09): المواصفة تنص على
# إتاحة المحضر "بعد انتهاء الاجتماع"، لكن المطلوب الآن إتاحته فور إنشاء
# الاجتماع (كل الحالات بما فيها upcoming/ongoing). الحالات المسموحة مجمّعة
# بهذا الثابت الواحد — لإرجاع سلوك المواصفة الأصلي يكفي تقليصه إلى
# (finished, recorded).
MINUTES_AVAILABLE_STATUSES: tuple[MeetingStatus, ...] = (
    MeetingStatus.upcoming,
    MeetingStatus.ongoing,
    MeetingStatus.finished,
    MeetingStatus.recorded,
)


def _require_meeting_finished(meeting: Meeting) -> None:
    """بوابة إتاحة المحضر حسب حالة الاجتماع (راجعي MINUTES_AVAILABLE_STATUSES أعلاه
    — استثناء موثّق من FR-MIN-001)."""
    if meeting.status not in MINUTES_AVAILABLE_STATUSES:
        raise MinutesInvalidStateError("لا يمكن إعداد محضر الاجتماع في حالته الحالية")


# تحقيق أداء لاما 2026-09-12 — إصلاح N+1 (مؤكَّد بقياس فعلي: 47 استعلام
# متسلسل، 17.5 ثانية إجمالًا على /minutes حقيقي). owner/reviewers/
# signatures كلها lazy="selectin" بالموديلات — هذا كان يسبب N+1 قبل
# 2026-09-12 (كل reviewer/signature يتحمّل لحاله بدل دفعة واحدة).
#
# إصلاح 2026-09-13 (الجذري): الإصلاح الأول (2026-09-12) كان يضيف
# selectinload صريح لسلسلة user → role → role_permission_links →
# permission وuser → job_title لكل من owner/reviewers/signatures —
# هذا صحّح التجميع (batching)، لكن تحقّقتُ الآن من app/api/v1/meetings.py
# (_minutes_out) وapp/schemas/meeting_minutes.py: الاستجابة تستخدم
# CommitteeMemberUserOut حصرًا لهذي الحقول الثلاثة — وهو schema يحتوي
# فقط user_id/first_name/middle_name/last_name/email، بلا أي حقل دور
# أو مسمى وظيفي أو صلاحية. يعني كامل سلسلة role/job_title هذي محمَّلة
# دومًا بلا أي استهلاك فعلي بأي مسار من مسارات /minutes (تحقّقتُ: كل
# نقاط GET/POST/PUT الخاصة بالمحاضر بـmeetings.py ترجع نفس MeetingMinutesOut
# عبر نفس _minutes_out). الحل: noload صريح بدل selectinload — يمنع
# التحميل التلقائي (lazy="selectin" الافتراضي بالموديل) كليًا لهذا
# المسار، بدل تحسين تجميعه فقط.
def _user_eager_options(user_relationship):
    return (
        user_relationship.noload(User.role),
        user_relationship.noload(User.job_title),
    )


async def _load_minutes_row(db: AsyncSession, meeting_id: uuid.UUID) -> MeetingMinutes | None:
    # علامة تحقّق مؤقتة (تحقيق أداء لاما 2026-09-12): تثبت إن هذا الإصدار
    # فعليًا هو اللي يشتغل بالإنتاج، لا نفترض بس من "Live" باللوحة —
    # نفس درس الكاش القديم اللي صار بالتحقيق السابق.
    from app.core import perf_probe as _perf_probe

    _perf_probe.mark("minutes.eager_load_v6_single_round_trip_active")

    # تحسين إضافي 2026-09-13 (v5): owner scalar بحتة — joinedload تدمجها
    # بنفس استعلام meeting_minutes. reviewers/signatures كانتا selectinload
    # (round trip منفصل لكل واحدة)، لكن .user الخاص بكل صف منها scalar
    # بحتة أيضًا (many-to-one) — joinedload هنا تدمجه بنفس استعلام selectin
    # الفرعي لتلك الدفعة (reviewer/signature + مستخدمه بـJOIN واحد) بدل
    # round trip ثالث منفصل، بلا أي خطر تكرار (كل صف reviewer/signature
    # له مستخدم واحد بالضبط). النتيجة وقتها: 3 round trips (رئيسي +
    # reviewers+user + signatures+user).
    #
    # v6 (2026-09-13، مرحلة "قلّلي round trips الفعلية لا الـN+1 فقط" —
    # طلب لاما الصريح: لا تكتفي بإخفاء N+1 خلف batching، قلّلي الرحلات
    # نفسها): محضر واحد بالضبط لكل اجتماع (meeting_id فريد)، وreviewers/
    # signatures عادة عدد صغير جدًا (أعضاء لجنة واحدة، عادة أقل من 10-15
    # لكل منهما) — لا داعٍ إطلاقًا لبقائهما كـselectinload (رحلتان
    # منفصلتان). تحويلهما لـjoinedload يدمج الكل (المحضر + مالكه +
    # المراجعون ومستخدموهم + الموقّعون ومستخدموهم) بـJOIN واحد ضمن
    # round trip واحد فقط. الاحتياط المطلوب: joinedload لمجموعتين شقيقتين
    # (reviewers وsignatures) بنفس المستوى ينتج ضربًا ديكارتيًا جزئيًا
    # بعدد الصفوف الخام (عدد المراجعين × عدد الموقّعين) — SQLAlchemy يزيل
    # هذا التكرار بأمان ويعيد بناء كلتا المجموعتين بشكل صحيح طالما استُخدم
    # .unique() على النتيجة (نفس النمط الموثّق والمُختبَر فعليًا بمشروعنا
    # بـcommittee_service.get_committee_role_permission_codes وuser_service.
    # get_user لسلسلة role→role_permission_links). الترتيب (order_by
    # المعرَّف على مستوى العلاقة بالموديل) يبقى محفوظًا لأن SQLAlchemy
    # يطبّق ORDER BY الخاص بكل علاقة داخل نفس الاستعلام المُدمَج تلقائيًا.
    # الحجم الإضافي المنقول (تكرار أعمدة meeting_minutes/owner بعدد صفوف
    # الضرب الديكارتي) مقبول جدًا هنا مقابل إلغاء 2 round trip كاملين
    # (~700-800ms) لكل عرض محضر واحد.
    stmt = (
        select(MeetingMinutes)
        .where(MeetingMinutes.meeting_id == meeting_id)
        .options(
            *_user_eager_options(joinedload(MeetingMinutes.owner)),
            *_user_eager_options(
                joinedload(MeetingMinutes.reviewers).joinedload(MeetingMinutesReviewer.user)
            ),
            *_user_eager_options(
                joinedload(MeetingMinutes.signatures).joinedload(MeetingMinutesSignature.user)
            ),
        )
    )
    with _perf_probe.caller(
        "_load_minutes_row[v6: single round trip — owner+reviewers+user+signatures+user all joined]"
    ):
        result = await db.execute(stmt)
    return result.unique().scalar_one_or_none()


async def _load_minutes_or_404(db: AsyncSession, meeting_id: uuid.UUID) -> MeetingMinutes:
    minutes = await _load_minutes_row(db, meeting_id)
    if minutes is None:
        raise MinutesNotFoundError("لم يبدأ إعداد محضر لهذا الاجتماع بعد")
    return minutes


async def load_meeting(db: AsyncSession, meeting_id: uuid.UUID) -> Meeting:
    """تحميل عام (بدون _) للاجتماع — تستخدمه طبقة الـAPI فقط لبناء نص
    الإشعارات بعد نجاح send_for_signature/sign_minutes (عنوان الاجتماع)،
    بلا تكرار فحص صلاحية meetings.view (الفعل نفسه محمي أصلًا بصلاحية
    minutes.* المناسبة قبل الوصول لهذه النقطة)."""
    return await _load_meeting(db, meeting_id)


# ============================== القوالب ==============================


def list_templates() -> list[dict]:
    return list(MINUTES_TEMPLATES.values())


async def list_templates_for_meeting(
    db: AsyncSession, *, meeting_id: uuid.UUID, actor: User
) -> list[dict]:
    """FR-MIN-003 — عرض قوالب المحاضر المعتمدة، لرئيس اللجنة فقط (استعراض
    القوالب واختيار أحدها كلاهما من مسؤولية رئيس اللجنة حصرًا بالمواصفة؛
    الأعضاء لا يُفترض أن تُعرض لهم القوالب إطلاقًا — فقط اسم القالب المختار
    بعد اعتماده، عبر MeetingMinutesOut.template_name أدناه).

    تصحيح 2026-09-15 (بلاغ لاما — الأعضاء كانوا يشوفون تبويب/قائمة القوالب
    كاملة رغم عدم قدرتهم على الاختيار، يخالف FR-MIN-003 صراحة): كان هذا
    التحقق مخفَّفًا مؤقتًا إلى "minutes.view" (إصلاح 2026-09-13) لأن الفرونت
    وقتها كان يستدعي هذا الـendpoint تلقائيًا لكل زائر لصفحة المحضر بلا
    استثناء، فكان يفشل بـ403 لأي عضو عادي بمجرد فتح التبويب. الإصلاح الجذري
    الصحيح: الفرونت الآن لا يستدعي هذا الـendpoint إطلاقًا إلا لرئيس
    اللجنة/الأدمن (canManage — راجعي MeetingMinutesPage.tsx)، فرجعت هذي
    الصلاحية لتطابق التوثيق والمواصفة الأصليين حرفيًا بدل تخفيفها.
    """
    meeting, committee = await _load_meeting_and_committee(db, meeting_id)
    _require_meeting_finished(meeting)
    await _require_access(
        db, actor, committee, "minutes.templates.view", "ليست لديك صلاحية عرض قوالب المحضر"
    )
    return list_templates()


def template_name_for(template_id: str | None) -> str | None:
    """اسم القالب المعروض (عربي) لمعرّف قالب معيّن — تستخدمها طبقة الـAPI
    (meetings.py::_minutes_out) لتضمين اسم القالب المختار مباشرة بـ
    MeetingMinutesOut.template_name، بحيث يعرف الأعضاء اسم القالب المختار
    (FR-MIN-003 البند الثالث) بدون حاجتهم لاستدعاء list_templates_for_meeting
    المحمي برئيس اللجنة فقط."""
    if template_id is None:
        return None
    template = MINUTES_TEMPLATES.get(template_id)
    return template["name"] if template else None


def _build_sections_from_template(template_id: str, meeting: Meeting) -> list[dict]:
    template = MINUTES_TEMPLATES[template_id]
    if template_id == "detailed":
        agenda_items = sorted(meeting.agenda_items, key=lambda a: a.sort_order)
        if not agenda_items:
            # لا بنود أجندة مسجّلة — نتجنّب محضرًا بلا أي قسم إطلاقًا.
            return [
                {"id": str(uuid.uuid4()), "title": "ملاحظات عامة", "body": "", "order": 0}
            ]
        return [
            {
                "id": str(uuid.uuid4()),
                "title": item.title,
                "body": "المناقشة:\n\nالقرار:\n\nالمهام المرتبطة:\n",
                "order": index,
            }
            for index, item in enumerate(agenda_items)
        ]
    return [
        {"id": str(uuid.uuid4()), "title": title, "body": "", "order": index}
        for index, title in enumerate(template["sections"])
    ]


# ============================== القالب العام: المزامنة ==============================


def is_general(minutes: MeetingMinutes | None) -> bool:
    """هل المحضر مبني على "القالب العام"؟ (أقسامه مُهيكلة وتتزامن مع الاجتماع)."""
    return minutes is not None and minutes.template_id == general_sections.TEMPLATE_ID


async def _lock_minutes_row(db: AsyncSession, meeting_id: uuid.UUID) -> None:
    """
    الهدف: قفل صف المحضر (SELECT ... FOR UPDATE) حتى نهاية المعاملة.
    السبب: الأقسام كلها في عمود JSONB واحد — بدون القفل، حفظان متزامنان
    لقسمين مختلفين يقرأ كل منهما النسخة نفسها ويكتب فوق الآخر. مع القفل
    يتسلسلان، والثاني يقرأ نسخة الأول قبل ما يدمج تعديله.
    """
    await db.execute(
        select(MeetingMinutes.minutes_id).where(MeetingMinutes.meeting_id == meeting_id).with_for_update()
    )


async def _sync_general(
    db: AsyncSession, *, minutes: MeetingMinutes, meeting: Meeting, committee: Committee
) -> bool:
    """
    الهدف: تحديث الأجزاء التلقائية في محضر "القالب العام" من بيانات الاجتماع
    الحالية (الحضور، الضيوف، البنود، وقت الانتهاء...) وحفظها لو تغيّرت.

    القواعد: فقط أثناء التحضير (preparing) — بعد الاعتماد المحضر مُجمَّد. الحقول
    المعدّلة يدويًا لا تتغير (راجعي minutes_general/sections.py).

    المخرجات: True لو تغيّر شيء وانحفظ (المستدعي يبثّه لبقية الحاضرين).
    التأثيرات الجانبية: قد يكتب meeting_minutes.sections (بقفل الصف) — بدون commit.
    """
    if not is_general(minutes) or minutes.stage != MeetingMinutesStage.preparing:
        return False
    snap = await general_snapshot.load_snapshot(db, meeting, committee)
    synced = general_sections.sync_sections(minutes.sections, snap)
    if synced == minutes.sections:
        return False
    # تغيّر شيء: نقفل الصف ونعيد الحساب على أحدث نسخة (ممكن أحد حفظ بينهما).
    await _lock_minutes_row(db, meeting.meeting_id)
    await db.refresh(minutes, attribute_names=["sections", "stage"])
    if minutes.stage != MeetingMinutesStage.preparing:
        return False
    synced = general_sections.sync_sections(minutes.sections, snap)
    if synced == minutes.sections:
        return False
    minutes.sections = synced
    await db.flush()
    return True


async def select_template(
    db: AsyncSession, *, meeting_id: uuid.UUID, actor: User, template_id: str
) -> MeetingMinutes:
    if template_id not in MINUTES_TEMPLATES:
        raise MinutesValidationError("قالب غير معروف")

    # يحتاج committee.members (لتعبئة المراجعين عبر _all_committee_members
    # أدناه) وmeeting.agenda_items (لبناء أقسام القالب "detailed" عبر
    # _build_sections_from_template) — لذا يفعّل الاثنين صراحة، بخلاف
    # باقي دوال هذا الملف.
    meeting, committee = await _load_meeting_and_committee(
        db, meeting_id, with_committee_members=True, with_agenda_items=True
    )
    _require_meeting_finished(meeting)
    await _require_access(
        db, actor, committee, "minutes.templates.select", "ليست لديك صلاحية اختيار قالب المحضر"
    )

    minutes = await _load_minutes_row(db, meeting_id)
    if minutes is None:
        minutes = MeetingMinutes(meeting_id=meeting_id, owner_user_id=actor.user_id)
        db.add(minutes)
    elif minutes.stage not in (MeetingMinutesStage.none, MeetingMinutesStage.preparing):
        raise MinutesInvalidStateError("لا يمكن تغيير القالب بعد إرسال المحضر للمراجعة")

    minutes.template_id = template_id
    if template_id == general_sections.TEMPLATE_ID:
        # القالب العام: يُبنى من بيانات الاجتماع الحالية ويتزامن معها لاحقًا.
        snap = await general_snapshot.load_snapshot(db, meeting, committee)
        minutes.sections = general_sections.sync_sections(None, snap)
    else:
        minutes.sections = _build_sections_from_template(template_id, meeting)
    minutes.stage = MeetingMinutesStage.preparing
    if minutes.owner_user_id is None:
        minutes.owner_user_id = actor.user_id

    # تحديث 2026-11-17 (قرار لاما — المراجعة اختيارية): لا تُعبَّأ قائمة
    # مراجعين تلقائيًا بعد الآن. كانت سابقًا (قرار 2026-09-10) تضيف كل أعضاء
    # اللجنة كمراجعين "بانتظار المراجعة"، فيظهر للعضو زر مراجعة وهو لا يملك
    # صلاحية minutes.review أصلًا (403). الآن صف المراجع يُنشأ فقط عند تسجيل
    # مراجعة فعلية (راجعي submit_review)، ومن يراجع يحدده الأدمن عبر شيك بوكس
    # "مراجعة المحضر وإبداء الرأي" بشاشة الأدوار والصلاحيات.

    # تحسين أداء 2026-10-28: إعادة التحميل داخل نفس المعاملة قبل commit (بعد flush) بدل بعده — توفّر رحلتي BEGIN/ROLLBACK لمعاملة قراءة ثانية.
    await db.flush()
    result = await _load_minutes_or_404(db, meeting_id)
    await db.commit()
    return result


# ============================== عرض / تعديل المحتوى ==============================


async def get_or_create_minutes(db: AsyncSession, *, meeting_id: uuid.UUID, actor: User) -> MeetingMinutes:
    meeting, committee = await _load_meeting_and_committee(db, meeting_id)
    await _require_access(db, actor, committee, "minutes.view", "ليست لديك صلاحية لعرض محضر هذا الاجتماع")

    minutes = await _load_minutes_row(db, meeting_id)
    if minutes is not None:
        # القالب العام: تحديث الأجزاء التلقائية قبل العرض (راجعي _sync_general).
        if await _sync_general(db, minutes=minutes, meeting=meeting, committee=committee):
            minutes = await _load_minutes_or_404(db, meeting_id)
            await db.commit()
        return minutes

    _require_meeting_finished(meeting)
    minutes = MeetingMinutes(meeting_id=meeting_id)
    db.add(minutes)
    # تحسين أداء 2026-10-28: إعادة التحميل داخل نفس المعاملة قبل commit (بعد flush) بدل بعده — توفّر رحلتي BEGIN/ROLLBACK لمعاملة قراءة ثانية.
    await db.flush()
    result = await _load_minutes_or_404(db, meeting_id)
    await db.commit()
    return result


async def get_minutes_detail(db: AsyncSession, *, meeting_id: uuid.UUID, actor: User) -> dict:
    """توحيد أداء (التوصية الثانية بتقرير لاما 2026-09-14 عن أداء صفحة
    المحضر — راجعي رأس هذا الملف للتوصية الأولى المُنفَّذة سابقًا بإيقاف
    perf_trace_middleware بالإنتاج): تستبدل 5 طلبات HTTP منفصلة كانت
    MeetingMinutesPage.tsx تطلقها (useMeetingDetailForMinutes +
    useCommitteeDetail + useMeetingMinutes + useMinutesTemplates +
    useMeetingExtractedItems) بنداء واحد فقط، بنفس فلسفة
    list_minutes_summaries أعلاه (تجميع بدل تعدد). أهم فرق: useCommitteeDetail
    بالواجهة القديمة كانت Network Waterfall حقيقي (تنتظر meeting.committee_id
    من الطلب الأول قبل أن تبدأ حتى) — هنا committee تُحمَّل ضمن نفس استعلام
    meeting مباشرة (راجعي _load_meeting: joinedload لسلسلة meeting→committee→
    chair).

    منطق كل جزء مطابق تمامًا للدالة المستقلة المقابلة له (بلا أي تغيير
    بالسلوك، توحيد فقط):
    - meeting/committee/الصلاحية (minutes.view) ومحضر (إنشاء تلقائي لو
      غير موجود): مطابق حرفيًا لـget_or_create_minutes أعلاه.
    - templates: مطابق لما تعيده list_templates_for_meeting لو الاجتماع
      منتهٍ — لكن بدل استدعائها (وهي تكرر تحميل meeting/فحص الصلاحية من
      الصفر وترفع 409 لو لم ينتهِ الاجتماع)، نفس الشرط (meeting.status
      finished/recorded) يُفحص هنا مباشرة ونعيد [] بهدوء بدل 409 "صامت" —
      هذا بالضبط الفخ الذي وثّقه تقرير الأداء (list_templates_for_meeting
      كانت تُستدعى من الواجهة القديمة كطلب متوازٍ مستقل حتى قبل أن يُعرف
      إن كان الاجتماع منتهيًا أصلًا بالواجهة، فترفع 409 مهدورًا في أغلب
      الحالات). تصحيح 2026-09-15 (بلاغ لاما — الأعضاء يشوفون قائمة القوالب
      كاملة عبر هذي النقطة الموحَّدة رغم تقييد list_templates_for_meeting
      بصلاحية "minutes.templates.view" لرئيس اللجنة فقط، لأن هذي الدالة
      كانت تبني templates محليًا بشرط حالة الاجتماع فقط بدون أي فحص
      صلاحية): أضفنا نفس فحص "minutes.templates.view" هنا (بهدوء أيضًا —
      [] بدل رفع استثناء يوقف الاستجابة الموحَّدة كاملة، بنفس فلسفة
      extracted_items أدناه)، فيتطابق سلوك النقطتين تمامًا (FR-MIN-003).
    - extracted_items: تتطلب صلاحية meetings.draft.view (مختلفة عن
      minutes.view أعلاه) — مستخدمة تملك عرض المحضر لكن لا تملك عرض
      المسودة تحصل هنا على قائمة فارغة بهدوء بدل 403 يوقف الصفحة كاملة،
      مطابق تمامًا للسلوك الصامت اللي كانت الواجهة القديمة تطبّقه أصلًا
      محليًا (extractedItemsQuery.data ?? []).

    يستخدم مخططات خفيفة مخصَّصة (MinutesDetailMeetingOut/
    MinutesDetailCommitteeOut بـschemas/meeting_minutes.py) بدل MeetingOut/
    CommitteeOut الكاملين — عمدًا: هذان الأخيران يتطلبان حقولًا (creator،
    members، member_roles) غير محمَّلة أصلًا بمسار _load_meeting_and_committee
    المُحسَّن هنا (noload صريح لها)، ولا تستخدمها صفحة المحضر إطلاقًا
    (تحقّقتُ بـgrep كامل على MeetingMinutesPage.tsx: فقط participants/
    agenda_items من الاجتماع، وname/chair_user_id من اللجنة) — نفس فلسفة
    MinutesSummaryOut الموثّقة بـschemas/meeting_minutes.py."""
    meeting, committee = await _load_meeting_and_committee(
        db, meeting_id, with_agenda_items=True, with_participants=True
    )
    # فحوص الصلاحية الثلاثة بهذي الدالة (عرض/تعديل/القوالب) بأكواد دور لجنة
    # تُجلب مرة واحدة (CommitteeAccess — نفس قاعدة _has_access حرفيًا) بدل
    # استعلام مستقل لكل كود (إعادة هيكلة 2026-10-24).
    access = CommitteeAccess(db, actor)
    if not await access.has(committee, "minutes.view"):
        raise MinutesForbiddenError("ليست لديك صلاحية لعرض محضر هذا الاجتماع")

    # إضافة 2026-09-15 (بلاغ لجين — عضوة لجنة عادية جرّبت تكتب بمحضر
    # فما قدرت رغم امتلاكها صلاحية minutes.update فعليًا حسب دورها باللجنة):
    # الفرونت (MeetingMinutesPage.tsx) كان يقرر "تقدر تعدّل؟" محليًا بشرط
    # مبسّط وناقص (رئيسة اللجنة حرفيًا أو صلاحية نظامية عامة 'all' فقط) —
    # يتجاهل تمامًا صلاحيات الدور *داخل هذي اللجنة تحديدًا* (committee_role_
    # codes عبر _has_access أدناه، نفس القناة اللي تتحقق منها فعليًا نقطة
    # PUT /minutes/sections الحقيقية — راجعي update_sections بالأسفل). يعني
    # عضوة عندها صلاحية "تعديل المحضر" فعلًا بحكم دورها باللجنة كانت تشوف
    # حقول للقراءة فقط رغم إن الباك-إند كان سيقبل تعديلها فعليًا لو وصلته.
    # الحل: نحسب can_edit هنا بنفس _has_access الحقيقية (مصدر الحقيقة
    # الوحيد للصلاحيات — راجعي تعليق رأس الملف بـMeetingMinutesPage.tsx:
    # "الصلاحيات بالفرونت تقريب بصري فقط") ونُرجعها صراحة، فيعرض الفرونت
    # زر الكتابة تبعًا لصلاحية حقيقية بدل تخمين محلي ناقص.
    can_edit = await access.has(committee, "minutes.update")
    # المراجعة الاختيارية (2026-11-17): الواجهة تعرض زر/نموذج المراجعة فقط
    # لمن can_review=True — نفس قاعدة submit_review حرفيًا (_can_review).
    can_review = await _can_review(db, actor, committee, access)

    minutes = await _load_minutes_row(db, meeting_id)
    if minutes is None:
        _require_meeting_finished(meeting)
        minutes = MeetingMinutes(meeting_id=meeting_id)
        db.add(minutes)
        # تحسين أداء 2026-10-28: إعادة التحميل داخل نفس المعاملة قبل commit (بعد flush) بدل بعده — توفّر رحلتي BEGIN/ROLLBACK لمعاملة قراءة ثانية.
        await db.flush()
        minutes = await _load_minutes_or_404(db, meeting_id)
        await db.commit()

    # القالب العام: تحديث الأجزاء التلقائية من الاجتماع (الحضور، الضيوف،
    # البنود، وقت الانتهاء) — synced=True يبلّغ الراوت يبثّ النسخة الجديدة.
    synced = await _sync_general(db, minutes=minutes, meeting=meeting, committee=committee)
    if synced:
        minutes = await _load_minutes_or_404(db, meeting_id)
        await db.commit()

    templates = (
        list_templates()
        if meeting.status in MINUTES_AVAILABLE_STATUSES
        and await access.has(committee, "minutes.templates.view")
        else []
    )

    try:
        extracted_items = await meeting_service.list_extracted_items(
            db, actor=actor, meeting_id=meeting_id
        )
    except (meeting_service.MeetingForbiddenError, meeting_service.MeetingNotFoundError):
        extracted_items = []

    return {
        "meeting": meeting,
        "committee": committee,
        "minutes": minutes,
        "templates": templates,
        "extracted_items": extracted_items,
        "can_edit": can_edit,
        "can_review": can_review,
        "synced": synced,
    }


async def list_minutes_summaries(
    db: AsyncSession, *, actor: User, meeting_ids: list[uuid.UUID]
) -> list[dict]:
    """ملخص خفيف لعدة اجتماعات دفعة واحدة (لصفحة "إدارة المحاضر") —
    إصلاح 2026-09-14 (راجعي docstring MinutesSummaryOut بـschemas/
    meeting_minutes.py للسبب الكامل): بدل ما تفتح الواجهة طلب HTTP/جلسة
    قاعدة بيانات منفصلة لكل اجتماع (get_or_create_minutes تُستدعى N مرة
    عبر useQueries)، هذي الدالة تجيب كل شيء بـ3 مجموعات استعلامات ثابتة
    العدد بغض النظر عن N: (1) الاجتماعات + لجانها/رؤسائها بجملة واحدة،
    (2) صفوف meeting_minutes الموجودة فعليًا (owner+reviewers+signatures،
    selectinload لا joinedload — دفعة واحدة عبر IN تلقائيًا، لا N+1)،
    (3) صلاحية minutes.view محسوبة مرة واحدة فقط لكل لجنة فريدة (لا لكل
    اجتماع) عبر _has_access.

    عمدًا READ-ONLY بالكامل: لا تُنشئ صف meeting_minutes لأي اجتماع لم
    يُفتح محضره فعليًا بعد (بعكس get_or_create_minutes) — قائمة كاملة لا
    يصح أن تُنشئ عشرات الصفوف كأثر جانبي لمجرد عرضها؛ الإنشاء الفعلي
    يبقى حصريًا عند فتح محضر اجتماع واحد بالتفصيل (GET /{id}/minutes)."""
    if not meeting_ids:
        return []

    committee_load = joinedload(Meeting.committee)
    chair_load = committee_load.joinedload(Committee.chair)
    meetings_result = await db.execute(
        select(Meeting)
        .where(Meeting.meeting_id.in_(meeting_ids), Meeting.deleted_at.is_(None))
        .options(
            chair_load,
            chair_load.noload(User.role),
            chair_load.noload(User.job_title),
            committee_load.noload(Committee.member_roles),
            committee_load.noload(Committee.members),
            noload(Meeting.creator),
            noload(Meeting.participants),
            noload(Meeting.agenda_items),
        )
    )
    meetings = list(meetings_result.unique().scalars().all())
    for m in meetings:
        meeting_service.sync_meeting_status(m)

    minutes_result = await db.execute(
        select(MeetingMinutes)
        .where(MeetingMinutes.meeting_id.in_(meeting_ids))
        .options(
            *_user_eager_options(joinedload(MeetingMinutes.owner)),
            selectinload(MeetingMinutes.reviewers),
            selectinload(MeetingMinutes.signatures),
        )
    )
    minutes_by_meeting = {mm.meeting_id: mm for mm in minutes_result.unique().scalars().all()}

    # تحسين أداء 2026-10-25: CommitteeAccess (نفس قاعدة _has_access حرفيًا)
    # يجلب أكواد أدوار المستخدم بكل لجانه باستعلام واحد — كان استعلامًا
    # مستقلًا لكل لجنة فريدة بالقائمة (5 لجان = 5 استعلامات متتالية).
    access = CommitteeAccess(db, actor)
    access_by_committee: dict[uuid.UUID, bool] = {}
    for m in meetings:
        if m.committee_id in access_by_committee:
            continue
        access_by_committee[m.committee_id] = await access.has(m.committee, "minutes.view")

    items: list[dict] = []
    for m in meetings:
        if not access_by_committee.get(m.committee_id, False):
            items.append(
                {
                    "meeting_id": m.meeting_id,
                    "forbidden": True,
                    "not_finished_yet": False,
                    "stage": None,
                    "owner_name": None,
                    "reviewers_total": 0,
                    "reviewers_approved": 0,
                    "approved_at": None,
                    "signatures_total": 0,
                    "signatures_signed": 0,
                }
            )
            continue

        minutes = minutes_by_meeting.get(m.meeting_id)
        if minutes is None:
            items.append(
                {
                    "meeting_id": m.meeting_id,
                    "forbidden": False,
                    "not_finished_yet": m.status not in MINUTES_AVAILABLE_STATUSES,
                    "stage": None,
                    "owner_name": None,
                    "reviewers_total": 0,
                    "reviewers_approved": 0,
                    "approved_at": None,
                    "signatures_total": 0,
                    "signatures_signed": 0,
                }
            )
            continue

        owner_name = (
            f"{minutes.owner.first_name} {minutes.owner.last_name}".strip() if minutes.owner else None
        )
        items.append(
            {
                "meeting_id": m.meeting_id,
                "forbidden": False,
                "not_finished_yet": False,
                "stage": minutes.stage.value,
                "owner_name": owner_name,
                # المراجعة اختيارية (2026-11-17): العدد = من سجّل مراجعة فعلًا
                # (صفوف pending القديمة المعبّأة تلقائيًا لا تُحسب).
                "reviewers_total": sum(
                    1 for r in minutes.reviewers if r.status != MeetingMinutesReviewStatus.pending
                ),
                "reviewers_approved": sum(
                    1 for r in minutes.reviewers if r.status == MeetingMinutesReviewStatus.approved
                ),
                "approved_at": minutes.approved_at,
                "signatures_total": len(minutes.signatures),
                "signatures_signed": sum(1 for s in minutes.signatures if s.signed_at is not None),
            }
        )
    return items


async def update_sections(
    db: AsyncSession, *, meeting_id: uuid.UUID, actor: User, sections: list[dict]
) -> MeetingMinutes:
    meeting, committee = await _load_meeting_and_committee(db, meeting_id)
    await _require_access(db, actor, committee, "minutes.update", "ليست لديك صلاحية تعديل محتوى المحضر")

    minutes = await _load_minutes_or_404(db, meeting_id)
    if minutes.stage != MeetingMinutesStage.preparing:
        raise MinutesInvalidStateError("لا يمكن تعديل المحضر في مرحلته الحالية")

    if is_general(minutes):
        # القالب العام: دمج مع المخزَّن (قفل الحقول المعدّلة، تسجيل المحذوف،
        # فحص rev) بدل الاستبدال الأعمى — راجعي merge_user_sections.
        await _lock_minutes_row(db, meeting_id)
        await db.refresh(minutes, attribute_names=["sections", "stage"])
        if minutes.stage != MeetingMinutesStage.preparing:
            raise MinutesInvalidStateError("لا يمكن تعديل المحضر في مرحلته الحالية")
        try:
            sections = general_sections.merge_user_sections(list(minutes.sections or []), sections)
        except general_sections.SectionConflictError as exc:
            raise MinutesSectionConflictError(str(exc), exc.current) from exc
        except general_sections.SectionsValidationError as exc:
            raise MinutesValidationError(str(exc)) from exc

    minutes.sections = sections
    # تحسين أداء 2026-10-28: إعادة التحميل داخل نفس المعاملة قبل commit (بعد flush) بدل بعده — توفّر رحلتي BEGIN/ROLLBACK لمعاملة قراءة ثانية.
    await db.flush()
    result = await _load_minutes_or_404(db, meeting_id)
    await db.commit()
    return result


async def update_section(
    db: AsyncSession, *, meeting_id: uuid.UUID, actor: User, section: dict
) -> tuple[MeetingMinutes, dict]:
    """
    الهدف: حفظ قسم واحد فقط من محضر "القالب العام" (الحفظ الأساسي أثناء
    التحرير الجماعي) — تعديلان متزامنان على قسمين مختلفين لا يمسح أحدهما الآخر.

    المدخلات:
    - meeting_id، actor.
    - section: القسم المعدّل كما أرسلته الواجهة (id، kind، rev الحالي، data).

    الصلاحيات: minutes.update على لجنة الاجتماع (مثل الحفظ الكامل).

    قواعد العمل:
    - المحضر بمرحلة التحضير (preparing) فقط.
    - rev لازم يطابق المخزَّن، وإلا 409 مع نسخة القسم الحالية.
    - الحقول التلقائية اللي غيّرها المستخدم تُقفل عن المزامنة.

    المخرجات: (المحضر بعد الحفظ، القسم المحفوظ).
    التأثيرات الجانبية: يكتب meeting_minutes.sections بقفل الصف.
    الأخطاء: MinutesNotFoundError، MinutesForbiddenError، MinutesInvalidStateError،
    MinutesSectionConflictError، MinutesValidationError.
    """
    meeting, committee = await _load_meeting_and_committee(db, meeting_id)
    await _require_access(db, actor, committee, "minutes.update", "ليست لديك صلاحية تعديل محتوى المحضر")

    await _lock_minutes_row(db, meeting_id)
    minutes = await _load_minutes_or_404(db, meeting_id)
    await db.refresh(minutes, attribute_names=["sections", "stage", "template_id"])
    if minutes.stage != MeetingMinutesStage.preparing:
        raise MinutesInvalidStateError("لا يمكن تعديل المحضر في مرحلته الحالية")
    if not is_general(minutes):
        raise MinutesValidationError("حفظ القسم الواحد متاح لمحاضر القالب العام فقط")

    try:
        sections, saved = general_sections.apply_user_section_update(list(minutes.sections or []), section)
    except general_sections.SectionConflictError as exc:
        raise MinutesSectionConflictError(str(exc), exc.current) from exc
    except general_sections.SectionsValidationError as exc:
        raise MinutesValidationError(str(exc)) from exc

    minutes.sections = sections
    await db.flush()
    result = await _load_minutes_or_404(db, meeting_id)
    await db.commit()
    return result, saved


# ============================== المراجعة ==============================


async def submit_review(
    db: AsyncSession,
    *,
    meeting_id: uuid.UUID,
    actor: User,
    approve: bool,
    comment: str | None,
) -> MeetingMinutes:
    meeting, committee = await _load_meeting_and_committee(db, meeting_id)
    if not await _can_review(db, actor, committee):
        raise MinutesForbiddenError("ليست لديك صلاحية مراجعة المحضر")

    minutes = await _load_minutes_or_404(db, meeting_id)
    if minutes.stage != MeetingMinutesStage.preparing:
        raise MinutesInvalidStateError("المحضر ليس بمرحلة تسمح بالمراجعة")

    # تحديث 2026-11-17 (المراجعة اختيارية): صف المراجع يُنشأ هنا عند أول
    # مراجعة فعلية بدل تعبئته مسبقًا لكل الأعضاء. محاضر قديمة فيها صفوف
    # "pending" مسبقة تُحدَّث كما هي. UniqueConstraint (minutes_id, user_id)
    # بقاعدة البيانات يمنع أي تكرار.
    reviewer_row = next((r for r in minutes.reviewers if r.user_id == actor.user_id), None)
    if reviewer_row is None:
        reviewer_row = MeetingMinutesReviewer(minutes_id=minutes.minutes_id, user_id=actor.user_id)
        minutes.reviewers.append(reviewer_row)

    # تحديث 2026-09-10 (قرار لاما — المراجعة "مفتوحة" لكل الأعضاء تلقائيًا،
    # ولا تُستخدم كبوابة أصلًا): تسجيل رأي/ملاحظة المراجع فقط، بلا أي أثر
    # على مرحلة المحضر — لا إعادة تلقائية للتعديل عند الرفض، ولا نقل
    # تلقائي عند اكتمال الموافقات. رئيس اللجنة يقدر يعتمد من "التحضير"
    # مباشرة في أي وقت يبيه، بغض النظر عن حالة المراجعين (راجعي
    # approve_minutes أدناه).
    reviewer_row.status = (
        MeetingMinutesReviewStatus.approved if approve else MeetingMinutesReviewStatus.returned
    )
    reviewer_row.comment = comment
    reviewer_row.reviewed_at = datetime.now(UTC)

    # تحسين أداء 2026-10-28: إعادة التحميل داخل نفس المعاملة قبل commit (بعد flush) بدل بعده — توفّر رحلتي BEGIN/ROLLBACK لمعاملة قراءة ثانية.
    await db.flush()
    result = await _load_minutes_or_404(db, meeting_id)
    await db.commit()
    return result


# ============================== الاعتماد ==============================


async def approve_minutes(db: AsyncSession, *, meeting_id: uuid.UUID, actor: User) -> MeetingMinutes:
    meeting, committee = await _load_meeting_and_committee(db, meeting_id)
    await _require_access(db, actor, committee, "minutes.approve", "ليست لديك صلاحية اعتماد المحضر")

    minutes = await _load_minutes_or_404(db, meeting_id)
    # تحديث 2026-09-10 (قرار لاما): الاعتماد صار متاحًا مباشرة من مرحلة
    # "التحضير" في أي وقت يقرره رئيس اللجنة — بدون انتظار اكتمال مراجعة
    # الأعضاء وبدون المرور بمرحلتي "المراجعة"/"الاعتماد" القديمتين كبوابة.
    # أبقينا review وapproval هنا فقط توافقًا رجعيًا مع أي محاضر كانت فعلًا
    # بهذه المرحلة من قبل هذا التحديث.
    if minutes.stage not in (
        MeetingMinutesStage.preparing,
        MeetingMinutesStage.review,
        MeetingMinutesStage.approval,
    ):
        raise MinutesInvalidStateError("المحضر ليس بمرحلة تسمح بالاعتماد")

    minutes.stage = MeetingMinutesStage.signature
    minutes.approved_at = datetime.now(UTC)

    # تحسين أداء 2026-10-28: إعادة التحميل داخل نفس المعاملة قبل commit (بعد flush) بدل بعده — توفّر رحلتي BEGIN/ROLLBACK لمعاملة قراءة ثانية.
    await db.flush()
    result = await _load_minutes_or_404(db, meeting_id)
    await db.commit()
    return result


async def return_for_edit(
    db: AsyncSession, *, meeting_id: uuid.UUID, actor: User, comment: str | None
) -> MeetingMinutes:
    """إعادة المحضر للتعديل — تُستخدم الآن كطريقة "التراجع" الوحيدة بعد
    الاعتماد (approve_minutes صار يقفز مباشرة من "التحضير" إلى "التوقيع"،
    فما فيه مرحلة "اعتماد" وسيطة يُنتظر فيها الرد — الإعادة هنا تلغي
    اعتمادًا سابقًا وترجّع المحضر قابلًا للتعديل من جديد)."""
    meeting, committee = await _load_meeting_and_committee(db, meeting_id)
    await _require_access(db, actor, committee, "minutes.return", "ليست لديك صلاحية إعادة المحضر للتعديل")

    minutes = await _load_minutes_or_404(db, meeting_id)
    if minutes.stage not in (MeetingMinutesStage.approval, MeetingMinutesStage.signature):
        raise MinutesInvalidStateError("المحضر ليس بمرحلة تسمح بالإعادة للتعديل")

    minutes.stage = MeetingMinutesStage.preparing
    minutes.sent_to_review_at = None
    for r in minutes.reviewers:
        r.status = MeetingMinutesReviewStatus.pending
        r.comment = comment if r.comment is None else r.comment
        r.reviewed_at = None

    # تحسين أداء 2026-10-28: إعادة التحميل داخل نفس المعاملة قبل commit (بعد flush) بدل بعده — توفّر رحلتي BEGIN/ROLLBACK لمعاملة قراءة ثانية.
    await db.flush()
    result = await _load_minutes_or_404(db, meeting_id)
    await db.commit()
    return result


# ============================== التوقيع الإلكتروني ==============================


async def send_for_signature(db: AsyncSession, *, meeting_id: uuid.UUID, actor: User) -> MeetingMinutes:
    # يحتاج committee.members (لتعبئة الموقّعين عبر _all_committee_members أدناه).
    meeting, committee = await _load_meeting_and_committee(
        db, meeting_id, with_committee_members=True
    )
    await _require_access(db, actor, committee, "minutes.send_signature", "ليست لديك صلاحية إرسال المحضر للتوقيع")

    minutes = await _load_minutes_or_404(db, meeting_id)
    if minutes.stage != MeetingMinutesStage.signature:
        raise MinutesInvalidStateError("المحضر ليس بمرحلة التوقيع")

    if not minutes.signatures:
        minutes.signatures = [
            MeetingMinutesSignature(minutes_id=minutes.minutes_id, user_id=member.user_id)
            for member in _all_committee_members(committee)
        ]
    minutes.sent_for_signature_at = datetime.now(UTC)

    # تحسين أداء 2026-10-28: إعادة التحميل داخل نفس المعاملة قبل commit (بعد flush) بدل بعده — توفّر رحلتي BEGIN/ROLLBACK لمعاملة قراءة ثانية.
    await db.flush()
    result = await _load_minutes_or_404(db, meeting_id)
    await db.commit()
    return result


async def sign_minutes(
    db: AsyncSession,
    *,
    meeting_id: uuid.UUID,
    actor: User,
    signature_image: str | None,
    use_saved: bool = False,
    save_for_later: bool = False,
) -> MeetingMinutes:
    """
    الهدف: توقيع العضو على المحضر — برسم توقيعه الآن، أو بتوقيعه المحفوظ في
    المنصة (القالب العام — قرار صاحب المشروع 2026-11-15؛ يعمل لكل القوالب).

    المدخلات:
    - signature_image: صورة التوقيع المرسوم (PNG data URL)، أو None مع use_saved.
    - use_saved: يستخدم توقيع actor المحفوظ — يُقرأ من الخادم فقط، ولا تُقبل
      صورة "محفوظة" من الواجهة.
    - save_for_later: مع الرسم — يحفظ الرسم كتوقيع محفوظ للمرات الجاية.

    الصلاحيات: minutes.sign، والموقّع لازم يكون ضمن موقّعي المحضر.
    التأثيرات الجانبية: يكتب meeting_minutes_signatures (وuser_saved_signatures
    مع save_for_later)، ويكمل المحضر لو اكتملت كل التوقيعات.
    الأخطاء: MinutesForbiddenError، MinutesInvalidStateError،
    MinutesValidationError (لا توقيع محفوظ / صورة غير صالحة).
    """
    meeting, committee = await _load_meeting_and_committee(db, meeting_id)
    await _require_access(db, actor, committee, "minutes.sign", "ليست لديك صلاحية التوقيع على هذا المحضر")

    minutes = await _load_minutes_or_404(db, meeting_id)
    if minutes.stage != MeetingMinutesStage.signature:
        raise MinutesInvalidStateError("المحضر ليس بمرحلة التوقيع")

    signature_row = next((s for s in minutes.signatures if s.user_id == actor.user_id), None)
    if signature_row is None:
        raise MinutesForbiddenError("لست ضمن الموقّعين المتوقَّعين لهذا المحضر")

    if use_saved:
        saved = await user_signature_service.get_saved_signature_image(db, user_id=actor.user_id)
        if saved is None:
            raise MinutesValidationError("لا يوجد لديك توقيع محفوظ — يُرجى إضافة توقيعك أو حفظه من ملفك الشخصي")
        signature_image = saved
    elif signature_image is None:
        raise MinutesValidationError("ارسم توقيعك أو اختر توقيعك المحفوظ")
    elif save_for_later:
        try:
            await user_signature_service.upsert_saved_signature(db, actor=actor, signature_image=signature_image)
        except user_signature_service.SignatureValidationError as exc:
            raise MinutesValidationError(str(exc)) from exc
        except user_signature_service.SignatureForbiddenError as exc:
            raise MinutesForbiddenError(str(exc)) from exc

    signature_row.signature_image = signature_image
    signature_row.signed_at = datetime.now(UTC)

    if all(s.signed_at is not None for s in minutes.signatures):
        minutes.stage = MeetingMinutesStage.completed
        minutes.completed_at = datetime.now(UTC)

    # تحسين أداء 2026-10-28: إعادة التحميل داخل نفس المعاملة قبل commit (بعد flush) بدل بعده — توفّر رحلتي BEGIN/ROLLBACK لمعاملة قراءة ثانية.
    await db.flush()
    result = await _load_minutes_or_404(db, meeting_id)
    await db.commit()
    return result


def _format_duration(total_seconds: int) -> str:
    """مدة الحضور للمحضر: "1 س 05 د" / "12 د" / "أقل من دقيقة"."""
    minutes = total_seconds // 60
    if minutes < 1:
        return "أقل من دقيقة"
    hours, mins = divmod(minutes, 60)
    return f"{hours} س {mins:02d} د" if hours else f"{mins} د"


async def get_minutes_pdf(db: AsyncSession, *, meeting_id: uuid.UUID, actor: User) -> tuple[str, bytes]:
    """
    الهدف: ملف PDF للمحضر (تصنيف "مرفقات اللجنة" بالوثائق — طلب لاما 2026-11-01).

    المدخلات: meeting_id + actor. يتطلب minutes.view (نفس صلاحية عرض المحضر).
    المخرجات: (اسم الملف، محتوى PDF). يُولَّد لحظيًا من البيانات المخزَّنة
    (لا يُخزَّن — المحضر يتغير حتى اكتماله، فالملف دائمًا آخر نسخة).
    الأخطاء: MinutesNotFoundError (404) لو لم يُنشأ محضر للاجتماع بعد —
    عمدًا لا ننشئه هنا (قراءة بحتة، بخلاف get_minutes_detail).

    الاستعلامات: اجتماع + لجنة + رئيس + مشاركون (2) + المحضر بتوقيعاته (1)
    + أكواد دور اللجنة عند الحاجة فقط (0-1).
    """
    # استيراد كسول: reportlab يُحمَّل فقط عند أول طلب PDF، لا مع تشغيل التطبيق.
    from app.services import meeting_guest_service
    from app.services.meeting_service.attendance import summarize_attendance
    from app.services.minutes_pdf_service import (
        MinutesPdfData,
        MinutesPdfSignature,
        build_minutes_pdf,
    )

    meeting, committee = await _load_meeting_and_committee(db, meeting_id, with_participants=True)
    # migration 0050: تنزيل PDF المحضر بكوده المستقل minutes.export (كان minutes.view).
    if not await CommitteeAccess(db, actor).has(committee, "minutes.export"):
        raise MinutesForbiddenError("ليست لديك صلاحية تنزيل محضر هذا الاجتماع")
    minutes = await _load_minutes_or_404(db, meeting_id)

    if is_general(minutes):
        # القالب العام: ملف بشكل محضر وادي مكة المعتمد (minutes_general/pdf.py).
        # أثناء التحضير تُطبَّق المزامنة بالذاكرة فقط (طلب قراءة — لا كتابة).
        from app.services.minutes_general.pdf import GeneralMinutesPdfData, build_general_minutes_pdf

        sections = list(minutes.sections or [])
        if minutes.stage == MeetingMinutesStage.preparing:
            snap = await general_snapshot.load_snapshot(db, meeting, committee)
            sections = general_sections.sync_sections(sections, snap)
        general_data = GeneralMinutesPdfData(
            document_title=f"محضر {meeting.title}",
            sections=sections,
            signatures={str(s.user_id): s.signature_image for s in minutes.signatures if s.signed_at is not None},
        )
        content = await asyncio.to_thread(build_general_minutes_pdf, general_data)
        return f"محضر - {meeting.title}.pdf", content

    data = MinutesPdfData(
        committee_name=committee.name,
        meeting_title=meeting.title,
        scheduled_at=meeting.scheduled_at,
        scheduled_end_at=meeting.scheduled_end_at,
        mode=meeting.mode.value,
        location=meeting.location,
        stage=minutes.stage.value,
        participants=[p.full_name for p in meeting.participants]
        # الضيوف المقبولون (migration 0047 — قرار لاما 2026-11-10): "ضيف خارجي".
        + [
            f"{g.full_name} (ضيف خارجي)"
            for g in await meeting_guest_service.list_admitted_guests(db, meeting.meeting_id)
        ],
        attended=[
            f"{row.user.full_name}{' (ضيف خارجي)' if row.user.is_guest else ''} — {_format_duration(row.total_seconds)}"
            for row in await summarize_attendance(db, meeting_id=meeting.meeting_id)
        ],
        sections=list(minutes.sections or []),
        signatures=[
            MinutesPdfSignature(name=s.user.full_name, signed_at=s.signed_at, image_base64=s.signature_image)
            for s in minutes.signatures
        ],
    )
    # بناء الـPDF عمل CPU متزامن (~50-200ms) — بخيط منفصل حتى لا يوقف حلقة الأحداث.
    content = await asyncio.to_thread(build_minutes_pdf, data)
    return f"محضر - {meeting.title}.pdf", content
