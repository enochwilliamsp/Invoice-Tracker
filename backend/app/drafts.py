"""Turn a decision into an editable email. Fixed wording per action, so a draft never invents a fact."""
import re
from datetime import date

from . import config
from .schemas import Decision, Details

OPENERS = {
    "friendly": "I hope you're well.",
    "neutral": "I'm following up on the invoice below.",
    "empathetic": "Thank you for being open with me about this.",
    "firm": "I'm writing about an invoice that needs your attention.",
}


def _long_date(day: date) -> str:
    return f"{day.strftime('%B')} {day.day}, {day.year}"


def _body_for(action: str, inv: dict, d: Details, today: date) -> str:
    po = d.po_number or inv["po_number"] or ""
    po = po if po.upper().startswith("PO") else f"PO {po}"
    amount = f"${inv['amount']:,.2f}"
    docs = d.requested_documents or ["copy of the invoice"]
    promised = _long_date(d.promised_date) if d.promised_date else "the date you gave"
    parts = 3 if action == "offer_plan_3" else 2
    cents = round(inv["amount"] * 100)
    first = cents - (cents // parts) * (parts - 1)  # the first payment takes any odd cents
    plan = f"${first / 100:,.2f} now, then " + (
        f"${cents // parts / 100:,.2f} a month later" if parts == 2 else f"two monthly payments of ${cents // parts / 100:,.2f}")
    # Facts the client gave, worked into the email so it answers what they wrote.
    when = f"You mentioned {_long_date(d.promised_date)}. " if d.promised_date else ""
    disputed = f"You mentioned ${d.disputed_amount:,.2f}, and the invoice is for {amount}. " \
        if d.disputed_amount and d.disputed_amount != inv["amount"] else ""
    plan_question = when + "Can you pay the full amount then, or would it help to" if when else "Would it help to"
    failed = {"card": "your card", "transfer": "your transfer", "payment link": "the payment link",
              "payment portal": "the payment portal"}.get(d.failed_method or "", "the payment")
    failed += " didn't go through" if failed in ("your card", "your transfer", "the payment") else " didn't work"
    overdue = f"{inv['days_overdue']} day{'s' if inv['days_overdue'] != 1 else ''} overdue"
    if inv["days_overdue"] <= 0:
        overdue = f"due on {_long_date(inv['due_date'])}"

    return {
        "reissue_with_po": f"Thank you for sending {po}. I've attached the invoice again with that number added. Could you confirm it now has everything you need, and when payment will go out?",
        "resend_with_po": f"You mentioned a purchase order number. Our records show {po} for this work, and I've attached a copy of the invoice that shows it. Could you let me know when it's in your payment run?",
        "request_po": "You mentioned that this invoice needs a purchase order number. Could you send me the PO number, or tell me who can issue one? I'll send a corrected invoice as soon as I have it.",
        "send_documents": "Thanks for letting me know what was missing. I've attached the following:\n\n" + "\n".join(f"- {doc[0].upper() + doc[1:]}" for doc in docs) + "\n\nIs there anything else you need to process payment?",
        "send_to_new_contact": f"Your colleagues at {inv['client_name']} told me you're the right person for this invoice. I've attached a copy. Could you confirm you have it, and when we can expect payment?",
        "send_to_accounts_payable": "I understand your team handles payment for this invoice, so I've attached a copy. Could you confirm you have it, and when we can expect payment?",
        "request_contact": "Thanks for letting me know that this isn't yours to handle. Could you give me "
                           + (f"{d.contact_name}'s email address?" if d.contact_name else "the name and email address of the person who looks after payments?"),
        "nudge_approval": "Thanks for the update that this is waiting for approval. "
                          + (f"{when}Should I expect it to be signed off by then?" if when else "Do you know when it's likely to be signed off?")
                          + " If the approver needs anything from me, I can send it today.",
        "escalate_approval": f"This invoice is {overdue} and I understand it is still waiting for approval. Could you help get it signed off, and confirm a payment date by the end of this week?",
        "resolve_dispute": "Thank you for raising this. I'd like to get it right before we talk about payment. " + disputed + "Could you tell me which items or amounts you disagree with, and what you expected instead? I'm happy to go through it on a short call.",
        "offer_other_method": f"I'm sorry {failed}. " + (
            "I'll check our bank details and send them again, or I can send you a payment link instead."
            if d.failed_method == "transfer" else
            "There are other ways to pay: I can send you our bank details for a transfer, or a new payment link."
        ) + " Which would you prefer? I'll send it straight away.",
        "offer_plan_3": f"I understand that paying the full amount at once is difficult right now. {plan_question} split it into three payments: {plan}? If that works for you, reply to confirm and I'll put it in writing.",
        "offer_plan_2": f"I understand that paying the full amount at once is difficult right now. {plan_question} split it into two payments: {plan}? If that works for you, reply to confirm and I'll put it in writing.",
        "confirm_promise": f"Thank you for confirming that payment is on its way. I've noted {promised} on our side. If anything changes before then, please let me know.",
        "request_payment_date": "Thank you for letting me know that payment is on its way. Could you give me the date it will go out, so I can note it on our side?",
        "trace_payment": f"Thank you for the payment details. I'm checking our account for reference {d.payment_reference} and will confirm as soon as I find it.",
        "request_proof": "Thank you for letting me know that this has been paid. I can't match it on our side yet. Could you send me the payment date and reference so I can trace it?",
        "ask_reason": "Thanks for your reply. Is anything holding up payment on this invoice? If you need a document, a correction or a different contact on our side, tell me and I'll sort it out.",
        "first_reminder": f"This is a quick reminder that the invoice below is {overdue}. If payment is already on its way, thank you and please ignore this. If something is holding it up, let me know and I'll help.",
        "second_reminder": f"We sent a reminder about this invoice earlier, and it is now {overdue}. Could you tell me when payment will go out, or whether something is holding it up?",
        "escalate_no_reply": f"I've been trying to reach your team about this invoice, which is now {overdue}. Could you confirm a payment date by the end of this week, or point me to the person who can?",
    }[action].replace("the full amount", f"the full {amount}")


SUBJECTS = {
    "reissue_with_po": "Updated invoice {n} with PO number",
    "resend_with_po": "Invoice {n}: PO number",
    "request_po": "Invoice {n}: PO number needed",
    "send_documents": "Invoice {n}: documents you asked for",
    "resolve_dispute": "Invoice {n}: your concerns",
    "offer_other_method": "Invoice {n}: another way to pay",
    "offer_plan_3": "Invoice {n}: payment options",
    "offer_plan_2": "Invoice {n}: payment options",
    "confirm_promise": "Invoice {n}: thank you for confirming",
    "trace_payment": "Invoice {n}: tracing your payment",
    "request_proof": "Invoice {n}: payment reference",
    "request_contact": "Invoice {n}: who handles payment?",
    "first_reminder": "Reminder: invoice {n}",
    "second_reminder": "Second reminder: invoice {n}",
    "escalate_no_reply": "Overdue invoice {n}: response needed",
    "escalate_approval": "Overdue invoice {n}: approval needed",
}


def write_draft(inv: dict, decision: Decision, details: Details, today: date) -> tuple[str, str]:
    """inv needs number, client_name, amount, due_date, days_overdue and po_number."""
    subject = SUBJECTS.get(decision.action, "Invoice {n}").format(n=inv["number"])
    name = decision.recipient.name
    if name == "accounts team":
        greeting = "Hi accounts team"
    elif name == "Accounts Payable" or decision.action == "escalate_approval" and decision.recipient.role == "escalation":
        # The reply didn't name this person, so don't greet them as if it had.
        greeting = "Hello"
    elif re.match(r"(Dr|Mr|Mrs|Ms|Mx|Prof)\b", name):
        greeting = f"Hi {name.split()[0]} {name.split()[-1]}"
    else:
        greeting = f"Hi {name.split()[0]}"
    body = "\n\n".join([
        f"{greeting},",
        OPENERS[decision.tone],
        _body_for(decision.action, inv, details, today),
        f"Invoice: {inv['number']}\nAmount: ${inv['amount']:,.2f}\nDue date: {_long_date(inv['due_date'])}",
        f"Thank you,\n{config.sender_name()}\n{config.sender_company()}",
    ])
    return subject, body
