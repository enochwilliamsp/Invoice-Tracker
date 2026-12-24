"""Shared labels and the request/response shapes. /docs is generated from these."""
from datetime import date
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class Blocker(StrEnum):
    """In priority order, from ai/labels.md. If a reply gives two reasons, the one listed first wins."""
    DISPUTE = "dispute"
    MISSING_PO = "missing_po"
    MISSING_DOCUMENT = "missing_document"
    WRONG_CONTACT = "wrong_contact"
    PENDING_APPROVAL = "pending_approval"
    PAYMENT_METHOD_ISSUE = "payment_method_issue"
    CASH_FLOW = "cash_flow"
    ALREADY_PAID = "already_paid"
    PAYMENT_SCHEDULED = "payment_scheduled"
    UNCLEAR = "unclear"


BLOCKER_INFO: dict[Blocker, tuple[str, str]] = {
    Blocker.MISSING_PO: ("Missing PO", "Client needs a purchase order number added or corrected."),
    Blocker.MISSING_DOCUMENT: ("Missing document", "Client needs the invoice again, a corrected copy, or another file."),
    Blocker.WRONG_CONTACT: ("Wrong contact", "The invoice went to someone who does not handle payment."),
    Blocker.PENDING_APPROVAL: ("Pending approval", "The invoice is waiting for sign-off, vendor setup or an audit."),
    Blocker.DISPUTE: ("Dispute", "Client disagrees with the amount, the work or the terms."),
    Blocker.PAYMENT_METHOD_ISSUE: ("Payment method issue", "Client's card, payment link or portal is not working."),
    Blocker.CASH_FLOW: ("Cash flow", "Client cannot pay in full right now, or has paused spending."),
    Blocker.PAYMENT_SCHEDULED: ("Payment scheduled", "Client says payment is coming, often with a date."),
    Blocker.ALREADY_PAID: ("Already paid", "Client says payment was already sent."),
    Blocker.UNCLEAR: ("Unclear", "The reply does not say why payment is stuck."),
}

Tone = Literal["friendly", "neutral", "empathetic", "firm"]
FollowUpState = Literal["not_due", "needs_action", "waiting", "paid"]


class Details(BaseModel):
    """Facts pulled out of a client reply. Anything not found is null or empty."""
    promised_date: date | None = None
    po_number: str | None = None
    po_is_wrong: bool = Field(default=False, description="The client says the PO number on the invoice is wrong")
    contact_name: str | None = None
    contact_email: str | None = None
    disputed_amount: float | None = None
    requested_documents: list[str] = []
    payment_reference: str | None = None
    failed_method: str | None = Field(default=None, description="card, payment link, payment portal or transfer")


class Classification(BaseModel):
    blocker: Blocker
    confidence: float | None = Field(description="0 to 1, or null if the model gives none")
    source: Literal["model", "rules", "user"]
    evidence: list[str] = Field(default=[], description="Phrases in the reply that matched")
    details: Details
    model_disagrees_with_rules: bool = False
    fallback_reason: str | None = Field(default=None, description="Why the rule matcher was used instead of the model")


class Recipient(BaseModel):
    role: Literal["primary", "accounts_payable", "escalation", "new_contact"]
    name: str
    email: str


class Decision(BaseModel):
    rule_id: str
    action: str
    action_label: str
    explanation: str
    recipient: Recipient
    tone: Tone
    wait_days: int
    follow_up_on: date
    needs_review: bool
    review_reasons: list[str]
    prep_steps: list[str] = Field(description="Things the user should do before sending")


class Draft(BaseModel):
    id: int
    invoice_id: int
    analysis_id: int | None
    status: Literal["draft", "approved", "discarded"]
    recipient_name: str
    recipient_email: str
    subject: str
    body: str
    decision: Decision
    created_at: str
    updated_at: str


class Analysis(BaseModel):
    id: int
    invoice_id: int
    reply_text: str
    classification: Classification
    created_at: str


class Contact(BaseModel):
    name: str
    email: str


class Invoice(BaseModel):
    id: int
    number: str
    client_name: str
    description: str
    amount: float
    currency: Literal["USD"] = "USD"
    issue_date: date
    due_date: date
    days_overdue: int
    po_number: str | None
    primary_contact: Contact
    ap_contact: Contact | None
    escalation_contact: Contact | None
    status: Literal["open", "paid"]
    follow_up_state: FollowUpState
    current_blocker: Blocker | None
    reminders_sent: int
    last_contacted_on: date | None
    next_follow_up_on: date | None


class HistoryEvent(BaseModel):
    id: int
    invoice_id: int
    type: str
    actor: Literal["user", "client", "ai", "rules", "system"]
    title: str
    detail: str
    data: dict[str, Any]
    created_at: str


class InvoiceDetail(Invoice):
    latest_analysis: Analysis | None
    open_draft: Draft | None
    history: list[HistoryEvent] = Field(description="Oldest first")


class FollowUpResult(BaseModel):
    invoice: Invoice
    analysis: Analysis | None
    decision: Decision
    draft: Draft


class AgingBucket(BaseModel):
    label: str
    count: int
    amount: float


class BlockerCount(BaseModel):
    blocker: Blocker | None
    label: str
    count: int
    amount: float


class Dashboard(BaseModel):
    total_overdue_amount: float
    overdue_count: int
    average_days_overdue: float
    needs_action_count: int
    waiting_count: int
    paid_amount: float
    paid_count: int
    aging: list[AgingBucket]
    by_blocker: list[BlockerCount]


# ---- request bodies ----

class ContactIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(pattern=EMAIL_PATTERN, max_length=200)


class InvoiceIn(BaseModel):
    number: str = Field(min_length=1, max_length=40)
    client_name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    amount: float = Field(gt=0, le=100_000_000)
    issue_date: date
    due_date: date
    po_number: str | None = Field(default=None, max_length=60)
    primary_contact: ContactIn
    ap_contact: ContactIn | None = None
    escalation_contact: ContactIn | None = None


class ReplyIn(BaseModel):
    reply_text: str = Field(min_length=1, max_length=10_000)

    @field_validator("reply_text")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("reply_text is blank")
        return value.strip()


class BlockerIn(BaseModel):
    blocker: Blocker


class DraftEdit(BaseModel):
    recipient_name: str | None = Field(default=None, min_length=1, max_length=120)
    recipient_email: str | None = Field(default=None, pattern=EMAIL_PATTERN, max_length=200)
    subject: str | None = Field(default=None, min_length=1, max_length=300)
    body: str | None = Field(default=None, min_length=1, max_length=10_000)
