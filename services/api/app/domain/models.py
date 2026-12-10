"""Core domain models (MongoDB documents) — see docs/architecture/06-data-model.md.

Pydantic v2 models. In Sprint 0 these become Beanie `Document` subclasses; they are
kept as plain models here so the schema can be reviewed and unit-tested in isolation.
"""
from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_SNIPPET_LINES = 20


def utcnow() -> datetime:
    return datetime.now(UTC)


class Region(StrEnum):
    EU = "eu"
    US = "us"
    IN = "in"


class Role(StrEnum):
    OWNER = "owner"
    LEAD = "lead"
    ENGINEER = "engineer"
    CLIENT_VIEWER = "client_viewer"
    REVIEWER = "reviewer"


class Severity(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class Category(StrEnum):
    SECURITY = "security"
    RELIABILITY = "reliability"
    DEPENDENCY = "dependency"
    SECRET = "secret"
    CONFIGURATION = "configuration"


class AuditStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    AWAITING_REVIEW = "awaiting_review"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


# Allowed audit transitions (docs/architecture/03-components.md, state machine).
AUDIT_TRANSITIONS: dict[AuditStatus, set[AuditStatus]] = {
    AuditStatus.QUEUED: {AuditStatus.RUNNING, AuditStatus.CANCELLED},
    AuditStatus.RUNNING: {AuditStatus.AWAITING_REVIEW, AuditStatus.COMPLETED,
                          AuditStatus.FAILED, AuditStatus.CANCELLED},
    AuditStatus.AWAITING_REVIEW: {AuditStatus.RUNNING},
    AuditStatus.COMPLETED: set(),
    AuditStatus.FAILED: set(),
    AuditStatus.CANCELLED: set(),
}


class Verdict(StrEnum):
    UNCONFIRMED = "unconfirmed"   # no reproducing test
    CONFIRMED = "confirmed"       # reproduced, no verified fix
    VERIFIED = "verified"         # reproduced and fix verified by referee
    REJECTED = "rejected"         # referee/human rejected


class FindingStatus(StrEnum):
    OPEN = "open"
    FIXED = "fixed"
    ACCEPTED_RISK = "accepted_risk"
    FALSE_POSITIVE = "false_positive"
    REGRESSED = "regressed"


class CertificateStatus(StrEnum):
    VALID = "valid"
    EXPIRING = "expiring"
    REVOKED = "revoked"
    EXPIRED = "expired"


class TenantScoped(BaseModel):
    """Every document carries tenant_id; repositories enforce it on every query."""
    model_config = ConfigDict(extra="forbid")
    id: str | None = None
    tenant_id: str
    created_at: datetime = Field(default_factory=utcnow)


# --------------------------------------------------------------------------- tenancy
class Branding(BaseModel):
    logo_url: str | None = None
    color: str = Field(default="#0C0E0D", pattern=r"^#[0-9A-Fa-f]{6}$")
    custom_domain: str | None = None


class RetentionSettings(BaseModel):
    findings_days: int = Field(default=730, ge=30, le=3650)
    snippets_days: int = Field(default=90, ge=0, le=365)
    allow_benchmark_use: bool = False   # opt-in only (Phase 7)


class Tenant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str | None = None
    slug: str
    name: str
    kind: Literal["agency", "direct"] = "agency"
    region: Region                       # immutable after creation (ADR-0008)
    plan: Literal["free", "studio", "agency", "enterprise"] = "free"
    branding: Branding = Field(default_factory=Branding)
    retention: RetentionSettings = Field(default_factory=RetentionSettings)
    created_at: datetime = Field(default_factory=utcnow)


class User(TenantScoped):
    email: str
    name: str
    role: Role
    locale: str = "en"
    mfa_enabled: bool = False
    sso_id: str | None = None


class Client(TenantScoped):
    name: str
    contact_email: str | None = None
    portal_enabled: bool = True


# --------------------------------------------------------------------------- projects
class RepoRef(BaseModel):
    provider: Literal["github", "gitlab", "bitbucket"]
    full_name: str
    default_branch: str = "main"
    installation_id: str | None = None   # Git app installation; tokens minted per action


class Project(TenantScoped):
    client_id: str
    repo: RepoRef
    schedule: Literal["manual", "on_pr", "weekly"] = "on_pr"
    monitoring: bool = False
    risk_score: int = Field(default=0, ge=0, le=100)


# --------------------------------------------------------------------------- audits
AgentName = Literal["prepare", "cartographer", "security", "reliability",
                    "reproducer", "fixer", "referee", "reporter"]


class AgentStep(BaseModel):
    agent: AgentName
    status: Literal["waiting", "running", "done", "skipped", "failed"] = "waiting"
    started_at: datetime | None = None
    finished_at: datetime | None = None
    summary: str = ""


class Cost(BaseModel):
    usd_minor: int = 0          # cents
    cap_usd_minor: int
    tokens_in: int = 0
    tokens_out: int = 0


class Audit(TenantScoped):
    project_id: str
    ref: str = "main"
    commit_sha: str | None = None
    depth: Literal["quick", "full"] = "full"
    request_signoff: bool = False
    status: AuditStatus = AuditStatus.QUEUED
    steps: list[AgentStep] = Field(default_factory=list)
    cost: Cost
    credits_reserved: int
    prompt_versions: dict[str, str] = Field(default_factory=dict)
    error: str | None = None
    finished_at: datetime | None = None

    def transition(self, new: AuditStatus) -> None:
        if new not in AUDIT_TRANSITIONS[self.status]:
            raise ValueError(f"illegal audit transition {self.status} -> {new}")
        self.status = new
        if new in (AuditStatus.COMPLETED, AuditStatus.FAILED, AuditStatus.CANCELLED):
            self.finished_at = utcnow()


# --------------------------------------------------------------------------- findings
class Location(BaseModel):
    file: str
    start_line: int = Field(ge=1)
    end_line: int | None = None


class Mapping(BaseModel):
    framework: str
    control: str


class Repro(BaseModel):
    test_path: str
    before: Literal["fail", "pass", "error"]
    after: Literal["fail", "pass", "error"] | None = None
    suite_passed: int | None = None
    suite_total: int | None = None
    test_code: str | None = None
    output: str | None = None
    explanation: str | None = None
    prompt_version: str | None = None


class Fix(BaseModel):
    diff: str
    reason: str = ""
    prompt_version: str | None = None


class PullRequestRef(BaseModel):
    url: str
    number: int
    state: Literal["open", "merged", "closed"] = "open"


class Finding(TenantScoped):
    audit_id: str
    project_id: str
    fingerprint: str
    title: str
    summary: str
    category: Category
    severity: Severity
    verdict: Verdict = Verdict.UNCONFIRMED
    status: FindingStatus = FindingStatus.OPEN
    location: Location
    snippet: str | None = None
    rule_id: str | None = None
    prompt_version: str | None = None
    repro: Repro | None = None
    fix: Fix | None = None
    mappings: list[Mapping] = Field(default_factory=list)
    pr: PullRequestRef | None = None
    review_state: Literal["pending", "signed", "rejected"] = "pending"

    @field_validator("snippet")
    @classmethod
    def _cap_snippet(cls, v: str | None) -> str | None:
        if v is not None and len(v.splitlines()) > MAX_SNIPPET_LINES:
            raise ValueError(f"snippet exceeds {MAX_SNIPPET_LINES} lines (NFR-02)")
        return v


# --------------------------------------------------------------------------- reviews & certificates
class ReviewChecklist(BaseModel):
    severity_correct: bool
    proof_meaningful: bool
    fix_safe: bool
    summary_accurate: bool

    def complete(self) -> bool:
        return all(self.model_dump().values())


class Review(TenantScoped):
    finding_id: str
    reviewer_id: str
    decision: Literal["approved", "rejected", "edited"]
    checklist: ReviewChecklist
    note: str = ""
    signed_at: datetime = Field(default_factory=utcnow)


class Certificate(TenantScoped):
    project_id: str
    audit_id: str
    slug: str = Field(min_length=12)     # >= 96 bits of randomness, base32
    status: CertificateStatus = CertificateStatus.VALID
    issued_at: datetime = Field(default_factory=utcnow)
    expires_at: datetime
    revoked_at: datetime | None = None
    revoked_reason: str | None = None
    payload: dict                         # canonical JSON that was signed
    signature: str                        # base64 Ed25519 (ADR-0009)
    key_id: str


# --------------------------------------------------------------------------- billing
class LedgerEntry(TenantScoped):
    kind: Literal["grant", "reserve", "settle", "refund", "purchase"]
    credits: int                          # signed: reserve is negative
    amount_minor: int = 0                 # money, integer minor units — never floats
    currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")
    ref: str                              # audit_id, invoice id, etc.


class CreditBalance(BaseModel):
    tenant_id: str
    balance: int = Field(ge=0)
    version: int = 0                      # optimistic concurrency inside transactions
