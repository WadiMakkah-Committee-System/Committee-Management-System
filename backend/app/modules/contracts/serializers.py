"""
الهدف:
تحويل صفوف الجداول إلى شكل العقد في واجهة العقود (src/domain/types.ts — شرط الخطة 5).

الحقول الاختيارية في types.ts تُحذف من الناتج إذا كانت فارغة.
"""

from datetime import UTC, datetime
from typing import Any

from app.modules.contracts.access import ContractAccess
from app.modules.contracts.models import CtrClause, CtrComment, CtrContract, CtrDecision


def _ui_status(status: str) -> str:
    """القاعدة تحفظ approved، والواجهة تعرف approved_demo."""
    return "approved_demo" if status == "approved" else status


def _iso(value: datetime) -> str:
    """نفس صيغة toISOString في المتصفح."""
    return value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def clause_out(clause: CtrClause) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": clause.clause_key,
        "title": clause.title,
        "kind": clause.kind,
        "text": clause.body,
        "originalText": clause.original_body,
        "selectedAlternativeId": clause.selected_alternative_id,
        "order": clause.position,
        "updatedAt": _iso(clause.updated_at),
    }
    if clause.definition_key is not None:
        out["definitionId"] = clause.definition_key
    if clause.after_clause_key is not None:
        out["afterClauseId"] = clause.after_clause_key
    if clause.reviewer_body is not None:
        out["reviewerEdit"] = {
            "text": clause.reviewer_body,
            "previous": clause.reviewer_previous_body,
            "at": _iso(clause.reviewer_edited_at),
            "round": clause.reviewer_round,
            "authorId": str(clause.reviewer_id),
        }
    return out


def _comment_out(comment: CtrComment) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": str(comment.comment_id),
        "scope": comment.scope,
        "authorRole": "reviewer",
        "authorId": str(comment.author_id),
        "at": _iso(comment.created_at),
        "text": comment.body,
        "status": comment.status,
        "round": comment.round,
        "replies": [
            {
                "id": str(reply.reply_id),
                "authorRole": "employee",
                "authorId": str(reply.author_id),
                "at": _iso(reply.created_at),
                "text": reply.body,
            }
            for reply in comment.replies
        ],
    }
    if comment.clause_key is not None:
        out["clauseId"] = comment.clause_key
    if comment.addressed_at is not None:
        out["addressedAt"] = _iso(comment.addressed_at)
    return out


def _decision_out(decision: CtrDecision) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": str(decision.decision_id),
        "kind": _ui_status(decision.kind),
        "at": _iso(decision.created_at),
        "round": decision.round,
        "authorRole": "reviewer",
        "authorId": str(decision.author_id),
    }
    if decision.kind == "returned":
        out["reason"] = decision.reason
    else:
        out["acknowledgedHighFindings"] = decision.acknowledged_high_findings
    return out


def record_out(contract: CtrContract, access: ContractAccess) -> dict[str, Any]:
    """العقد كاملًا، ورقم إصداره، وصاحبه، وسجله، وما يقدر المستخدم يسويه عليه."""
    body: dict[str, Any] = {
        "id": str(contract.contract_id),
        "reference": contract.reference,
        "template": {
            "templateId": contract.template_id,
            "version": contract.template_version,
            "categoryId": contract.category,
        },
        "status": _ui_status(contract.status),
        "data": contract.data,
        "clauses": [clause_out(c) for c in contract.clauses],
        "findings": contract.findings,
        "reviews": contract.review_runs,
        "createdAt": _iso(contract.created_at),
        "updatedAt": _iso(contract.updated_at),
        "submissionRound": contract.submission_round,
        "comments": [_comment_out(c) for c in contract.comments],
        "decisions": [_decision_out(d) for d in contract.decisions],
        "snapshots": [
            {
                "id": str(v.version_id),
                "round": v.round,
                "at": _iso(v.created_at),
                "reason": _ui_status(v.reason),
                "data": v.data,
                "clauses": v.clauses,
                "status": "under_review" if v.reason == "submitted" else "approved_demo",
            }
            for v in contract.versions
        ],
    }
    if contract.submitted_at is not None:
        body["submittedAt"] = _iso(contract.submitted_at)
    return {
        "contract": body,
        "version": contract.version,
        "owner_id": str(contract.owner_id),
        "activity": [
            {
                "id": str(e.event_id),
                "contractId": str(e.contract_id),
                "at": _iso(e.created_at),
                "type": e.event_type,
                "message": e.message,
            }
            for e in contract.events
        ],
        # للواجهة: إظهار الأزرار فقط. الحماية الفعلية في كل عملية.
        "can": {"edit": access.can_edit(contract), "review": access.can_review(contract)},
    }
