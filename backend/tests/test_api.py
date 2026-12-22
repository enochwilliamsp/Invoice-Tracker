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
