import pytest

from app.seed import SAMPLE_REPLIES


def analyze(client, invoice_id, text):
    r = client.post(f"/api/invoices/{invoice_id}/analyze-reply", json={"reply_text": text})
    assert r.status_code == 200, r.text
    return r.json()


def test_full_flow(client, ids):
    invoice_id = ids["INV-1038"]
    before = client.get("/api/dashboard").json()
    result = analyze(client, invoice_id, "We can't process this without a PO number")
    assert result["decision"]["rule_id"] == "PO-3"
    draft_id = result["draft"]["id"]

    edited = client.patch(f"/api/drafts/{draft_id}", json={"body": "My own words"}).json()
    assert edited["body"] == "My own words"
    done = client.post(f"/api/drafts/{draft_id}/approve").json()
    assert done["follow_up_state"] == "waiting" and done["reminders_sent"] == 3 and done["open_draft"] is None
    assert [e["type"] for e in done["history"]][-5:] == [
        "reply_received", "blocker_detected", "next_step_chosen", "draft_edited", "reminder_sent"]
    assert done["history"][-1]["data"]["body"] == "My own words"

    after = client.get("/api/dashboard").json()
    assert after["waiting_count"] == before["waiting_count"] + 1
    assert client.post(f"/api/drafts/{draft_id}/approve").status_code == 409
    assert client.patch(f"/api/drafts/{draft_id}", json={"body": "x"}).status_code == 409


@pytest.mark.parametrize("number, title, text", SAMPLE_REPLIES)
def test_sample_replies_match_their_titles(client, ids, number, title, text):
    result = analyze(client, ids[number], text)
    blocker = result["analysis"]["classification"]["blocker"]
    labels = {b["value"]: b["label"] for b in client.get("/api/blockers").json()}
    assert labels[blocker] == title


def test_user_can_correct_the_blocker(client, ids):
    first = analyze(client, ids["INV-1041"], "Got it, thanks")
    second = client.patch(f"/api/analyses/{first['analysis']['id']}", json={"blocker": "dispute"}).json()
    assert second["decision"]["rule_id"] == "DIS-1"
    assert second["analysis"]["classification"]["source"] == "user"
    detail = client.get(f"/api/invoices/{ids['INV-1041']}").json()
    assert detail["open_draft"]["id"] == second["draft"]["id"]
    assert client.get("/api/invoices", params={"blocker": "dispute"}).json()[0]["number"] == "INV-1041"


def test_paid_invoice_is_closed(client, ids):
    invoice_id = ids["INV-1038"]
    client.post(f"/api/invoices/{invoice_id}/draft-reminder")
    paid = client.post(f"/api/invoices/{invoice_id}/mark-paid").json()
    assert paid["status"] == "paid" and paid["open_draft"] is None
    for path in ("mark-paid", "draft-reminder"):
        assert client.post(f"/api/invoices/{invoice_id}/{path}").status_code == 409


def test_filters(client):
    get = lambda **p: client.get("/api/invoices", params=p).json()
    assert len(get()) == 10
    assert [i["number"] for i in get(search="northwind")] == ["INV-1038"]
    assert [i["number"] for i in get(state="paid")] == ["INV-1029"]
    assert [i["number"] for i in get(min_days_overdue=60)] == ["INV-1032"]
    assert len(get(overdue_only=True)) == len(get(overdue_only=True, blocker="none")) == 8
    amounts = [i["amount"] for i in get(sort="amount", order="asc")]
    assert amounts == sorted(amounts)


def test_dashboard_adds_up(client):
    d = client.get("/api/dashboard").json()
    assert d["overdue_count"] == 8 == sum(b["count"] for b in d["aging"]) == sum(b["count"] for b in d["by_blocker"])
    assert d["total_overdue_amount"] == 43455.5 == sum(b["amount"] for b in d["aging"])


def test_create_and_reset(client):
    body = {"number": "INV-9", "client_name": "New Co", "amount": 19.99, "issue_date": "2026-01-01",
            "due_date": "2026-02-01", "primary_contact": {"name": "Al", "email": "al@new.example"}}
    created = client.post("/api/invoices", json=body)
    assert created.status_code == 201 and created.json()["amount"] == 19.99
    assert client.post("/api/invoices", json=body).status_code == 409
    assert client.post("/api/demo/reset").json()["invoices"] == 10
    assert client.get("/api/invoices", params={"search": "INV-9"}).json() == []


def test_errors_and_cors(client, ids):
    assert client.get("/api/invoices/9999").status_code == 404
    assert client.post(f"/api/invoices/{ids['INV-1038']}/analyze-reply", json={"reply_text": "  "}).status_code == 422
    r = client.get("/api/health", headers={"Origin": "https://app.vercel.app"})
    assert r.headers["access-control-allow-origin"] == "*"


WRONG_CONTACT = "I'm not the one who handles payments, you'll want to email our accounts team."


def test_draft_does_not_name_someone_the_client_did_not_mention(client, ids):
    invoice_id = ids["INV-1040"]  # Victor Osei is saved as its accounts payable contact
    sample = next(text for number, title, text in SAMPLE_REPLIES if title == "Wrong contact")
    assert analyze(client, invoice_id, sample)["draft"]["body"].startswith("Hi Victor,")

    result = analyze(client, invoice_id, WRONG_CONTACT)
    draft = result["draft"]
    assert "Victor" not in draft["body"] and "Victor" not in draft["recipient_name"]
    assert draft["body"].startswith("Hi accounts team,")
    assert draft["recipient_email"] == "payables@greenleaf.example"
    assert "saved on the invoice" in result["decision"]["review_reasons"][0]


def test_draft_uses_the_name_the_client_gave(client, ids):
    text = "I don't handle payments, please email Ama in accounts."
    assert analyze(client, ids["INV-1040"], text)["draft"]["body"].startswith("Hi Ama,")
    assert "Could you give me Ama's email address?" in analyze(client, ids["INV-1041"], text)["draft"]["body"]


def test_no_blocker_puts_another_saved_contact_in_the_email(client):
    replies = {
        "dispute": "The total is wrong", "missing_po": "We need a PO number", "missing_document": "Please resend the invoice",
        "wrong_contact": WRONG_CONTACT, "pending_approval": "Still waiting for approval",
        "payment_method_issue": "My card was declined", "cash_flow": "We need a payment plan",
        "already_paid": "We already paid this", "payment_scheduled": "Payment is scheduled", "unclear": "ok",
    }
    for invoice in client.get("/api/invoices", params={"overdue_only": True}).json():
        others = [c["name"].split()[-1] for c in (invoice["ap_contact"], invoice["escalation_contact"]) if c]
        for blocker, text in replies.items():
            result = analyze(client, invoice["id"], text)
            assert result["analysis"]["classification"]["blocker"] == blocker
            assert not [name for name in others if name != "Payable" and name in result["draft"]["body"]]


@pytest.mark.parametrize("number, text, expected", [
    ("INV-1036", "The total is higher than the $8,200 we agreed.", "You mentioned $8,200.00, and the invoice is for $9,850.00."),
    ("INV-1038", "We need a PO number. It is PO-991.", "Thank you for sending PO-991."),
    ("INV-1044", "We need your tax form first.", "- Tax form"),
    ("INV-1041", "Still waiting for approval, should be signed by 2099-01-05.", "You mentioned January 5, 2099"),
    ("INV-1046", "My card was declined.", "I'm sorry your card didn't go through."),
    ("INV-1046", "The payment link won't load.", "I'm sorry the payment link didn't work."),
    ("INV-1032", "Cash is tight, can I pay on 2099-01-05?", "You mentioned January 5, 2099. Can you pay the full $5,400.00 then"),
    ("INV-1032", "Cash is tight.", "Would it help to split it into three payments"),
    ("INV-1046", "We already paid this, reference CKB-55012.", "for reference CKB-55012"),
    ("INV-1041", "Payment is scheduled for 2099-01-05.", "I've noted January 5, 2099"),
])
def test_drafts_use_what_the_client_wrote(client, ids, number, text, expected):
    assert expected in analyze(client, ids[number], text)["draft"]["body"]


def test_a_second_request_in_the_reply_is_not_lost(client, ids):
    result = analyze(client, ids["INV-1038"], "We can't pay invoices without a PO. Also attach your W-9.")
    assert result["decision"]["rule_id"] == "PO-3"
    assert "The client also asked for: W-9 form." in result["decision"]["prep_steps"]


def test_two_amounts_are_not_guessed_at(client, ids):
    body = analyze(client, ids["INV-1036"], "Why is the total wrong? It says $4,500 but we said $3,800.")["draft"]["body"]
    assert "You mentioned $" not in body


def test_a_new_reply_carries_nothing_over_from_the_last_one(client, ids):
    first = "The total is higher than the $8,200 we agreed, contact Victor Osei at victor@x.example, PO-991."
    analyze(client, ids["INV-1036"], first)
    again = analyze(client, ids["INV-1036"], "The total is wrong.")
    client.post("/api/demo/reset")
    fresh = analyze(client, ids["INV-1036"], "The total is wrong.")
    assert again["draft"]["body"] == fresh["draft"]["body"]
    assert again["draft"]["recipient_email"] == fresh["draft"]["recipient_email"]
