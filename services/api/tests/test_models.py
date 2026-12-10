import pytest
from pydantic import ValidationError

from app.domain.models import (
    Audit,
    AuditStatus,
    Cost,
    Finding,
    Location,
    Region,
    ReviewChecklist,
    Tenant,
)


def make_audit():
    return Audit(tenant_id="t1", project_id="p1", cost=Cost(cap_usd_minor=600), credits_reserved=2)


def test_audit_state_machine():
    a = make_audit()
    a.transition(AuditStatus.RUNNING)
    a.transition(AuditStatus.AWAITING_REVIEW)
    a.transition(AuditStatus.RUNNING)
    a.transition(AuditStatus.COMPLETED)
    assert a.finished_at is not None
    with pytest.raises(ValueError):
        a.transition(AuditStatus.RUNNING)


def test_queued_cannot_complete_directly():
    with pytest.raises(ValueError):
        make_audit().transition(AuditStatus.COMPLETED)


def test_snippet_limited_to_20_lines():
    base = {"tenant_id": "t1", "audit_id": "a", "project_id": "p", "fingerprint": "f", "title": "t",
            "summary": "s", "category": "security", "severity": "high",
            "location": Location(file="x.py", start_line=1)}
    Finding(**base, snippet="\n".join(["x"] * 20))
    with pytest.raises(ValidationError):
        Finding(**base, snippet="\n".join(["x"] * 21))


def test_tenant_rejects_unknown_fields_and_bad_colour():
    with pytest.raises(ValidationError):
        Tenant(slug="n", name="N", region=Region.EU, branding={"color": "red"})
    with pytest.raises(ValidationError):
        Tenant(slug="n", name="N", region="mars")


def test_review_checklist_complete():
    assert ReviewChecklist(severity_correct=True, proof_meaningful=True, fix_safe=True, summary_accurate=True).complete()
    assert not ReviewChecklist(severity_correct=True, proof_meaningful=False, fix_safe=True, summary_accurate=True).complete()


def test_ids_are_time_ordered_and_unique():
    import time

    from app.core.db import new_id
    ids = []
    for _ in range(5):
        ids.append(new_id("aud"))
        time.sleep(0.002)
    assert ids == sorted(ids) and len(set(ids)) == 5
    assert all(len(i) == len("aud_") + 27 for i in ids)
