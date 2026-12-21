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
