import time
from datetime import date
from pathlib import Path

import httpx
import pytest

from app import classifier, config
from app.classifier import classify, classify_with_rules
from app.extraction import extract_details, find_date
from app.schemas import Blocker

TODAY = date(2026, 12, 22)  # a Tuesday


@pytest.mark.parametrize("text, expected", [
    ("We need a PO number before we can pay this", "missing_po"),
    ("There’s no purchase order on this invoice.", "missing_po"),
    ("Could you resend the invoice? I can't find it", "missing_document"),
    ("Accounts need your bank details first", "missing_document"),
    ("You have the wrong person, sorry", "wrong_contact"),
    ("Sam has left the company", "wrong_contact"),
    ("Still pending approval from finance", "pending_approval"),
    ("It hasn't been approved yet, still with my manager", "pending_approval"),
    ("I think we were overcharged", "dispute"),
    ("You never delivered the second batch", "dispute"),
    ("Can we do a payment plan?", "cash_flow"),
    ("We can't pay the whole thing this month, money is tight", "cash_flow"),
    ("It will be paid on Friday", "payment_scheduled"),
    ("We'll transfer the funds next week", "payment_scheduled"),
    ("This was paid on December 3", "already_paid"),
    ("I sent the payment yesterday", "already_paid"),
    ("The logo files still don't work so we're holding payment until it's fixed.", "dispute"),
    ("We're waiting for a big customer to pay us before we can settle this.", "cash_flow"),
    ("We will get this paid by January 8.", "payment_scheduled"),
    ("This has not been approved so it can't be paid", "pending_approval"),
    ("I no longer work here", "wrong_contact"),
    ("ok thanks", "unclear"),
    ("Sorry, we haven't paid yet", "unclear"),
])
def test_rule_matcher(text, expected):
    assert classify_with_rules(text, TODAY).blocker == expected


@pytest.mark.parametrize("text, expected", [
    ("The invoice has the wrong PO number, and the hourly rate doesn't match what we approved.", "dispute"),
    ("We need a PO number, and it is still waiting for approval from the CFO.", "missing_po"),
    ("My card was declined, I'll try again tomorrow.", "payment_method_issue"),
    ("Card got declined, and money is tight right now.", "payment_method_issue"),
    ("Cash is tight, can I pay Friday?", "cash_flow"),
    ("We need your tax form before we can add you to the payment system.", "missing_document"),
])
def test_two_reasons_follow_the_priority_in_ai_labels_md(text, expected):
    assert classify_with_rules(text, TODAY).blocker == expected


@pytest.mark.parametrize("text", [
    "I can't get into the billing portal right now. Could you send me a payment link?",
    "The payment link doesn't open.",
    "Our transfer was rejected twice.",
])
def test_payment_method_issue(text):
    assert classify_with_rules(text, TODAY).blocker == "payment_method_issue"


def test_two_reasons_give_low_confidence():
    result = classify_with_rules("We need a PO number, and it is still waiting for approval from the CFO.", TODAY)
    assert result.confidence < 0.6


@pytest.mark.parametrize("text, expected", [
    ("on January 5", date(2027, 1, 5)),
    ("on the 5th of January", date(2027, 1, 5)),
    ("by 2027-01-15", date(2027, 1, 15)),
    ("this Friday", date(2026, 12, 25)),
    ("next Friday", date(2027, 1, 1)),
    ("in 10 days", date(2027, 1, 1)),
    ("end of the month", date(2026, 12, 31)),
    ("February 31", None),
    ("soon", None),
])
def test_dates(text, expected):
    assert find_date(text, TODAY) == expected


def test_past_date_is_not_a_promise():
    assert extract_details("We paid on December 3", TODAY).promised_date is None


def test_details():
    d = extract_details("PO number is PO-4471. Please contact Priya Shah at priya@acme.example.", TODAY)
    assert (d.po_number, d.contact_name, d.contact_email) == ("PO-4471", "Priya Shah", "priya@acme.example")
    assert extract_details("we need a PO number on this", TODAY).po_number is None


@pytest.mark.parametrize("text, name", [
    ("I don't handle payments, please email Ama in accounts.", "Ama"),
    ("I've changed teams. Janet Hill looks after billing now.", "Janet Hill"),
    ("Please contact Accounts Payable.", None),
    ("Email our finance team. She handles it.", None),
])
def test_contact_name_without_an_email_address(text, name):
    assert extract_details(text, TODAY).contact_name == name


def fake_model(monkeypatch, response=None, error=None, provider="json"):
    monkeypatch.setenv("AI_API_URL", "https://model.example/classify")
    monkeypatch.setenv("AI_PROVIDER", provider)

    def post(url, **kwargs):
        if error:
            raise error
        return httpx.Response(200, json=response, request=httpx.Request("POST", url))
    monkeypatch.setattr(classifier.httpx, "post", post)


def test_model_answer_is_used(monkeypatch):
    fake_model(monkeypatch, {"label": "dispute", "confidence": 0.93})
    result = classify("ok thanks", TODAY)
    assert (result.blocker, result.source, result.confidence) == (Blocker.DISPUTE, "model", 0.93)


@pytest.mark.parametrize("content", ["cash_flow", " cash_flow.\n", '{"label": "cash_flow"}', '```json\n{"label": "Cash flow"}\n```'])
def test_chat_model_answer(monkeypatch, content):
    fake_model(monkeypatch, {"choices": [{"message": {"content": content}}]}, provider="openai")
    assert classify("hello", TODAY).blocker == "cash_flow"


def test_disagreement_is_flagged(monkeypatch):
    fake_model(monkeypatch, {"label": "dispute", "confidence": 0.9})
    assert classify("We need a PO number", TODAY).model_disagrees_with_rules


@pytest.mark.parametrize("kwargs", [
    {"error": httpx.ConnectTimeout("slow")},
    {"response": {"label": "something_else"}},
    {"response": ["bad"]},
    {"response": {"label": "dispute", "details": {"promised_date": "not a date"}}},
])
def test_falls_back_to_rules(monkeypatch, kwargs):
    fake_model(monkeypatch, **kwargs)
    result = classify("We need a PO number", TODAY)
    assert (result.blocker, result.source) == ("missing_po", "rules")
    assert result.fallback_reason


def test_adaption_key_alone_sends_the_tested_request(monkeypatch):
    for name in ("AI_API_URL", "AI_PROVIDER", "AI_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ADAPTION_API_KEY", "secret")
    sent = {}

    def post(url, **kwargs):
        sent.update(url=url, **kwargs)
        return httpx.Response(200, json={"choices": [{"message": {"content": "dispute"}}]}, request=httpx.Request("POST", url))
    monkeypatch.setattr(classifier.httpx, "post", post)

    assert classify("Too expensive {reply}", TODAY).blocker == "dispute"
    assert sent["url"] == "https://api.prod.adaptionlabs.ai/api/v1/chat/completions"
    assert sent["headers"] == {"Authorization": "Bearer secret"}
    assert sent["timeout"] == 8
    body = sent["json"]
    message = body.pop("messages")
    assert body == {"model": "qwen4-35b-a3b", "temperature": 0, "reasoning_effort": "none", "max_tokens": 300}
    assert len(message) == 1 and message[0]["role"] == "user"
    assert message[0]["content"].endswith("Client reply:\nToo expensive {reply}")


def test_a_model_that_never_finishes_is_given_up_on(monkeypatch):
    fake_model(monkeypatch, {"label": "dispute"})
    monkeypatch.setenv("AI_TIMEOUT_SECONDS", "0.05")
    monkeypatch.setattr(classifier, "_ask_model", lambda text: time.sleep(0.3))
    result = classify("We need a PO number", TODAY)
    assert (result.blocker, result.source) == ("missing_po", "rules")
    assert "TimeoutError" in result.fallback_reason


def test_adaption_key_is_not_sent_to_another_address(monkeypatch):
    monkeypatch.setenv("ADAPTION_API_KEY", "secret")
    monkeypatch.setenv("AI_API_URL", "https://model.example/classify")
    monkeypatch.delenv("AI_API_KEY", raising=False)
    assert config.ai_api_key() == ""


def test_prompt_matches_the_ai_folder():
    original = Path(__file__).parents[2] / "ai" / "prompt.txt"
    if not original.exists():
        pytest.skip("the ai folder is not here")
    assert classifier.PROMPT == original.read_text(encoding="utf-8").strip()
