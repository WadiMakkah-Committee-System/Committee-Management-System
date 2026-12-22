"""
الهدف:
أشكال الطلبات لوحدة العقود، والتحقق منها.

ملاحظة: أسماء الحقول camelCase لأنها تطابق src/domain/types.ts في واجهة العقود
(شرط الخطة 5). ما لا يُذكر هنا من حقول العقد (الحالة والقرارات والملاحظات
والنسخ والرقم المرجعي وتعديل المراجع) يملكه الخادم، ويُتجاهل إن أرسله المتصفح.
"""

import json
from typing import Annotated, Any, Literal

from pydantic import AwareDatetime, BaseModel, Field, StringConstraints, model_validator

MAX_REQUEST_BYTES = 2_000_000
MAX_CLAUSES = 1000

Key = Annotated[str, Field(min_length=1, max_length=100)]
ClauseText = Annotated[str, Field(max_length=50_000)]
CommentText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000)]
Version = Annotated[int, Field(ge=0, le=2_147_483_647)]


class _StorableRequest(BaseModel):
    """يرفض ما لا تقدر القاعدة على حفظه (رمز NUL أو نص تالف) والطلب الكبير جدًا."""

    @model_validator(mode="before")
    @classmethod
    def _storable(cls, value: Any) -> Any:
        try:
            raw = json.dumps(value, ensure_ascii=False, allow_nan=False, default=str).encode("utf-8")
        except ValueError:
            raise ValueError("الطلب يحتوي رموزًا غير صالحة") from None
        if b"\\u0000" in raw:
            raise ValueError("الطلب يحتوي رموزًا غير صالحة")
        if len(raw) > MAX_REQUEST_BYTES:
            raise ValueError("حجم العقد أكبر من المسموح")
        return value


class ClauseIn(BaseModel):
    id: Key
    definitionId: Key | None = None
    title: Annotated[str, Field(max_length=2000)]
    kind: Literal["locked", "generated", "editable", "custom"]
    text: ClauseText
    originalText: ClauseText
    selectedAlternativeId: Key | None = None
    order: Annotated[int, Field(ge=0, le=1_000_000)]
    afterClauseId: Key | None = None
    updatedAt: AwareDatetime


class TemplateIn(BaseModel):
    templateId: Key
    version: Annotated[str, Field(min_length=1, max_length=60)]
    categoryId: Literal[
        "supply", "lease", "services", "technology", "engineering", "operations", "catering", "company"
    ]


#: أقل شكل تقدر الواجهة على عرضه: عقد ناقص واحد يعطّل صفحة العقود لكل من يراه.
#: القيمة: نوع الحقل، أو الحقول المطلوبة داخله. الحقول الأخرى تُحفظ كما هي.
_PARTY = {"name": str, "representative": str, "address": str}
_SUPPLY_SHAPE = {
    "title": str, "subject": str, "organization": _PARTY, "supplier": {**_PARTY, "crNumber": str},
    "items": list, "payments": list, "deliveryLocation": str,
}
_MOF_SHAPE = {
    "templateId": str, "version": str, "sourceHash": str, "values": dict, "confirmed": list, "omitted": dict,
}
_LEASE_SHAPE = {
    "title": str, "organization": _PARTY, "counterparty": {**_PARTY, "idNumber": str, "crNumber": str},
    "premises": dict, "term": dict, "rent": dict, "tax": dict, "payment": {"manualInstallments": list},
    "deposit": dict, "charges": list, "maintenance": dict, "use": dict, "renewal": dict, "termination": dict,
    "details": {"type": str},
}


def _require_shape(value: Any, shape: Any, path: str) -> None:
    kind = dict if isinstance(shape, dict) else shape
    if not isinstance(value, kind):
        raise ValueError(f"بيانات العقد ناقصة أو غير صحيحة: {path}")
    if isinstance(shape, dict):
        for key, inner in shape.items():
            _require_shape(value.get(key), inner, f"{path}.{key}")
    elif shape is list and not all(isinstance(item, dict | str) for item in value):
        raise ValueError(f"بيانات العقد ناقصة أو غير صحيحة: {path}")


class ContractIn(BaseModel):
    template: TemplateIn
    data: dict[str, Any]
    clauses: Annotated[list[ClauseIn], Field(max_length=MAX_CLAUSES)]
    findings: list[dict[str, Any]]
    reviews: list[dict[str, Any]]

    @model_validator(mode="after")
    def _unique_clauses(self) -> "ContractIn":
        if len({c.id for c in self.clauses}) != len(self.clauses):
            raise ValueError("بند مكرر في العقد")
        return self

    @model_validator(mode="after")
    def _displayable(self) -> "ContractIn":
        lease = self.template.categoryId == "lease"
        if lease != (self.data.get("kind") == "lease"):
            raise ValueError("نوع البيانات لا يطابق قالب العقد")
        _require_shape(self.data, _LEASE_SHAPE if lease else _SUPPLY_SHAPE, "data")
        if not lease and self.data.get("mof") is not None:
            _require_shape(self.data["mof"], _MOF_SHAPE, "data.mof")
        return self


class ContractSave(_StorableRequest):
    contract: ContractIn
    #: رقم الإصدار الذي بُني عليه التعديل؛ 0 = عقد جديد.
    version: Version


class VersionOnly(BaseModel):
    version: Version


class CommentCreate(_StorableRequest):
    version: Version
    scope: Literal["clause", "contract"]
    clauseId: Key | None = None
    text: CommentText

    @model_validator(mode="after")
    def _clause_matches_scope(self) -> "CommentCreate":
        if (self.scope == "clause") != (self.clauseId is not None):
            raise ValueError("حدد البند لملاحظة البند فقط")
        return self


class ReplyCreate(_StorableRequest):
    version: Version
    text: CommentText


class CommentStatusUpdate(BaseModel):
    version: Version
    addressed: bool


class ReturnDecision(_StorableRequest):
    version: Version
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=10_000)] = ""


class ApproveDecision(BaseModel):
    version: Version
    #: إقرار بوجود ملاحظات ذكية عالية الأولوية لم تُعالج.
    acknowledged: bool = False


class ReviewerEditIn(_StorableRequest):
    version: Version
    #: النص الجديد للبند؛ null = التراجع عن تعديل المراجع.
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50_000)] | None
    #: نص البند المعروض قبل التعديل (البنود المولّدة تُحسب في الواجهة).
    previous: ClauseText = ""


# ---------------------------------------------------------------------
# القوالب التي يضيفها المراجع القانوني (templates.py)
# ---------------------------------------------------------------------

MAX_TEMPLATE_BYTES = 4_000_000

TemplateName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
TemplateGroup = Literal["hr", "legal", "other"]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Revision = Annotated[int, Field(ge=1, le=2_147_483_647)]


class _StorableTemplate(BaseModel):
    """مثل _StorableRequest بحد أكبر: القالب فيه نسخة العمل والنص الجاهز معًا."""

    @model_validator(mode="before")
    @classmethod
    def _storable(cls, value: Any) -> Any:
        try:
            raw = json.dumps(value, ensure_ascii=False, allow_nan=False, default=str).encode("utf-8")
        except ValueError:
            raise ValueError("الطلب يحتوي رموزًا غير صالحة") from None
        if b"\\u0000" in raw:
            raise ValueError("الطلب يحتوي رموزًا غير صالحة")
        if len(raw) > MAX_TEMPLATE_BYTES:
            raise ValueError("حجم القالب أكبر من المسموح")
        return value


class TemplateCreate(_StorableTemplate):
    """قالب جديد من ملف Word، أو إصدار جديد من قالب معتمد (baseKey)."""

    name: TemplateName
    group: TemplateGroup
    fileName: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    fileSha256: Sha256
    document: dict[str, Any]
    source: dict[str, Any]
    baseKey: Key | None = None


class TemplateUpdate(_StorableTemplate):
    revision: Revision
    name: TemplateName
    group: TemplateGroup
    document: dict[str, Any]
    source: dict[str, Any]


class TemplateRevision(BaseModel):
    revision: Revision
