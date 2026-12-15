"""
تحقق الصلاحية بوحدة المهام (إعادة هيكلة 2026-10-24) — النمط الهجين المشترك
في app/services/committee_access.py، وهنا فقط قواعد المهام الخاصة: تقييد
العضو العادي بمهامه المسندة له (العرض/تحديث الحالة)، وعضوية المسؤول.
"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.committee import Committee
from app.models.task import Task
from app.models.user import User
from app.services.committee_access import CommitteeAccess, system_scope_allows
from app.services.task_service.codes import _CREATE
from app.services.task_service.errors import TaskForbiddenError, TaskValidationError


async def _require_access(
    access: CommitteeAccess, committee: Committee, code: str, message: str
) -> None:
    if not await access.has(committee, code):
        raise TaskForbiddenError(message)


def _is_chair(actor: User, committee: Committee) -> bool:
    return committee.chair_user_id == actor.user_id


async def _require_object_scoped_access(
    access: CommitteeAccess,
    committee: Committee,
    task: Task,
    code: str,
    message: str,
    own_only_message: str,
    *,
    chair_bypass: bool = True,
) -> None:
    """
    فحص صلاحية بمرحلتين: (1) هل يملك الكود أصلًا (نظام أو لجنة)، (2) إن كان
    امتلاكه عبر عضوية اللجنة (لا نطاق نظام) — يُقيَّد بمهامه المسندة له هو
    تحديدًا فقط، إلا لو كان رئيس اللجنة وchair_bypass=True (الافتراضي).
    صاحب نطاق نظام (all/department) غير مقيَّد بهذا الشرط الإضافي إطلاقًا
    بأي الحالتين (أعلى من استثناء الرئيس).

    chair_bypass=False (طلب لجين 2026-12-15 — بلاغ: رئيسة اللجنة كانت تقدر
    تحدّث حالة أي مهمة بلجنتها، والمفروض بس المسؤول الفعلي عن المهمة
    تحديدًا، سواء عيّنت الرئيسة نفسها مسؤولة، أو أسندها أمين السر لها):
    يُستخدَم حصريًا من status.update_status — تحديث الحالة مقصور على
    المسؤول الفعلي بالمهمة بغض النظر عن كونه رئيس اللجنة من عدمه. العرض
    (_VIEW_DETAILS) وإدارة المرفقات (_ATTACHMENTS_MANAGE) يبقيان بالسلوك
    الافتراضي (رئيسة اللجنة تشوف/ترفق على كل مهام لجنتها) — غير متأثرين.
    """
    actor = access.actor
    if system_scope_allows(actor, committee, code):
        return
    if not await access.has(committee, code):
        raise TaskForbiddenError(message)
    if not (chair_bypass and _is_chair(actor, committee)) and task.assignee_user_id != actor.user_id:
        raise TaskForbiddenError(own_only_message)


def _committee_member_ids(committee: Committee) -> set[uuid.UUID]:
    """كل من يصلح إسناد مهمة له بهذه اللجنة — رئيسها وأعضاؤها."""
    ids = {m.user_id for m in committee.members}
    if committee.chair_user_id is not None:
        ids.add(committee.chair_user_id)
    return ids


def _validate_assignee_membership(committee: Committee, assignee_user_id: uuid.UUID) -> None:
    if assignee_user_id not in _committee_member_ids(committee):
        raise TaskValidationError("لا يمكن إسناد المهمة لمستخدم ليس عضوًا في اللجنة المرتبطة")


async def creatable_committee_ids(db: AsyncSession, actor: User) -> set[uuid.UUID]:
    """
    اللجان التي يملك فيها actor صلاحية tasks.create فعليًا عبر دور اللجنة
    تحديدًا (رئيس/عضو) — بمعزل عن نطاق System Role 'all' (الفرونت يتعامل
    معه بعرض كل اللجان، راجعي TasksPage.tsx chairableCommittees).

    إصلاح بلاغ لجين 2026-12 (نفس نمط meeting_service.access.
    schedulable_committee_ids بالضبط): زر "مهمة جديدة" كان لا يظهر لمن
    مُنح tasks.create صراحة من شاشة الأدوار والصلاحيات على مستوى دور
    اللجنة (أمين سر مثلًا) إن لم يكن رئيسها بالاسم — الفرونت كان يفحص
    فقط chair_user_id، متجاهلاً منح دور اللجنة نفسه رغم أن الباك-إند
    (crud.create_task عبر _require_access أعلاه) يتحقق منه بشكل صحيح
    أصلًا عند الإنشاء الفعلي.
    """
    return await CommitteeAccess(db, actor).committee_ids_with_code(_CREATE)
