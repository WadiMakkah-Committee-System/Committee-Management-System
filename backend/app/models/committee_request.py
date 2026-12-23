"""
الهدف:
نموذج SQLAlchemy ORM لطلب تشكيل اللجنة (Committee Formation Request) —
يطابق بنية db/migrations/0008_committee_formation.sql. هذا هو Phase 1
(تحليل + Database Schema + Models) من وحدة "إدارة اللجان" فقط — لا يوجد
هنا أي منطق عمل (Business Logic) أو راوتات API؛ تلك مسؤولية Phase 2.

المسؤولية:
تمثيل دورة حياة طلب تشكيل اللجنة (مسودة → إرسال → مراجعة → إعادة/رفع
للاعتماد → موافقة/رفض)، والأعضاء المقترحين بالطلب قبل اعتماده.

ملاحظات تصميم مهمة:
- الحالات (CommitteeRequestStatus) تطابق حرفيًا committee_request_status
  في قاعدة البيانات — أي تعديل عليها يتطلب migration جديد بالاثنين معًا.
- لا يوجد جدول Status History مستقل هنا عمدًا — audit_logs (الموجود
  مسبقًا) يُستخدم لتسجيل كل انتقال حالة (target_type =
  'committee_formation_request')، تفاديًا لتكرار نفس الغرض بجدول جديد.
  هذا يُنفَّذ في طبقة الخدمة بـ Phase 2، وليس في هذا الملف.
- الأعضاء المقترحون (proposed_members) منفصلون تمامًا عن أعضاء اللجنة
  المعتمدة (committee_members في committee.py) — عضوية اللجنة تُقفل
  نهائيًا عند الاعتماد ولا تُشتق أو تُزامَن تلقائيًا مع هذه القائمة بعد
  ذلك؛ تُنسَخ مرة واحدة فقط لحظة الموافقة (Phase 2).
- التحقق من صلاحية المستخدم (committees.request.create/view/update/
  escalate/approve) مسؤولية RBAC في core/dependencies.py عبر
  require_permission(...) الموجودة أصلًا — لا علاقة لهذا الملف بذلك.
"""

import enum
import uuid
from datetime import date, datetime

from sqlalchemy import Column, Date, DateTime, ForeignKey, String, Table, Text, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class CommitteeRequestStatus(str, enum.Enum):
    draft = "draft"
    # لدى مدير الإدارة — لطلبات المستخدمين فقط (dep_id معبّأ، migration 0056).
    department_review = "department_review"
    submitted = "submitted"
    under_review = "under_review"
    returned = "returned"
    pending_approval = "pending_approval"
    approved = "approved"
    rejected = "rejected"


class CommitteeDurationType(str, enum.Enum):
    """
    نوع مدة اللجنة (db/migrations/0037_committee_duration_type.sql) — طلب
    صاحبة المشروع 2026-10-29:
    - temporary (مؤقتة): بتاريخ بداية ونهاية إلزاميين.
    - permanent (دائمة): بلا أي تاريخ، وتُعتبر جارية دائمًا بعد الاعتماد.
    يُحدَّد بطلب التشكيل، ويُنسَخ للجنة عند الاعتماد، ولا يتغيّر بعدها.
    """

    temporary = "temporary"
    permanent = "permanent"


# الأعضاء المقترحون بالطلب — جدول وسيط بسيط (request_id, user_id)، بنفس
# نمط role_permissions في role.py. قابل للتعديل فقط أثناء draft/returned
# (تُفرض هذه القاعدة في الخدمة، Phase 2 — ليست قيدًا بقاعدة البيانات).
committee_formation_request_members = Table(
    "committee_formation_request_members",
    Base.metadata,
    Column(
        "request_id",
        UUID(as_uuid=True),
        ForeignKey("committee_formation_requests.request_id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("user_id", UUID(as_uuid=True), ForeignKey("users.user_id"), primary_key=True),
    Column("added_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)


class CommitteeFormationRequest(Base):
    __tablename__ = "committee_formation_requests"

    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    committee_name: Mapped[str] = mapped_column(String(200), nullable=False)
    statement: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_type: Mapped[CommitteeDurationType] = mapped_column(
        SAEnum(CommitteeDurationType, name="committee_duration_type", native_enum=True),
        nullable=False,
        server_default=CommitteeDurationType.temporary.value,
    )
    # NULL فقط للجنة الدائمة (CHECK chk_committee_formation_requests_dates، الهجرة 0037).
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    status: Mapped[CommitteeRequestStatus] = mapped_column(
        SAEnum(CommitteeRequestStatus, name="committee_request_status", native_enum=True),
        nullable=False,
        server_default=CommitteeRequestStatus.draft.value,
    )

    requested_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"), nullable=False
    )
    # رئيس اللجنة المقترح — عضو واحد من ضمن proposed_members، يُحدَّده مقدّم
    # الطلب عند التقديم (قرار موثّق 2026-08-27: فصل عن System Role نهائيًا).
    # يُتحقَّق من كونه فعلًا أحد الأعضاء المقترحين بطبقة الخدمة، وليس هنا.
    chair_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"), nullable=True
    )
    # أمين سر اللجنة المقترح — اختياري بعكس chair_user_id (طلب المدير
    # 2026-11-08، أوصلته لجين)، نفس قيد "أحد proposed_members" لو تحدّد،
    # يُتحقّق منه بطبقة الخدمة فقط (نفس نمط chair_user_id). committee_role_slug
    # الفعلي 'secretary' بـmigration 0041 — لا علاقة بالدور النظامي "امين
    # سر" الموجود مسبقًا (kind='user').
    secretary_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"), nullable=True
    )
    # رفع الطلب عن طريق مدير الإدارة (migration 0057): الإدارة المباشرة لمقدّم
    # الطلب. NULL = طلب أنشأه الآدمن بنفسه، ولا يمر بمراجعة الإدارة. لا تتغير
    # بعد أول إرسال، والانتقالات يفرضها trigger committee_request_department_guard.
    dep_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("departments.dep_id", ondelete="RESTRICT"), nullable=True
    )
    # آخر آدمن وافق على طلب الإدارة (أرسله للمكتب، أو أنشأ به اللجنة الدائمة).
    forwarded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"), nullable=True
    )
    forwarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    return_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    # آخر من رفع الطلب للرئيس التنفيذي ومتى (طلب لاما 2026-11-01 — migration
    # 0039). يُعبَّآن بـescalate_request فقط؛ NULL = لم يُرفع بعد.
    escalated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"), nullable=True
    )
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    requester: Mapped["User"] = relationship(foreign_keys=[requested_by], lazy="selectin")  # noqa: F821
    chair: Mapped["User | None"] = relationship(foreign_keys=[chair_user_id], lazy="selectin")  # noqa: F821
    secretary: Mapped["User | None"] = relationship(foreign_keys=[secretary_user_id], lazy="selectin")  # noqa: F821
    # يُحمَّلان صراحةً بـcommittee_service._request_load_options فقط.
    department: Mapped["Department | None"] = relationship(foreign_keys=[dep_id], lazy="raise_on_sql")  # noqa: F821
    forwarder: Mapped["User | None"] = relationship(foreign_keys=[forwarded_by], lazy="raise_on_sql")  # noqa: F821
    escalator: Mapped["User | None"] = relationship(foreign_keys=[escalated_by], lazy="selectin")  # noqa: F821
    proposed_members: Mapped[list["User"]] = relationship(  # noqa: F821
        secondary=committee_formation_request_members, lazy="selectin"
    )
    # lazy="selectin" (بنفس نمط chair/requester/proposed_members أعلاه) —
    # يضمن تحميلها تلقائيًا ضمن نفس الاستعلام دون MissingGreenlet بالسياق
    # غير المتزامن (Async)، دون الحاجة لإضافتها صراحة بـ.options() بكل
    # استدعاء (list_requests/get_request/create_request/update_request/
    # approve_request جميعها تمرّ عبر _load_request في نهاية المطاف).
    committee: Mapped["Committee | None"] = relationship(  # noqa: F821
        back_populates="source_request", uselist=False, lazy="selectin"
    )

    @property
    def committee_id(self) -> uuid.UUID | None:
        """
        معرّف اللجنة المعتمدة الناتجة عن هذا الطلب — None قبل الاعتماد.
        يُستخدم بالواجهة الأمامية (Task #15) للتنقّل المباشر من قائمة
        طلبات تشكيل اللجان لصفحة اللجنة نفسها عند اعتماد الطلب، بدل
        الاكتفاء بصفحة تفاصيل الطلب. لا عمود فعلي بقاعدة البيانات لهذا
        (عمدًا — راجع تعليق التصميم أعلى committee.py: source_request_id
        هو مسار التتبّع الوحيد)؛ هذا Property محسوب من علاقة committee
        فقط، وليس Column جديد.
        """
        return self.committee.committee_id if self.committee else None

    @property
    def is_editable(self) -> bool:
        """مسودة أو معادة للتعديل فقط — تُستخدم لاحقًا في Phase 2 كتحقق سريع."""
        return self.status in (CommitteeRequestStatus.draft, CommitteeRequestStatus.returned)

    @property
    def is_final(self) -> bool:
        """حالة نهائية لا يوجد بعدها أي انتقال (Approved/Rejected)."""
        return self.status in (CommitteeRequestStatus.approved, CommitteeRequestStatus.rejected)
