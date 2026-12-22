"""
الهدف:
القوالب التي يضيفها المراجع القانوني من المنصة (جدول ctr_templates — migrations/c0002_templates.sql).

دورة القالب: مسودة ← معتمد ← (موقوف ↔ معتمد). تعديل المعتمد = إصدار جديد يبدأ مسودة.

قواعد العمل:
1) القراءة: كل من يدخل العقود يرى القوالب المعتمدة والموقوفة (العقود القائمة تحتاجها لعرض
   نصها)، والمسودات لمن يملك contracts.review فقط.
2) الكتابة كلها لمن يملك contracts.review (قرار صاحب المشروع 2026-12-22).
3) حفظ المسودة واعتمادها وحذفها تقارن revision: نسخة قديمة = 409.
4) الاعتماد يتحقق من شكل القالب، ومن أن نصه الثابت ليس فيه بيانات شخصية لم يقرّ المراجع
   بإبقائها، ثم يثبّت النص وبصمته.
5) هوية القالب في العقود (المعرّف والإصدار والاسم والنوع والناشر) يضعها الخادم لا المتصفح.

الأخطاء: ContractError من services.py برمز HTTP ورسالة عربية.
"""

import hashlib
import json
import re
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.modules.contracts.access import ContractAccess
from app.modules.contracts.models import CtrTemplate
from app.modules.contracts.schemas import TemplateCreate, TemplateUpdate
from app.modules.contracts.serializers import _iso
from app.modules.contracts.services import ContractError
from app.services import audit_service

PREFIX = "custom-"
PUBLISHER = "شركة وادي مكة للتقنية"
FORMAT = "platform-template v1"
#: أجزاء القالب التي تقرؤها العقود؛ البقية يضعها الخادم.
_CONTENT_KEYS = ("sections", "fields", "summary")
_MAX_DEPTH = 4


def _bad(message: str) -> ContractError:
    return ContractError(400, message)


def _not_found() -> ContractError:
    return ContractError(404, "القالب غير موجود")


def _forbidden() -> ContractError:
    return ContractError(403, "تجهيز القوالب واعتمادها للمراجع القانوني فقط")


def _stale() -> ContractError:
    return ContractError(409, "حُدّث القالب من جلسة أخرى. أعد تحميل الصفحة قبل التعديل.")


def _require_reviewer(access: ContractAccess) -> None:
    if not access.review.granted:
        raise _forbidden()


# ---------------------------------------------------------------------
# شكل القالب
# ---------------------------------------------------------------------


def version_label(version: int) -> str:
    """الإصدار كما يُحفظ في العقد (template.version)."""
    return f"v{version}"


def parse_version_label(value: str) -> int | None:
    return int(value[1:]) if re.fullmatch(r"v[1-9]\d{0,8}", value) else None


def _framed(source: dict[str, Any], row: CtrTemplate, *, sha256: str = "", date: str = "") -> dict[str, Any]:
    """محتوى القالب من المتصفح، وهويته من الخادم."""
    content = {key: source[key] for key in _CONTENT_KEYS if key in source}
    return {
        **content,
        "id": row.template_key,
        "name": row.name,
        "categoryId": "company",
        "version": version_label(row.version),
        "source": {
            "fileName": row.file_name, "sha256": sha256, "url": "", "catalogUrl": "", "importedAt": date,
            "preface": [], "publisher": PUBLISHER, "format": FORMAT,
        },
    }


def content_sha256(source: dict[str, Any]) -> str:
    """بصمة نص القالب (المواد والخانات)، تُحفظ في كل عقد وتطابَق عند الرفع."""
    content = {key: source.get(key) for key in _CONTENT_KEYS}
    raw = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def check_source(source: dict[str, Any]) -> None:
    """القالب كما تقرؤه العقود: مواد فيها فقرات وجداول، وكل خانة في فقرتها ومادتها مرة واحدة."""
    sections, fields = source.get("sections"), source.get("fields")
    if not isinstance(sections, list) or not sections:
        raise _bad("القالب بلا مواد")
    if not isinstance(fields, list):
        raise _bad("خانات القالب غير صالحة")
    by_id: dict[str, dict[str, Any]] = {}
    for field in fields:
        if (
            not isinstance(field, dict)
            or field.get("kind") not in ("input", "variable")
            or not all(isinstance(field.get(k), str) for k in ("id", "sectionId", "paragraphId", "original", "label"))
            or not isinstance(field.get("context", ""), str)
            or not 0 < len(field["label"].strip()) <= 200
        ):
            raise _bad("خانة غير صالحة في القالب")
        if field["id"] in by_id:
            raise _bad("رقم خانة مكرر في القالب")
        by_id[field["id"]] = field

    used: set[str] = set()
    block_ids: set[str] = set()
    texts: list[str] = []

    def walk(block: Any, section_id: str, depth: int) -> None:
        if depth > _MAX_DEPTH or not isinstance(block, dict) or not isinstance(block.get("id"), str):
            raise _bad("فقرة غير صالحة في القالب")
        if block["id"] in block_ids:
            raise _bad("رقم فقرة مكرر في القالب")
        block_ids.add(block["id"])
        if block.get("type") == "table":
            rows = block.get("rows")
            if not isinstance(rows, list):
                raise _bad("جدول غير صالح في القالب")
            for row in rows:
                for cell in row if isinstance(row, list) else [None]:
                    if not isinstance(cell, dict) or not isinstance(cell.get("blocks"), list):
                        raise _bad("جدول غير صالح في القالب")
                    for inner in cell["blocks"]:
                        walk(inner, section_id, depth + 1)
            return
        spans = block.get("spans")
        if block.get("type") != "paragraph" or not isinstance(spans, list) or block.get("heading") not in (0, 1, 2):
            raise _bad("فقرة غير صالحة في القالب")
        for span in spans:
            if not isinstance(span, dict) or not isinstance(span.get("text"), str) or set(span) - {"text", "fieldId"}:
                raise _bad("جزء غير صالح في فقرة من القالب")
            texts.append(span["text"])
            field_id = span.get("fieldId")
            if field_id is None:
                continue
            field = by_id.get(field_id)
            if field is None or field_id in used or field["paragraphId"] != block["id"] or field["sectionId"] != section_id:
                raise _bad("خانة لا تطابق مكانها في القالب")
            used.add(field_id)

    section_ids: set[str] = set()
    for section in sections:
        if (
            not isinstance(section, dict)
            or not isinstance(section.get("id"), str)
            or not isinstance(section.get("title"), str)
            or not isinstance(section.get("blocks"), list)
            or section["id"] in section_ids
        ):
            raise _bad("مادة غير صالحة في القالب")
        section_ids.add(section["id"])
        for block in section["blocks"]:
            walk(block, section["id"], 0)
    if used != set(by_id):
        raise _bad("في القالب خانة ليست في نصه")
    if not "".join(texts).strip():
        raise _bad("القالب بلا نص")


# ---------------------------------------------------------------------
# البيانات الشخصية في نص العقد (الثابت والقابل للتعديل) (نفس الفحص في الواجهة: src/domain/templateBuilder.ts)
# ---------------------------------------------------------------------

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
PERSONAL_PATTERNS = (
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    re.compile(r"SA\d{2}(?:\s?[0-9A-Z]){18,22}"),
    re.compile(r"(?<!\d)(?:\+?966\s?|0)(?:5\d{8}|1\d{7,8})(?!\d)"),
    re.compile(r"(?<!\d)\d{10}(?!\d)"),
)


def shown_texts(source: dict[str, Any]) -> list[str]:
    """كل جزء يظهر في العقد كما هو (الثابت والقابل للتعديل) على حدة، بترتيب ظهوره — كما تفحصه الواجهة.

    خانات التعبئة لا تُفحص: نصها اسم الخانة ويكتبها الموظف."""
    out: list[str] = []
    editable = {f.get("id") for f in source.get("fields", []) if isinstance(f, dict) and f.get("kind") == "variable"}

    def walk(block: dict[str, Any]) -> None:
        if block.get("type") == "table":
            for row in block.get("rows", []):
                for cell in row:
                    for inner in cell.get("blocks", []):
                        walk(inner)
            return
        out.extend(s.get("text", "") for s in block.get("spans", []) if s.get("fieldId") is None or s.get("fieldId") in editable)

    for section in source.get("sections", []):
        for block in section.get("blocks", []):
            walk(block)
    return out


def personal_data(source: dict[str, Any]) -> list[str]:
    """أرقام وعناوين تبدو بيانات شخصية في نص العقد، بالأرقام اللاتينية وبلا تكرار."""
    found: list[str] = []
    for text in shown_texts(source):
        normal = text.translate(_DIGITS)
        for pattern in PERSONAL_PATTERNS:
            for match in pattern.findall(normal):
                if match not in found:
                    found.append(match)
    return found


# ---------------------------------------------------------------------
# القراءة
# ---------------------------------------------------------------------


async def _names(db: AsyncSession, rows: list[CtrTemplate]) -> dict[uuid.UUID, str]:
    ids = {i for row in rows for i in (row.created_by, row.updated_by, row.published_by) if i is not None}
    if not ids:
        return {}
    result = await db.execute(select(User.user_id, User.first_name, User.last_name).where(User.user_id.in_(ids)))
    return {user_id: f"{first} {last}".strip() for user_id, first, last in result.all()}


def _out(row: CtrTemplate, names: dict[uuid.UUID, str], *, reviewer: bool) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": str(row.template_row_id),
        "key": row.template_key,
        "version": row.version,
        "status": row.status,
        "name": row.name,
        "group": row.group_key,
        "fileName": row.file_name,
        "fileSha256": row.file_sha256,
        "revision": row.revision,
        "source": row.source,
        "createdAt": _iso(row.created_at),
        "createdBy": names.get(row.created_by, ""),
        "updatedAt": _iso(row.updated_at),
        "updatedBy": names.get(row.updated_by, ""),
        "publishedAt": _iso(row.published_at) if row.published_at else None,
        "publishedBy": names.get(row.published_by, "") if row.published_by else "",
    }
    if reviewer:
        out["document"] = row.document
    return out


async def list_templates(db: AsyncSession, access: ContractAccess) -> list[dict[str, Any]]:
    reviewer = access.review.granted
    query = select(CtrTemplate).order_by(CtrTemplate.template_key, CtrTemplate.version)
    if not reviewer:
        query = query.where(CtrTemplate.status != "draft")
    rows = list((await db.scalars(query)).all())
    names = await _names(db, rows)
    return [_out(row, names, reviewer=reviewer) for row in rows]


async def _one(db: AsyncSession, access: ContractAccess, row: CtrTemplate) -> dict[str, Any]:
    return _out(row, await _names(db, [row]), reviewer=access.review.granted)


# ---------------------------------------------------------------------
# الكتابة
# ---------------------------------------------------------------------


async def _lock(db: AsyncSession, row_id: uuid.UUID) -> CtrTemplate:
    row = await db.scalar(select(CtrTemplate).where(CtrTemplate.template_row_id == row_id).with_for_update())
    if row is None:
        raise _not_found()
    return row


def _draft(row: CtrTemplate, revision: int) -> None:
    if row.status != "draft":
        raise ContractError(409, "القالب معتمد ولا يُعدَّل؛ أنشئ إصدارًا جديدًا منه")
    if row.revision != revision:
        raise _stale()


async def _audit(db: AsyncSession, access: ContractAccess, row: CtrTemplate, action: str) -> None:
    await audit_service.log_action(
        db,
        actor_user_id=access.user_id,
        action_type=action,
        target_type="contract_template",
        target_id=row.template_row_id,
        metadata={"key": row.template_key, "version": row.version, "name": row.name},
    )


async def _commit(db: AsyncSession) -> None:
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ContractError(409, "يوجد إصدار قيد التجهيز لهذا القالب. افتحه بدل إنشاء غيره.") from exc


async def create_template(db: AsyncSession, access: ContractAccess, payload: TemplateCreate) -> dict[str, Any]:
    _require_reviewer(access)
    if payload.baseKey is None:
        key, version = PREFIX + uuid.uuid4().hex[:12], 1
    else:
        latest = await db.scalar(
            select(func.max(CtrTemplate.version)).where(
                CtrTemplate.template_key == payload.baseKey, CtrTemplate.status != "draft"
            )
        )
        if latest is None:
            raise _not_found()
        key, version = payload.baseKey, latest + 1
    now = datetime.now(UTC)
    row = CtrTemplate(
        template_key=key, version=version, status="draft", name=payload.name, group_key=payload.group,
        document=payload.document, source={}, file_name=payload.fileName, file_sha256=payload.fileSha256,
        revision=1, created_by=access.user_id, created_at=now, updated_by=access.user_id, updated_at=now,
    )
    check_source(payload.source)
    row.source = _framed(payload.source, row)
    db.add(row)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise ContractError(409, "يوجد إصدار قيد التجهيز لهذا القالب. افتحه بدل إنشاء غيره.") from exc
    await _audit(db, access, row, "create")
    await _commit(db)
    return await _one(db, access, row)


async def update_template(
    db: AsyncSession, access: ContractAccess, row_id: uuid.UUID, payload: TemplateUpdate
) -> dict[str, Any]:
    _require_reviewer(access)
    row = await _lock(db, row_id)
    _draft(row, payload.revision)
    check_source(payload.source)
    row.name, row.group_key, row.document = payload.name, payload.group, payload.document
    row.source = _framed(payload.source, row)
    row.revision += 1
    row.updated_by, row.updated_at = access.user_id, datetime.now(UTC)
    await _commit(db)
    return await _one(db, access, row)


async def publish_template(db: AsyncSession, access: ContractAccess, row_id: uuid.UUID, revision: int) -> dict[str, Any]:
    _require_reviewer(access)
    row = await _lock(db, row_id)
    _draft(row, revision)
    check_source(row.source)
    kept = row.document.get("kept") if isinstance(row.document, dict) else None
    kept = {k for k in kept if isinstance(k, str)} if isinstance(kept, list) else set()
    left = [item for item in personal_data(row.source) if item not in kept]
    if left:
        raise _bad("في نص العقد بيانات تبدو شخصية: " + "، ".join(left[:5]) + ". اجعلها خانات أو أقرّ بإبقائها.")
    now = datetime.now(UTC)
    sha = content_sha256(row.source)
    row.source = _framed(row.source, row, sha256=sha, date=now.date().isoformat())
    row.source_sha256 = sha
    row.status, row.published_by, row.published_at = "published", access.user_id, now
    row.revision += 1
    row.updated_by, row.updated_at = access.user_id, now
    await _audit(db, access, row, "approve")
    await _commit(db)
    return await _one(db, access, row)


async def _set_offered(
    db: AsyncSession, access: ContractAccess, row_id: uuid.UUID, *, offered: bool
) -> dict[str, Any]:
    """إيقاف القالب (كل إصداراته المعتمدة) عن «عقد جديد»، أو إرجاعه."""
    _require_reviewer(access)
    row = await _lock(db, row_id)
    current, target = ("retired", "published") if offered else ("published", "retired")
    rows = list(
        (
            await db.scalars(
                select(CtrTemplate)
                .where(CtrTemplate.template_key == row.template_key, CtrTemplate.status == current)
                .with_for_update()
            )
        ).all()
    )
    if not rows:
        raise ContractError(409, "القالب معروض أصلًا" if offered else "القالب غير معروض أصلًا")
    now = datetime.now(UTC)
    for item in rows:
        item.status = target
        item.revision += 1
        item.updated_by, item.updated_at = access.user_id, now
    await _audit(db, access, row, "reactivate" if offered else "suspend")
    await _commit(db)
    return await _one(db, access, row)


async def retire_template(db: AsyncSession, access: ContractAccess, row_id: uuid.UUID) -> dict[str, Any]:
    return await _set_offered(db, access, row_id, offered=False)


async def restore_template(db: AsyncSession, access: ContractAccess, row_id: uuid.UUID) -> dict[str, Any]:
    return await _set_offered(db, access, row_id, offered=True)


async def delete_template(db: AsyncSession, access: ContractAccess, row_id: uuid.UUID, revision: int) -> None:
    _require_reviewer(access)
    row = await _lock(db, row_id)
    _draft(row, revision)
    await _audit(db, access, row, "delete")
    await db.delete(row)
    await _commit(db)
