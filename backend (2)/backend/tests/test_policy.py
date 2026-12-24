from datetime import date

import pytest

from app.drafts import write_draft
from app.policy import InvoiceFacts, decide
from app.schemas import Blocker, Classification, Details, Recipient

TODAY = date(2026, 12, 22)
PRIMARY = Recipient(role="primary", name="Pat Lee", email="pat@x.example")
AP = Recipient(role="accounts_payable", name="Accounts Payable", email="ap@x.example")
BOSS = Recipient(role="escalation", name="Bo Ray", email="bo@x.example")


def facts(**changes):
    return InvoiceFacts(**{"amount": 1000, "days_overdue": 10, "reminders_sent": 0, "po_number": None,
                           "primary": PRIMARY, "accounts_payable": AP, "escalation": BOSS, **changes})


def found(blocker, confidence=0.9, **details):
    return Classification(blocker=blocker, confidence=confidence, source="model", details=Details(**details))


@pytest.mark.parametrize("inv, reply, rule, role, tone", [
    ({}, None, "REM-1", "primary", "friendly"),
    ({"reminders_sent": 1}, None, "REM-2", "accounts_payable", "neutral"),
    ({"reminders_sent": 3}, None, "REM-3", "escalation", "firm"),
    ({}, found("missing_po", po_number="77"), "PO-1", "accounts_payable", "friendly"),
    ({"po_number": "55"}, found("missing_po"), "PO-2", "accounts_payable", "friendly"),
    ({}, found("missing_po"), "PO-3", "primary", "friendly"),
    ({}, found("missing_document"), "DOC-1", "primary", "friendly"),
    ({}, found("wrong_contact", contact_email="n@x.example"), "CON-1", "new_contact", "friendly"),
    ({}, found("wrong_contact"), "CON-2", "accounts_payable", "friendly"),
    ({"accounts_payable": None}, found("wrong_contact"), "CON-3", "primary", "friendly"),
    ({}, found("pending_approval"), "APP-1", "primary", "neutral"),
    ({"days_overdue": 45}, found("pending_approval"), "APP-2", "escalation", "firm"),
    ({}, found("dispute"), "DIS-1", "primary", "neutral"),
    ({"po_number": "55"}, found("missing_po", po_is_wrong=True), "PO-3", "primary", "friendly"),
    ({}, found("payment_method_issue"), "METH-1", "primary", "friendly"),
    ({"amount": 5000}, found("cash_flow"), "CASH-1", "primary", "empathetic"),
    ({"amount": 4999.99}, found("cash_flow"), "CASH-2", "primary", "empathetic"),
    ({}, found("payment_scheduled", promised_date="2027-01-05"), "PAY-1", "primary", "friendly"),
    ({}, found("payment_scheduled"), "PAY-2", "primary", "neutral"),
    ({}, found("already_paid", payment_reference="A-1"), "PAID-1", "primary", "friendly"),
    ({}, found("already_paid"), "PAID-2", "accounts_payable", "friendly"),
    ({}, found("unclear"), "UNC-1", "primary", "neutral"),
])
def test_rules_and_drafts(inv, reply, rule, role, tone):
    f = facts(**inv)
    decision = decide(f, reply, TODAY)
    assert (decision.rule_id, decision.recipient.role, decision.tone) == (rule, role, tone)
    assert decision.follow_up_on > TODAY and decision.follow_up_on.weekday() < 5
    subject, body = write_draft(
        {"number": "INV-1", "client_name": "X", "amount": f.amount, "due_date": date(2026, 12, 12),
         "days_overdue": f.days_overdue, "po_number": f.po_number}, decision, reply.details if reply else Details(), TODAY)
    assert "INV-1" in subject and "None" not in body and "INV-1" in body


def test_promise_is_checked_after_the_promised_date():
    decision = decide(facts(), found("payment_scheduled", promised_date="2027-01-08"), TODAY)
    assert decision.follow_up_on == date(2027, 1, 11)  # Friday + 2 days is a Sunday, so Monday


def test_low_confidence_needs_review_unless_user_chose():
    low = found("pending_approval", confidence=0.4)
    assert decide(facts(), low, TODAY).needs_review
    low.source = "user"
    assert not decide(facts(), low, TODAY).needs_review


def test_every_blocker_has_a_rule():
    for blocker in Blocker:
        assert decide(facts(), found(blocker), TODAY).rule_id


def test_titles_are_kept_in_the_greeting():
    doctor = Recipient(role="escalation", name="Dr. Aisha Khan", email="a@x.example")
    decision = decide(facts(reminders_sent=3, escalation=doctor), None, TODAY)
    _, body = write_draft({"number": "INV-1", "client_name": "X", "amount": 10, "due_date": TODAY,
                           "days_overdue": 9, "po_number": None}, decision, Details(), TODAY)
    assert body.startswith("Hi Dr. Khan,")
