"""The policy engine: plain if-then rules from facts to a next step.

No AI, no database and no clock in here. The same input always gives the same decision, and every
decision names the rule that made it, so the user can see why.

After a reply, the next email goes back to the person who wrote it. It goes to someone else only when
they sent us to someone else, or when an approval has been stuck too long. If that address comes from the
invoice and not from the reply, the decision says so.
"""
from dataclasses import dataclass, field
from datetime import date, timedelta

from .schemas import BLOCKER_INFO, Blocker, Classification, Decision, Details, Recipient

LOW_CONFIDENCE = 0.6
LARGE_AMOUNT = 5_000
LONG_OVERDUE_DAYS = 45
MANY_REMINDERS = 3
GRACE_DAYS_AFTER_PROMISE = 2


@dataclass(frozen=True)
class InvoiceFacts:
    amount: float
    days_overdue: int
    reminders_sent: int
    po_number: str | None
    primary: Recipient
    accounts_payable: Recipient | None = None
    escalation: Recipient | None = None


@dataclass
class _Step:
    rule_id: str
    action: str
    label: str
    why: str
    recipient: Recipient
    tone: str
    wait_days: int
    review: list[str] = field(default_factory=list)
    prep: list[str] = field(default_factory=list)
    follow_up_on: date | None = None


def next_workday(day: date) -> date:
    return day + timedelta(days={5: 2, 6: 1}.get(day.weekday(), 0))


def follow_up_date(start: date, wait_days: int) -> date:
    return next_workday(start + timedelta(days=wait_days))


def _missing_po(inv: InvoiceFacts, d: Details, today: date) -> _Step:
    if d.po_number:
        return _Step("PO-1", "reissue_with_po", "Reissue the invoice with the PO number",
                     f"The client gave PO {d.po_number}, so the invoice can be corrected now.", inv.primary, "friendly", 5,
                     review=[f"The client says the PO on the invoice is wrong. Check that {d.po_number} is the new number."]
                     if d.po_is_wrong else [],
                     prep=[f"Add PO {d.po_number} to the invoice and attach the new copy."])
    if inv.po_number and not d.po_is_wrong:
        return _Step("PO-2", "resend_with_po", "Resend the invoice quoting the PO on file",
                     f"We already hold PO {inv.po_number} for this job.", inv.primary, "friendly", 5,
                     prep=[f"Attach a copy of the invoice that shows PO {inv.po_number}."])
    return _Step("PO-3", "request_po", "Ask the client for a PO number",
                 "The client needs a PO number and we do not have the right one.", inv.primary, "friendly", 3)


def _missing_document(inv: InvoiceFacts, d: Details, today: date) -> _Step:
    docs = d.requested_documents or ["copy of the invoice"]
    return _Step("DOC-1", "send_documents", "Send the missing documents",
                 "The client cannot process payment until they have: " + ", ".join(docs) + ".",
                 inv.primary, "friendly", 3, prep=[f"Attach: {doc}." for doc in docs])


def _wrong_contact(inv: InvoiceFacts, d: Details, today: date) -> _Step:
    if d.contact_email:
        new = Recipient(role="new_contact", name=d.contact_name or "Accounts Payable", email=d.contact_email)
        return _Step("CON-1", "send_to_new_contact", "Send the invoice to the right person",
                     "The client named someone else who handles payment.", new, "friendly", 4,
                     review=["This is a new email address. Check it before sending."],
                     prep=["Attach a copy of the invoice."])
    if inv.accounts_payable and inv.accounts_payable.email != inv.primary.email:
        # Greet only someone the client named. The saved contact's name would come out of nowhere.
        accounts = Recipient(role="accounts_payable", name=d.contact_name or "accounts team", email=inv.accounts_payable.email)
        gave = f"named {d.contact_name} but gave no email address" if d.contact_name else "gave no email address"
        return _Step("CON-2", "send_to_accounts_payable", "Send the invoice to accounts payable",
                     "The current contact does not handle payment, and this invoice has an accounts payable address saved.",
                     accounts, "friendly", 4,
                     review=[f"The client {gave}. This one is the accounts payable address saved on the invoice, so check it."],
                     prep=["Attach a copy of the invoice."])
    return _Step("CON-3", "request_contact", "Ask who handles payment",
                 "The current contact does not handle payment and gave no email address for someone who does.", inv.primary, "friendly", 3)


def _pending_approval(inv: InvoiceFacts, d: Details, today: date) -> _Step:
    if inv.days_overdue >= LONG_OVERDUE_DAYS or inv.reminders_sent >= MANY_REMINDERS:
        return _Step("APP-2", "escalate_approval", "Escalate the stuck approval",
                     f"Approval is still pending at {inv.days_overdue} days overdue after {inv.reminders_sent} reminders.",
                     inv.escalation or inv.primary, "firm", 3,
                     review=["This goes to the senior contact saved on the invoice, not to the person who replied."]
                     if inv.escalation else [])
    return _Step("APP-1", "nudge_approval", "Ask for an approval date",
                 "The invoice is waiting for sign-off, so a polite nudge is enough for now.", inv.primary, "neutral", 5)


def _dispute(inv: InvoiceFacts, d: Details, today: date) -> _Step:
    return _Step("DIS-1", "resolve_dispute", "Pause reminders and resolve the dispute",
                 "Chasing payment during a dispute makes it worse, so settle the disagreement first.",
                 inv.primary, "neutral", 2,
                 review=["The client disputes this invoice. Read their reply before sending."],
                 prep=["Check the quote, scope and hours for this job."])


def _payment_method_issue(inv: InvoiceFacts, d: Details, today: date) -> _Step:
    return _Step("METH-1", "offer_other_method", "Offer another way to pay",
                 "The client wants to pay, but their card, payment link or portal is not working.",
                 inv.primary, "friendly", 3,
                 prep=["Check that your payment link works, and have your bank details ready to send."])


def _cash_flow(inv: InvoiceFacts, d: Details, today: date) -> _Step:
    parts = 3 if inv.amount >= LARGE_AMOUNT else 2
    return _Step(f"CASH-{1 if parts == 3 else 2}", f"offer_plan_{parts}", f"Offer to split payment into {parts} parts",
                 f"The client cannot pay in full. Invoices {'of' if parts == 3 else 'under'} ${LARGE_AMOUNT:,}"
                 f"{' or more' if parts == 3 else ''} get {parts} monthly payments.",
                 inv.primary, "empathetic", 4,
                 review=["This offers the client new payment terms. Confirm you are happy with them."])


def _payment_scheduled(inv: InvoiceFacts, d: Details, today: date) -> _Step:
    if d.promised_date and d.promised_date >= today:
        check_on = next_workday(d.promised_date + timedelta(days=GRACE_DAYS_AFTER_PROMISE))
        return _Step("PAY-1", "confirm_promise", "Confirm the date and wait",
                     f"The client promised payment by {d.promised_date.isoformat()}. "
                     f"Check {GRACE_DAYS_AFTER_PROMISE} days after that.",
                     inv.primary, "friendly", (check_on - today).days, follow_up_on=check_on)
    return _Step("PAY-2", "request_payment_date", "Ask for an exact payment date",
                 "The client says payment is coming but gave no date.", inv.primary, "neutral", 3)


def _already_paid(inv: InvoiceFacts, d: Details, today: date) -> _Step:
    if d.payment_reference:
        return _Step("PAID-1", "trace_payment", "Trace the payment",
                     f"The client gave payment reference {d.payment_reference}.", inv.primary, "friendly", 2,
                     prep=[f"Look for {d.payment_reference} in your bank account. If it is there, mark the invoice as paid."])
    return _Step("PAID-2", "request_proof", "Ask for the payment reference",
                 "The client says they paid but gave no reference.",
                 inv.primary, "friendly", 2,
                 prep=["Check your bank account first. If the money is there, mark the invoice as paid."])


def _unclear(inv: InvoiceFacts, d: Details, today: date) -> _Step:
    return _Step("UNC-1", "ask_reason", "Ask what is holding payment up",
                 "The reply does not say why payment is stuck.", inv.primary, "neutral", 3,
                 review=["No clear reason was found in the reply. Pick one yourself if you can see it."])


RULES = {
    Blocker.MISSING_PO: _missing_po,
    Blocker.MISSING_DOCUMENT: _missing_document,
    Blocker.WRONG_CONTACT: _wrong_contact,
    Blocker.PENDING_APPROVAL: _pending_approval,
    Blocker.DISPUTE: _dispute,
    Blocker.PAYMENT_METHOD_ISSUE: _payment_method_issue,
    Blocker.CASH_FLOW: _cash_flow,
    Blocker.PAYMENT_SCHEDULED: _payment_scheduled,
    Blocker.ALREADY_PAID: _already_paid,
    Blocker.UNCLEAR: _unclear,
}


def _no_reply(inv: InvoiceFacts) -> _Step:
    if inv.reminders_sent >= MANY_REMINDERS or inv.days_overdue >= LONG_OVERDUE_DAYS:
        return _Step("REM-3", "escalate_no_reply", "Escalate to a senior contact",
                     f"No answer after {inv.reminders_sent} reminders and {inv.days_overdue} days overdue.",
                     inv.escalation or inv.accounts_payable or inv.primary, "firm", 5)
    if inv.reminders_sent >= 1:
        return _Step("REM-2", "second_reminder", "Send a second reminder",
                     "An earlier reminder got no answer.", inv.accounts_payable or inv.primary, "neutral", 5)
    return _Step("REM-1", "first_reminder", "Send a first reminder",
                 "Nobody has followed up on this invoice yet.", inv.primary, "friendly", 7)


def decide(inv: InvoiceFacts, classification: Classification | None, today: date) -> Decision:
    """Pass classification=None when the client has not replied."""
    if classification is None:
        step = _no_reply(inv)
    else:
        step = RULES[classification.blocker](inv, classification.details, today)
        if classification.details.requested_documents and step.action != "send_documents":
            step.prep.append("The client also asked for: " + ", ".join(classification.details.requested_documents) + ".")
        if classification.source != "user":
            if classification.confidence is not None and classification.confidence < LOW_CONFIDENCE \
                    and classification.blocker is not Blocker.UNCLEAR:
                step.review.append(f"Low confidence ({classification.confidence:.0%}) that this is "
                                   f"\"{BLOCKER_INFO[classification.blocker][0]}\". Check it is right.")
            if classification.model_disagrees_with_rules:
                step.review.append("The AI model and the keyword check disagree on the reason. Check it is right.")
    return Decision(
        rule_id=step.rule_id, action=step.action, action_label=step.label, explanation=step.why,
        recipient=step.recipient, tone=step.tone, wait_days=step.wait_days,
        follow_up_on=step.follow_up_on or follow_up_date(today, step.wait_days),
        needs_review=bool(step.review), review_reasons=step.review, prep_steps=step.prep,
    )
