"""HTTP endpoints. Interactive docs are at /docs."""
import sqlite3
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from . import classifier, config, db, seed, service
from .schemas import (BLOCKER_INFO, AgingBucket, Blocker, BlockerCount, BlockerIn, Classification, Dashboard, Draft,
                      DraftEdit, FollowUpResult, FollowUpState, HistoryEvent, Invoice, InvoiceDetail, InvoiceIn, ReplyIn)


@asynccontextmanager
async def lifespan(_: FastAPI):
    with db.session() as conn:
        conn.executescript(db.SCHEMA)
        # Render's free plan wipes the disk on every restart, so an empty database refills itself.
        if conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 0:
            seed.reset(conn, service.today())
    yield


app = FastAPI(title="Invoice Blocker Follow-Up API", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.get("/api/health", tags=["system"])
def health() -> dict:
    return {"status": "ok", "classifier": "model" if config.ai_api_url() else "rules"}


@app.get("/api/blockers", tags=["system"])
def blockers() -> list[dict]:
    """Every blocker label with its display name, for filters and the correction menu."""
    return [{"value": b.value, "label": label, "description": text} for b, (label, text) in BLOCKER_INFO.items()]


@app.get("/api/dashboard", tags=["invoices"])
def dashboard() -> Dashboard:
    with db.session() as conn:
        invoices = [service.to_invoice(r) for r in conn.execute("SELECT * FROM invoices")]
    overdue = [i for i in invoices if i.days_overdue > 0]
    paid = [i for i in invoices if i.status == "paid"]

    def total(items: list[Invoice]) -> float:
        return round(sum(i.amount for i in items), 2)

    buckets = [("1-15 days", 1, 15), ("16-30 days", 16, 30), ("31-60 days", 31, 60), ("Over 60 days", 61, 10**6)]
    aging = []
    for label, low, high in buckets:
        items = [i for i in overdue if low <= i.days_overdue <= high]
        aging.append(AgingBucket(label=label, count=len(items), amount=total(items)))
    by_blocker = []
    for blocker in [*Blocker, None]:
        if items := [i for i in overdue if i.current_blocker == blocker]:
            label = BLOCKER_INFO[blocker][0] if blocker else "No reply yet"
            by_blocker.append(BlockerCount(blocker=blocker, label=label, count=len(items), amount=total(items)))
    return Dashboard(
        total_overdue_amount=total(overdue), overdue_count=len(overdue),
        average_days_overdue=round(sum(i.days_overdue for i in overdue) / len(overdue), 1) if overdue else 0,
        needs_action_count=sum(i.follow_up_state == "needs_action" for i in invoices),
        waiting_count=sum(i.follow_up_state == "waiting" for i in invoices),
        paid_amount=total(paid), paid_count=len(paid), aging=aging, by_blocker=by_blocker)


@app.get("/api/invoices", tags=["invoices"])
def list_invoices(
    state: FollowUpState | None = None,
    blocker: Blocker | Literal["none"] | None = Query(None, description='Use "none" for invoices with no reply yet'),
    overdue_only: bool = False,
    min_days_overdue: int = Query(0, ge=0),
    search: str = Query("", max_length=100, description="Matches client name or invoice number"),
    sort: Literal["days_overdue", "amount", "client_name", "due_date"] = "days_overdue",
    order: Literal["asc", "desc"] = "desc",
) -> list[Invoice]:
    with db.session() as conn:
        items = [service.to_invoice(r) for r in conn.execute("SELECT * FROM invoices")]
    needle = search.strip().lower()
    items = [
        i for i in items
        if (state is None or i.follow_up_state == state)
        and (blocker is None or (i.current_blocker or "none") == blocker)
        and (not overdue_only or i.days_overdue > 0)
        and i.days_overdue >= min_days_overdue
        and (needle in i.client_name.lower() or needle in i.number.lower())
    ]
    return sorted(items, key=lambda i: getattr(i, sort), reverse=order == "desc")


@app.post("/api/invoices", status_code=201, tags=["invoices"])
def create_invoice(body: InvoiceIn) -> InvoiceDetail:
    if body.due_date < body.issue_date:
        raise HTTPException(422, "due_date is before issue_date")
    ap, escalation = body.ap_contact, body.escalation_contact
    with db.session() as conn:
        try:
            invoice_id = db.insert(
                conn, "invoices", number=body.number, client_name=body.client_name, description=body.description,
                amount_cents=round(body.amount * 100), issue_date=body.issue_date.isoformat(),
                due_date=body.due_date.isoformat(), po_number=body.po_number,
                primary_name=body.primary_contact.name, primary_email=body.primary_contact.email,
                ap_name=ap and ap.name, ap_email=ap and ap.email,
                escalation_name=escalation and escalation.name, escalation_email=escalation and escalation.email)
        except sqlite3.IntegrityError:
            raise HTTPException(409, f"Invoice {body.number} already exists") from None
        db.add_event(conn, invoice_id, "invoice_created", "user", "Invoice added", f"{body.number} for ${body.amount:,.2f}")
        return service.detail(conn, invoice_id)


@app.get("/api/invoices/{invoice_id}", tags=["invoices"])
def get_invoice(invoice_id: int) -> InvoiceDetail:
    with db.session() as conn:
        return service.detail(conn, invoice_id)


@app.get("/api/invoices/{invoice_id}/history", tags=["invoices"])
def get_history(invoice_id: int) -> list[HistoryEvent]:
    with db.session() as conn:
        service.fetch(conn, "invoices", invoice_id, "Invoice")
        return service.history(conn, invoice_id)


@app.post("/api/invoices/{invoice_id}/mark-paid", tags=["invoices"])
def mark_paid(invoice_id: int) -> InvoiceDetail:
    with db.session() as conn:
        service.require_open(service.fetch(conn, "invoices", invoice_id, "Invoice"))
        db.update(conn, "invoices", invoice_id, status="paid", next_follow_up_on=None)
        conn.execute("UPDATE drafts SET status = 'discarded', updated_at = ? WHERE invoice_id = ? AND status = 'draft'",
                     (db.now(), invoice_id))
        db.add_event(conn, invoice_id, "marked_paid", "user", "Marked as paid")
        return service.detail(conn, invoice_id)


@app.post("/api/invoices/{invoice_id}/analyze-reply", tags=["follow-up"])
def analyze_reply(invoice_id: int, body: ReplyIn) -> FollowUpResult:
    """Paste a client reply. Returns the blocker, the next step and a draft."""
    with db.session() as conn:
        service.require_open(service.fetch(conn, "invoices", invoice_id, "Invoice"))
    # The model can take seconds, so no database connection is held while it runs.
    result = classifier.classify(body.reply_text, service.today())
    with db.session() as conn:
        return service.record_reply(conn, invoice_id, body.reply_text, result)


@app.post("/api/invoices/{invoice_id}/draft-reminder", tags=["follow-up"])
def draft_reminder(invoice_id: int) -> FollowUpResult:
    """Get the next reminder when the client has not replied."""
    with db.session() as conn:
        return service.plan_without_reply(conn, invoice_id)


@app.patch("/api/analyses/{analysis_id}", tags=["follow-up"])
def correct_blocker(analysis_id: int, body: BlockerIn) -> FollowUpResult:
    """The user picks a different blocker. The rules run again and a new draft is written."""
    with db.session() as conn:
        return service.correct_blocker(conn, analysis_id, body.blocker)


@app.patch("/api/drafts/{draft_id}", tags=["follow-up"])
def edit_draft(draft_id: int, body: DraftEdit) -> Draft:
    changes = body.model_dump(exclude_none=True)
    with db.session() as conn:
        row = service.open_draft(conn, draft_id)
        changes = {k: v for k, v in changes.items() if row[k] != v}
        if changes:
            db.update(conn, "drafts", draft_id, **changes, updated_at=db.now())
            db.add_event(conn, row["invoice_id"], "draft_edited", "user", "Draft edited",
                         "Changed " + ", ".join(k.replace("_", " ") for k in changes), {"draft_id": draft_id})
        return service.to_draft(service.fetch(conn, "drafts", draft_id, "Draft"))


@app.post("/api/drafts/{draft_id}/approve", tags=["follow-up"])
def approve_draft(draft_id: int) -> InvoiceDetail:
    """Records the reminder as sent and starts the wait. It does not send an email."""
    with db.session() as conn:
        return service.approve(conn, draft_id)


@app.post("/api/drafts/{draft_id}/discard", tags=["follow-up"])
def discard_draft(draft_id: int) -> InvoiceDetail:
    with db.session() as conn:
        row = service.open_draft(conn, draft_id)
        db.update(conn, "drafts", draft_id, status="discarded", updated_at=db.now())
        db.add_event(conn, row["invoice_id"], "draft_discarded", "user", "Draft discarded", row["subject"])
        return service.detail(conn, row["invoice_id"])


@app.post("/api/classify", tags=["system"])
def classify_text(body: ReplyIn) -> Classification:
    """Classify text without saving anything. Useful for testing the model."""
    return classifier.classify(body.reply_text, service.today())


@app.get("/api/demo/sample-replies", tags=["demo"])
def sample_replies() -> list[dict]:
    """Ready-made client replies to paste during the demo."""
    with db.session() as conn:
        ids = {r["number"]: r["id"] for r in conn.execute("SELECT id, number FROM invoices")}
    return [{"invoice_id": ids[number], "invoice_number": number, "title": title, "reply_text": text}
            for number, title, text in seed.SAMPLE_REPLIES if number in ids]


@app.post("/api/demo/reset", tags=["demo"])
def reset_demo() -> dict:
    """Delete everything and load the demo invoices again."""
    with db.session() as conn:
        return {"status": "reset", "invoices": seed.reset(conn, service.today())}
