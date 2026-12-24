"""Work out why payment is stuck.

The hosted model is used when ADAPTION_API_KEY or AI_API_URL is set. If neither is, or the model fails,
times out, or returns a label we don't know, the rule matcher below answers instead, so the demo never depends on the model.
This module only labels the reply. What to do about it is decided in policy.py.
"""
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import httpx

from . import config
from .extraction import extract_details
from .schemas import Blocker, Classification, Details

log = logging.getLogger(__name__)

# httpx only limits the gap between bytes, so a slow drip could outlast the timeout. Waiting on a
# worker thread limits the whole call.
_model_calls = ThreadPoolExecutor(max_workers=8, thread_name_prefix="ai-model")

# A copy of ai/prompt.txt, because Render only deploys the backend folder. The model's test score
# belongs to this exact text, so if ai/prompt.txt changes, copy it here again.
PROMPT = (Path(__file__).parent / "prompt.txt").read_text(encoding="utf-8").strip()

# (pattern, weight). 3 = says it outright, 2 = strong hint, 1 = weak hint.
PATTERNS: dict[Blocker, list[tuple[str, int]]] = {
    Blocker.MISSING_PO: [
        (r"\b(wrong|incorrect|old|outdated) (PO|purchase order)\b|\bwhat'?s the PO\b", 3),
        (r"\b(need|needs|require|requires|missing|without|no|add|include|provide|quote|lack(s|ing)?)\b[^.?!\n]{0,40}\b(PO|P\.O\.|purchase order)(?!\w)", 3),
        (r"\b(PO|purchase order)\s*(number|no\.?|#)", 2),
        (r"\bpurchase order\b", 2),
    ],
    Blocker.MISSING_DOCUMENT: [
        (r"\bre-?issue\b|\b(corrected|revised|amended) (copy|invoice|version)\b", 3),
        (r"\b(needs?|require|without|missing)\b[^.?!\n]{0,30}\b(tax form|final files|tax (listed|shown|itemi[sz]ed))\b", 3),
        (r"\b(never|didn'?t|haven'?t|did not|have not|don'?t|do not)\s+(actually\s+)?(got|get|receive|received|seen|see|have)\b[^.?!\n]{0,20}\b(invoice|copy)\b", 3),
        (r"\b(re-?send|send (me|us|over|across)?)\b[^.?!\n]{0,30}\b(invoice|copy|pdf|w-?9|time ?sheets?|contract|receipts?)\b", 3),
        (r"\b(need|require|missing|waiting (on|for))\b[^.?!\n]{0,30}\b(w-?9|tax (form|invoice)|time ?sheets?|receipts?|(bank|wire|ach) (details|info\w*)|proof of delivery|contract)\b", 3),
        (r"\b(don'?t|do not|can'?t|cannot) (see|find|locate)\b[^.?!\n]{0,30}\b(it|this|invoice|copy|inbox)\b", 2),
        (r"\b(forward|send)(ing)?\b[^.?!\n]{0,25}\bagain\b", 2),
        (r"\b(w-?9|can'?t open the (file|attachment|pdf))\b", 2),
    ],
    Blocker.WRONG_CONTACT: [
        (r"\b(wrong|not the right|not the correct) (person|contact|department|email|address)\b", 3),
        (r"\b(no longer|don'?t|do not|not) (work (here|there|for|at|in|with)|handle|deal with|manage|responsible for|in charge of)\b[^.?!\n]{0,40}", 3),
        (r"\b(moved|switched|transferred) to (another|a different|a new) (team|department|role|company)\b", 3),
        (r"\b(looks after|handles|takes care of|is responsible for|deals with)\b[^.?!\n]{0,20}\b(billing|payments?|invoices?|accounts)\b", 3),
        (r"\b(has|have|she'?s|he'?s|they'?ve) (left|moved on from) (the )?(company|team|business)\b", 3),
        (r"\b(please |you should |try to )?(contact|email|reach out to|speak (to|with)|forward (this|it) to|send (this|it|these|them) to|direct (this|it) to)\b[^.?!\n]{0,60}@", 2),
    ],
    Blocker.PENDING_APPROVAL: [
        (r"\b(vendor|supplier) (setup|set-up|registration|onboarding)\b|\baudit\b", 3),
        (r"\b(authori[sz]ed to approve|approver|approve payments?)\b", 3),
        (r"\b(waiting|awaiting|pending|needs?|requires?|still)\b[^.?!\n]{0,40}\b(approval|approve[ds]?|sign[- ]?off|signature|authori[sz]\w+)\b", 3),
        (r"\b(not|n'?t)( yet)?( been)? (approved|signed( off)?|authori[sz]ed)\b|\b(should|will|to) be (approved|signed)\b", 3),
        (r"\b(approval|sign[- ]?off)\b", 2),
        (r"\b(in|under|for) review\b|\breviewing\b", 1),
        (r"\b(manager|director|cfo|finance (team|department)|boss)\b", 1),
    ],
    Blocker.DISPUTE: [
        (r"\b(doesn'?t|does not|don'?t|do not) match\b[^.?!\n]{0,40}\b(quoted?|agree\w*|approved|specifications?|contract|proposal|estimate)\b", 3),
        (r"\b(amount|total|price|charged?|balance)\b[^.?!\n]{0,40}\b(higher|more) than\b|\bwhat (is )?this\b[^.?!\n]{0,20}\b(balance|charge|fee) is for\b", 3),
        (r"\b(dispute|disputing|overcharged?|incorrect|not what we agreed|don'?t agree|do not agree|disagree)\b", 3),
        (r"\b(amount|total|price|rate|invoice|hours|charge)\b[^.?!\n]{0,30}\b(wrong|too high|doesn'?t match|does not match|isn'?t right|is off|higher than)\b", 3),
        (r"\b(never|didn'?t|did not|wasn'?t|haven'?t)\b[^.?!\n]{0,25}\b(deliver(ed)?|finish(ed)?|complete[d]?|agree(d)? to|order(ed)?)\b", 3),
        (r"\b(holding|withholding|not paying|won'?t (pay|be paying)|refus\w+ to pay)\b[^.?!\n]{0,30}\buntil\b", 3),
        (r"\b(billed|charged|invoiced)\b[^.?!\n]{0,40}\b(but|instead of|not)\b", 3),
        (r"\b(still )?(doesn'?t|don'?t|does not|do not|isn'?t|aren'?t) work(ing)?\b(?! (here|there|for|at|in|with)\b)|\bbroken\b", 2),
        (r"\b(not (happy|satisfied)|unhappy|quality|unfinished|we (only )?agreed)\b", 2),
    ],
    Blocker.PAYMENT_METHOD_ISSUE: [
        (r"\b(card|payment|transaction|transfer)\b[^.?!\n]{0,25}\b(declined|rejected|bounced|failed|didn'?t go through|won'?t go through|not going through)\b", 3),
        (r"\b(payment link|pay link|checkout|portal|payment page|pay(ment)? button|website|card)\b[^.?!\n]{0,30}\b(isn'?t|is not|not|won'?t|doesn'?t|down|broken|expired|error|stuck|locked)\b", 3),
        (r"\b(can'?t|cannot|unable to|couldn'?t|trouble|problems?)\b[^.?!\n]{0,30}\b(portal|payment link|payment page|checkout|log ?in|pay online)\b", 3),
        (r"\b(another|different|other|alternative) (way to pay|payment (method|option)|card)\b", 2),
    ],
    Blocker.CASH_FLOW: [
        (r"\b(paused|frozen|freez\w+|on hold|cut back)\b[^.?!\n]{0,20}\b(spending|budgets?)\b|\bspending (freeze|is (paused|frozen|on hold))\b", 3),
        (r"\b(client|customer)s?\b[^.?!\n]{0,15}\b(hasn'?t|haven'?t|has not|have not|still owes?)\b[^.?!\n]{0,10}\b(paid|us)\b", 3),
        (r"\b(money|cash|budget)\b[^.?!\n]{0,20}\btight\b", 3),
        (r"\b(cash ?flow|payment plan|instal?lments?|can'?t afford|short on (cash|funds)|tight (month|quarter|budget)|insufficient funds)\b", 3),
        (r"\b(split|spread|partial(ly)?|part)\b[^.?!\n]{0,30}\b(pay|payments?)\b", 3),
        (r"\b(can'?t|cannot|unable to|not able to)\b[^.?!\n]{0,20}\bpay\b", 2),
        (r"\b(money|things|cash|budget)\b[^.?!\n]{0,20}\b(tight|slow|difficult)\b|\b(more time|extension|slow (month|quarter|season))\b", 2),
        (r"\bwaiting (on|for) (an? |our |my |one of our )?(\w+ )?(client|customer)s?\b[^.?!\n]{0,20}\bpay\b", 3),
    ],
    Blocker.PAYMENT_SCHEDULED: [
        (r"\b(scheduled|queued|lined up)\b", 3),
        (r"\b(will|we'?ll|i'?ll|going to|should)\b[^.?!\n]{0,25}\b(pay|be paid|send (the |a )?(payment|money|funds)|transfer|go out|be processed|process (it|this|the payment))\b", 3),
        (r"\b(next|upcoming|this)\b[^.?!\n]{0,20}\b(payment|pay|check|cheque|ap) run\b", 3),
        (r"\b(payment|check|cheque|ap) run\b", 2),
        (r"\b(will|we'?ll|i'?ll)\b[^.?!\n]{0,25}\b(get|have) (this|it|that|you)\b[^.?!\n]{0,15}\bpaid\b", 3),
        (r"\bpayment (is )?(coming|on its way|going out|goes out|leaves)\b", 3),
    ],
    Blocker.ALREADY_PAID: [
        (r"\b(transfer|payment|check|cheque|wire)(('s| has| have) been sent| is in the (mail|post))\b", 3),
        (r"\b(already|we|i|was|been|have)\b[^.?!\n]{0,15}\b(paid|settled)\b", 3),
        (r"\b(payment|transfer|wire|check|cheque|funds)\b[^.?!\n]{0,15}\b(was|were|has been|went|cleared)\b[^.?!\n]{0,15}\b(sent|made|mailed|out|processed|completed|cleared)\b", 3),
        (r"\b(payment|transfer|wire|check|cheque|funds)\b[^.?!\n]{0,10}\bcleared\b", 3),
        (r"\b(sent|made|mailed|wired|transferred)\b[^.?!\n]{0,15}\b(payment|the money|check|cheque|funds|transfer)\b", 3),
    ],
}

# "We haven't paid yet" and "will be paid Friday" must not read as already paid.
NOT_PAID_YET = re.compile(
    r"\b(haven'?t|hasn'?t|have not|has not|not|never|will|to|can|once|when|until|gets?|getting|be)\b"
    r"[^.?!\n]{0,20}\b(paid|settled|sent|made|mailed|wired|transferred)\b", re.I)


def classify_with_rules(text: str, today: date) -> Classification:
    text = text.replace("’", "'")
    scores: dict[Blocker, int] = {}
    evidence: dict[Blocker, list[str]] = {}
    for blocker, patterns in PATTERNS.items():
        source = NOT_PAID_YET.sub(" ", text) if blocker is Blocker.ALREADY_PAID else text
        for pattern, weight in patterns:
            if m := re.search(pattern, source, re.I):
                scores[blocker] = scores.get(blocker, 0) + weight
                evidence.setdefault(blocker, []).append(m[0].strip())
    details = extract_details(text, today)
    if not scores:
        return Classification(blocker=Blocker.UNCLEAR, confidence=0.3, source="rules", details=details)

    # Reasons stated outright follow the shared priority order. Hints only count when there are none.
    order = list(Blocker)
    stated = [b for b in scores if scores[b] >= 3]
    best = min(stated, key=order.index) if stated else min(scores, key=lambda b: (-scores[b], order.index(b)))
    confidence = {1: 0.4, 2: 0.65}.get(scores[best], 0.85)
    if any(b is not best and scores[b] >= scores[best] - 1 for b in scores):
        confidence -= 0.3  # another reason fits about as well, so ask a person to check
    if best is Blocker.ALREADY_PAID:
        details.promised_date = None  # the date is when they paid, not a promise
    return Classification(blocker=best, confidence=round(confidence, 2), source="rules",
                          evidence=evidence[best], details=details)


def _parse_model_answer(answer) -> tuple[Blocker, float | None, dict]:
    if isinstance(answer, str):
        cleaned = re.sub(r"^```(?:json)?|```$", "", answer.strip()).strip()
        try:
            answer = json.loads(cleaned)
        except json.JSONDecodeError:
            answer = cleaned  # a classifier may answer with the bare label
    if isinstance(answer, str):
        answer = {"label": answer}
    if not isinstance(answer, dict):
        raise ValueError("model answer is not a label or an object")
    label = str(answer.get("label") or answer.get("blocker") or "").strip(" \n.`\"'").lower().replace(" ", "_").replace("-", "_")
    confidence = answer.get("confidence")
    if confidence is not None:
        confidence = min(1.0, max(0.0, float(confidence)))
    details = answer.get("details")
    return Blocker(label), confidence, details if isinstance(details, dict) else {}


def _ask_model(text: str) -> tuple[Blocker, float | None, dict]:
    headers = {"Authorization": f"Bearer {config.ai_api_key()}"} if config.ai_api_key() else {}
    if config.ai_provider() == "openai":
        payload = {
            "model": config.ai_model(),
            "temperature": 0,
            "reasoning_effort": "none",
            "max_tokens": 300,
            "messages": [{"role": "user", "content": PROMPT.replace("{reply}", text)}],
        }
    else:
        payload = {"text": text}
    response = httpx.post(config.ai_api_url(), json=payload, headers=headers, timeout=config.ai_timeout())
    response.raise_for_status()
    answer = response.json()
    if config.ai_provider() == "openai":
        answer = answer["choices"][0]["message"]["content"]
    return _parse_model_answer(answer)


def classify(text: str, today: date) -> Classification:
    rules = classify_with_rules(text, today)
    if not config.ai_api_url():
        rules.fallback_reason = "No AI model is configured."
        return rules
    try:
        blocker, confidence, raw_details = _model_calls.submit(_ask_model, text).result(timeout=config.ai_timeout())
        # The model's details win where it gives them. Patterns fill in the rest.
        known = {k: v for k, v in raw_details.items() if k in Details.model_fields and v not in (None, "", [])}
        details = Details.model_validate(rules.details.model_dump() | known)
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, KeyError, IndexError, TypeError, TimeoutError) as error:
        log.warning("AI model unavailable, using the rule matcher: %s", type(error).__name__)
        rules.fallback_reason = f"The AI model did not give a usable answer ({type(error).__name__})."
        return rules
    return Classification(
        blocker=blocker, confidence=confidence, source="model", details=details,
        evidence=rules.evidence if rules.blocker == blocker else [],
        model_disagrees_with_rules=rules.blocker != blocker and rules.confidence >= 0.6,
    )
