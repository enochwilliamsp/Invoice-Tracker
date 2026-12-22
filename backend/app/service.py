"""Joins the three separate steps: classify the reply, decide with rules, write a draft."""
import json
import sqlite3
from datetime import UTC, date, datetime

from fastapi import HTTPException

from . import db, drafts, policy
from .schemas import (BLOCKER_INFO, Analysis, Blocker, Classification, Contact, Decision, Details, Draft,
                      FollowUpResult, HistoryEvent, Invoice, InvoiceDetail, Recipient)


def today() -> date:
    return datetime.now(UTC).date()


def fetch(conn: sqlite3.Connection, table: str, row_id: int, name: str) -> sqlite3.Row:
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"{name} {row_id} not found")
    return row


def to_invoice(row: sqlite3.Row) -> Invoice:
    now = today()
    due = date.fromisoformat(row["due_date"])
    follow_up = row["next_follow_up_on"]
    if row["status"] == "paid":
        state = "paid"
    elif follow_up and date.fromisoformat(follow_up) > now:
        state = "waiting"
    elif due >= now and not follow_up:
        state = "not_due"
    else:
        state = "needs_action"

    def contact(prefix: str) -> Contact | None:
        return Contact(name=row[f"{prefix}_name"], email=row[f"{prefix}_email"]) if row[f"{prefix}_email"] else None

    return Invoice(
        id=row["id"], number=row["number"], client_name=row["client_name"], description=row["description"],
        amount=row["amount_cents"] / 100, issue_date=row["issue_date"], due_date=due,
        days_overdue=0 if row["status"] == "paid" else max(0, (now - due).days),
        po_number=row["po_number"], primary_contact=contact("primary"), ap_contact=contact("ap"),
        escalation_contact=contact("escalation"), status=row["status"], follow_up_state=state,
        current_blocker=row["current_blocker"], reminders_sent=row["reminders_sent"],
        last_contacted_on=row["last_contacted_on"], next_follow_up_on=follow_up,
    )


def to_draft(row: sqlite3.Row) -> Draft:
    return Draft(**{**dict(row), "decision": json.loads(row["decision"])})


def to_analysis(row: sqlite3.Row) -> Analysis:
    return Analysis(**{**dict(row), "classification": json.loads(row["classification"])})


def history(conn: sqlite3.Connection, invoice_id: int) -> list[HistoryEvent]:
    rows = conn.execute("SELECT * FROM events WHERE invoice_id = ? ORDER BY created_at, id", (invoice_id,))
    return [HistoryEvent(**{**dict(r), "data": json.loads(r["data"])}) for r in rows]


def detail(conn: sqlite3.Connection, invoice_id: int) -> InvoiceDetail:
    invoice = to_invoice(fetch(conn, "invoices", invoice_id, "Invoice"))
    analysis = conn.execute("SELECT * FROM analyses WHERE invoice_id = ? ORDER BY id DESC LIMIT 1", (invoice_id,)).fetchone()
    draft = conn.execute("SELECT * FROM drafts WHERE invoice_id = ? AND status = 'draft' ORDER BY id DESC LIMIT 1",
                         (invoice_id,)).fetchone()
    return InvoiceDetail(**invoice.model_dump(), latest_analysis=to_analysis(analysis) if analysis else None,
                         open_draft=to_draft(draft) if draft else None, history=history(conn, invoice_id))


def require_open(row: sqlite3.Row) -> None:
    if row["status"] == "paid":
        raise HTTPException(409, "This invoice is already paid")


def _facts(invoice: Invoice) -> policy.InvoiceFacts:
    def recipient(role: str, contact: Contact | None) -> Recipient | None:
        return Recipient(role=role, name=contact.name, email=contact.email) if contact else None

    return policy.InvoiceFacts(
        amount=invoice.amount, days_overdue=invoice.days_overdue, reminders_sent=invoice.reminders_sent,
        po_number=invoice.po_number, primary=recipient("primary", invoice.primary_contact),
        accounts_payable=recipient("accounts_payable", invoice.ap_contact),
        escalation=recipient("escalation", invoice.escalation_contact),
    )


def _plan(conn: sqlite3.Connection, invoice_id: int, analysis: Analysis | None) -> FollowUpResult:
    """Run the policy, write the draft, and save both. Any older open draft is replaced."""
    invoice = to_invoice(fetch(conn, "invoices", invoice_id, "Invoice"))
    classification = analysis.classification if analysis else None
    decision = policy.decide(_facts(invoice), classification, today())
    details = classification.details if classification else Details()
    subject, body = drafts.write_draft(invoice.model_dump(), decision, details, today())
    conn.execute("UPDATE drafts SET status = 'discarded', updated_at = ? WHERE invoice_id = ? AND status = 'draft'",
                 (db.now(), invoice_id))
    stamp = db.now()
    draft_id = db.insert(
        conn, "drafts", invoice_id=invoice_id, analysis_id=analysis.id if analysis else None,
        recipient_name=decision.recipient.name, recipient_email=decision.recipient.email,
        subject=subject, body=body, decision=decision.model_dump_json(), created_at=stamp, updated_at=stamp)
    db.add_event(conn, invoice_id, "next_step_chosen", "rules", decision.action_label, decision.explanation,
                 {"rule_id": decision.rule_id, "tone": decision.tone, "wait_days": decision.wait_days, "draft_id": draft_id})
    return FollowUpResult(invoice=invoice, analysis=analysis, decision=decision,
                          draft=to_draft(fetch(conn, "drafts", draft_id, "Draft")))


def record_reply(conn: sqlite3.Connection, invoice_id: int, reply_text: str, result: Classification) -> FollowUpResult:
    require_open(fetch(conn, "invoices", invoice_id, "Invoice"))
    analysis_id = db.insert(conn, "analyses", invoice_id=invoice_id, reply_text=reply_text,
                            classification=result.model_dump_json(), created_at=db.now())
    # A new reply needs a decision now, so any earlier waiting period ends.
    db.update(conn, "invoices", invoice_id, current_blocker=result.blocker.value, next_follow_up_on=today().isoformat())
    db.add_event(conn, invoice_id, "reply_received", "client", "Client replied", reply_text)
    how = "AI model" if result.source == "model" else "keyword rules"
    sure = f", {result.confidence:.0%} confident" if result.confidence is not None else ""
    db.add_event(conn, invoice_id, "blocker_detected", "ai" if result.source == "model" else "rules",
                 f"Blocker: {BLOCKER_INFO[result.blocker][0]}", f"Detected by {how}{sure}",
                 {"blocker": result.blocker.value, "analysis_id": analysis_id})
    return _plan(conn, invoice_id, to_analysis(fetch(conn, "analyses", analysis_id, "Analysis")))


def correct_blocker(conn: sqlite3.Connection, analysis_id: int, blocker: Blocker) -> FollowUpResult:
    row = fetch(conn, "analyses", analysis_id, "Analysis")
    invoice_id = row["invoice_id"]
    require_open(fetch(conn, "invoices", invoice_id, "Invoice"))
    newest = conn.execute("SELECT MAX(id) FROM analyses WHERE invoice_id = ?", (invoice_id,)).fetchone()[0]
    if newest != analysis_id:
        raise HTTPException(409, "Only the latest reply can be corrected")
    old = to_analysis(row).classification
    new = Classification(blocker=blocker, confidence=1.0, source="user", details=old.details)
    db.update(conn, "analyses", analysis_id, classification=new.model_dump_json())
    db.update(conn, "invoices", invoice_id, current_blocker=blocker.value, next_follow_up_on=today().isoformat())
    db.add_event(conn, invoice_id, "blocker_corrected", "user", f"Blocker set to {BLOCKER_INFO[blocker][0]}",
                 f"Was {BLOCKER_INFO[old.blocker][0]}", {"from": old.blocker.value, "to": blocker.value})
    return _plan(conn, invoice_id, to_analysis(fetch(conn, "analyses", analysis_id, "Analysis")))


def plan_without_reply(conn: sqlite3.Connection, invoice_id: int) -> FollowUpResult:
    require_open(fetch(conn, "invoices", invoice_id, "Invoice"))
    return _plan(conn, invoice_id, None)


def open_draft(conn: sqlite3.Connection, draft_id: int) -> sqlite3.Row:
    row = fetch(conn, "drafts", draft_id, "Draft")
    if row["status"] != "draft":
        raise HTTPException(409, f"This draft is already {row['status']}")
    return row


def approve(conn: sqlite3.Connection, draft_id: int) -> InvoiceDetail:
    row = open_draft(conn, draft_id)
    invoice = fetch(conn, "invoices", row["invoice_id"], "Invoice")
    require_open(invoice)
    decision = Decision(**json.loads(row["decision"]))
    # Count the wait from the day of approval. A promised date stays where it is.
    follow_up = max(decision.follow_up_on, policy.follow_up_date(today(), 1)) if decision.action == "confirm_promise" \
        else policy.follow_up_date(today(), decision.wait_days)
    db.update(conn, "drafts", draft_id, status="approved", updated_at=db.now())
    db.update(conn, "invoices", invoice["id"], reminders_sent=invoice["reminders_sent"] + 1,
              last_contacted_on=today().isoformat(), next_follow_up_on=follow_up.isoformat())
    db.add_event(conn, invoice["id"], "reminder_sent", "user", f"Approved: {row['subject']}",
                 f"To {row['recipient_name']} <{row['recipient_email']}>. Next follow-up {follow_up.isoformat()}.",
                 {"draft_id": draft_id, "subject": row["subject"], "body": row["body"]})
    return detail(conn, invoice["id"])
