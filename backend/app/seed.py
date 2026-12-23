"""Demo data. Dates are relative to today, so the dashboard always looks current."""
import sqlite3
from datetime import date, timedelta

from . import db

# number, client, work, amount, days overdue, PO, primary, AP, escalation, past reminders (days ago)
_INVOICES = [
    ("INV-1041", "Harbor & Pine Cafe", "Menu redesign and print files", 1850.00, 12, None,
     ("Lena Ortiz", "lena@harborpine.example"), None, None, [5]),
    ("INV-1038", "Northwind Logistics", "Fleet tracking dashboard, phase 1", 12400.00, 34, None,
     ("Marcus Bell", "marcus.bell@northwind.example"), ("Dana Whitfield", "ap@northwind.example"),
     ("Priya Raman", "priya.raman@northwind.example"), [27, 14]),
    ("INV-1035", "Solara Dental Group", "Website refresh for 4 clinics", 7600.00, 52, "SD-2207",
     ("Tom Reyes", "tom@solaradental.example"), ("Accounts Payable", "billing@solaradental.example"),
     ("Dr. Aisha Khan", "aisha.khan@solaradental.example"), [45, 30, 16]),
    ("INV-1044", "Juniper Events", "Conference badge and signage design", 3275.50, 8, None,
     ("Sofia Lindqvist", "sofia@juniperevents.example"), None, None, []),
    ("INV-1032", "Atlas Fitness Studio", "Class booking app, final milestone", 5400.00, 67, None,
     ("Jordan Pike", "jordan@atlasfit.example"), None, ("Casey Morgan", "casey@atlasfit.example"), [60, 41, 22]),
    ("INV-1040", "Greenleaf Property Management", "Tenant portal maintenance, October", 2100.00, 21, "GL-88412",
     ("Hannah Cole", "hannah.cole@greenleaf.example"), ("Victor Osei", "payables@greenleaf.example"), None, [13]),
    ("INV-1046", "Copper Kettle Brewing", "Label artwork for winter range", 980.00, 4, None,
     ("Ben Archer", "ben@copperkettle.example"), None, None, []),
    ("INV-1036", "Meridian Legal Partners", "Client intake automation", 9850.00, 41, None,
     ("Rachel Stein", "rstein@meridianlegal.example"), ("Oliver Grant", "accounts@meridianlegal.example"),
     ("Judith Moore", "jmoore@meridianlegal.example"), [33, 18]),
    ("INV-1049", "Bluebird Preschool", "Enrollment form and email setup", 1420.00, -9, None,
     ("Maya Collins", "maya@bluebirdpreschool.example"), None, None, []),
    ("INV-1029", "Riverside Bikes", "Online store setup", 4300.00, 30, None,
     ("Owen Tate", "owen@riversidebikes.example"), None, None, [24]),
]
_PAID = "INV-1029"

SAMPLE_REPLIES = [
    ("INV-1038", "Missing PO", "Hi, our system rejected this one because there's no PO number on the invoice. We can't process it until that's added. Thanks, Marcus"),
    ("INV-1035", "Pending approval", "Sorry for the delay. It's still waiting for sign-off from our director, who has been travelling."),
    ("INV-1032", "Cash flow", "Honestly it's been a really slow quarter and cash flow is tight. Is there any way we could split this into smaller payments?"),
    ("INV-1041", "Payment scheduled", "Thanks for the nudge! We'll send the payment in 6 days with our next payment run."),
    ("INV-1040", "Wrong contact", "I don't handle invoices any more. Please contact Victor Osei at victor.osei@greenleaf.example and he'll sort it out."),
    ("INV-1036", "Dispute", "We were surprised by this. The total is higher than the $8,200 we agreed in the proposal, so we're not going to approve it as it stands."),
    ("INV-1044", "Missing document", "Hi! I never received the invoice, and finance will also need a W-9 from you before they can set you up."),
    ("INV-1046", "Payment method issue", "I tried to pay this online but my card was declined, and now the payment link won't load at all."),
    ("INV-1046", "Already paid", "We already paid this last week by bank transfer, reference CKB-55012. Can you check your side?"),
    ("INV-1041", "Unclear", "Got it, thanks. Will get back to you."),
]


def _at(day: date, hour: int) -> str:
    return f"{day.isoformat()}T{hour:02d}:00:00.000Z"


def reset(conn: sqlite3.Connection, today: date) -> int:
    for table in ("events", "drafts", "analyses", "invoices"):
        conn.execute(f"DELETE FROM {table}")
    for number, client, work, amount, overdue, po, primary, ap, escalation, reminders in _INVOICES:
        due = today - timedelta(days=overdue)
        issued = due - timedelta(days=30)
        invoice_id = db.insert(
            conn, "invoices", number=number, client_name=client, description=work, amount_cents=round(amount * 100),
            issue_date=issued.isoformat(), due_date=due.isoformat(), po_number=po,
            primary_name=primary[0], primary_email=primary[1],
            ap_name=ap and ap[0], ap_email=ap and ap[1],
            escalation_name=escalation and escalation[0], escalation_email=escalation and escalation[1],
            reminders_sent=len(reminders),
            last_contacted_on=(today - timedelta(days=reminders[-1])).isoformat() if reminders else None,
            next_follow_up_on=(today - timedelta(days=reminders[-1] - 5)).isoformat() if reminders else None,
        )
        db.add_event(conn, invoice_id, "invoice_created", "system", "Invoice issued", f"{number} for ${amount:,.2f}",
                     created_at=_at(issued, 9))
        for count, days_ago in enumerate(reminders, start=1):
            db.add_event(conn, invoice_id, "reminder_sent", "user", f"Reminder {count} sent",
                         f"To {primary[0]} <{primary[1]}>", created_at=_at(today - timedelta(days=days_ago), 10))
        if number == _PAID:
            db.update(conn, "invoices", invoice_id, status="paid", next_follow_up_on=None)
            db.add_event(conn, invoice_id, "marked_paid", "user", "Marked as paid",
                         created_at=_at(today - timedelta(days=20), 15))
    return len(_INVOICES)
