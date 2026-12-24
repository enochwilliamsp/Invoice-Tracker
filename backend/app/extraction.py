"""Pull dates, PO numbers, contacts and amounts out of a client reply with plain patterns."""
import calendar
import re
from datetime import date, timedelta

from .schemas import Details

MONTHS = {name.lower(): i for i, name in enumerate(calendar.month_name) if name}
MONTHS |= {name.lower(): i for i, name in enumerate(calendar.month_abbr) if name}
MONTHS["sept"] = 9
WEEKDAYS = {name.lower(): i for i, name in enumerate(calendar.day_name)}

_MONTH = r"(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\.?"
_EMAIL = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"

_NAME = r"([A-Z][\w'’-]+(?:\s+[A-Z][\w'’-]+)?)"
_NAMED_CONTACT = (
    rf"\b(?i:email|contact|ask|message|call|try|speak (?:to|with)|talk to|reach out to|(?:forward|send) (?:this|it|that) to)\s+{_NAME}",
    rf"\b{_NAME}\s+(?:now\s+)?(?:looks after|handles|takes care of|deals with|is responsible for)\b",
)
_NOT_A_NAME = {"i", "we", "he", "she", "they", "it", "this", "that", "who", "someone", "nobody", "our", "my", "your", "the", "me", "us",
               "them", "him", "her", "accounts", "accounting", "finance", "billing", "payables", "procurement", "ap", "hr", "head", "please"}

FAILED_METHODS = {
    "card": r"\bcard\b",
    "payment link": r"\b(payment|pay|checkout)? ?link\b",
    "payment portal": r"\b(portal|checkout|payment page)\b",
    "transfer": r"\b(transfer|wire)\b",
}

DOCUMENTS = {
    "corrected invoice": r"\bre-?issue\b|\b(corrected|revised|updated|amended) (copy|invoice|version)\b|\b(old|wrong|previous) (company|business|entity) name\b"
                         r"|\btax (listed|shown|itemi[sz]ed|broken out)\b",
    "tax form": r"\btax form\b",
    "W-9 form": r"\bw-?9\b",
    "tax invoice": r"\btax invoice\b",
    "timesheet": r"\btime ?sheets?\b",
    "receipt": r"\breceipts?\b",
    "signed contract": r"\b(signed )?(contract|agreement)\b",
    "bank details": r"\b(bank|wire|ach) (details|information|info|instructions)\b",
    "statement of account": r"\bstatement of account\b",
    "proof of delivery": r"\b(proof of delivery|delivery note)\b",
    "copy of the invoice": r"\b(copy|pdf) of (the|your|this) invoice\b|\b(re-?send|send (me|us|over)?\s*(the|your|that)) invoice\b"
                           r"|\b(never|didn'?t|haven'?t|did not|have not) (got|get|receive|received|seen|see) (the |this |your |that |an )?invoice\b",
}


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _nearest_year(month: int, day: int, today: date) -> date | None:
    """Pick the year for a date written without one: a December reply saying "January 5" means next year."""
    options = [d for y in (today.year - 1, today.year, today.year + 1) if (d := _safe_date(y, month, day))]
    return min(options, key=lambda d: abs((d - today).days), default=None)


def find_date(text: str, today: date) -> date | None:
    t = text.lower()
    if m := re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", t):
        return _safe_date(int(m[1]), int(m[2]), int(m[3]))
    for pattern, month_group, day_group in (
        (rf"\b{_MONTH}\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s*(\d{{4}}))?", 1, 2),
        (rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH}(?![a-z])(?:,?\s*(\d{{4}}))?", 2, 1),
    ):
        if m := re.search(pattern, t):
            month, day = MONTHS[m[month_group]], int(m[day_group])
            return _safe_date(int(m[3]), month, day) if m[3] else _nearest_year(month, day, today)
    if re.search(r"\btomorrow\b", t):
        return today + timedelta(days=1)
    if m := re.search(r"\b(?:in|within)\s+(?:the next\s+)?(\d{1,2})\s+(day|week)s?\b", t):
        return today + timedelta(days=int(m[1]) * (7 if m[2] == "week" else 1))
    if m := re.search(r"\b(next\s+)?(" + "|".join(WEEKDAYS) + r")\b", t):
        target = WEEKDAYS[m[2]]
        if m[1]:  # "next Friday" is read as the Friday of the following week
            return today + timedelta(days=7 - today.weekday() + target)
        return today + timedelta(days=(target - today.weekday()) % 7 or 7)
    if re.search(r"\bend of (the |this )?month\b", t):
        return today.replace(day=calendar.monthrange(today.year, today.month)[1])
    if re.search(r"\bend of (the |this )?week\b|\bthis week\b", t):
        return today + timedelta(days=(4 - today.weekday()) % 7)
    if re.search(r"\bnext week\b", t):
        return today + timedelta(days=7 - today.weekday() + 4)
    return None


def extract_details(text: str, today: date) -> Details:
    details = Details()

    # A date in the past is when something happened, not a promise to pay.
    found = find_date(text, today)
    if found and found >= today:
        details.promised_date = found

    if m := re.search(r"\b(PO-\d[\w-]*)", text, re.I) or re.search(r"\b(?:PO|P\.O\.|purchase order)\s*(?:number|no\.?|#)?\s*(?:is|:|#)?\s*#?\s*([A-Z]{0,5}-?\d[\w-]*)", text, re.I):
        details.po_number = m[1]

    details.po_is_wrong = bool(re.search(
        r"\b(wrong|incorrect|old|outdated)\s+(PO|purchase order)\b"
        r"|\b(PO|purchase order)\b[^.?!\n]{0,30}\b(is|was|looks|seems) (wrong|incorrect|outdated|not right)\b", text, re.I))

    if m := re.search(_EMAIL, text):
        details.contact_email = m[0]
        before = text[: m.start()]
        # "Contact Priya Shah at priya@..." or "Priya Shah (priya@...)"
        if n := re.search(r"([A-Z][\w'’-]+(?:\s+[A-Z][\w'’-]+)?)\s*(?:,?\s*(?:at|on|via)\s*|[(<:,]\s*)$", before):
            name = re.sub(r"^(Contact|Email|Please|Ask|Try|Message|Reach|To|Cc|CC|Forward|Send)\s+", "", n[1])
            if name.lower() not in {"contact", "email", "please", "me", "us", "them", "accounts"}:
                details.contact_name = name

    if not details.contact_name:
        # "Email Ama in accounts" or "Janet Hill looks after billing now"
        names = [m[1] for pattern in _NAMED_CONTACT for m in re.finditer(pattern, text)]
        details.contact_name = next((n for n in names if n.split()[0].lower() not in _NOT_A_NAME), None)

    details.failed_method = next((name for name, p in FAILED_METHODS.items() if re.search(p, text, re.I)), None)

    details.requested_documents = [name for name, p in DOCUMENTS.items() if re.search(p, text, re.I)]

    # With several amounts we can't tell which one the client agrees with, so leave it to the user.
    amounts = {float(a.replace(",", "")) for a in re.findall(r"\$\s?(\d[\d,]*(?:\.\d{1,2})?)", text)}
    if len(amounts) == 1:
        details.disputed_amount = amounts.pop()

    if m := re.search(r"\b(?:ref(?:erence)?|transaction|confirmation|trace|check|cheque)\s*(?:number|no\.?|id|#)?\s*(?:is|:|#)?\s*#?\s*([A-Z]*-?\d[\w-]{2,})", text, re.I):
        details.payment_reference = m[1]
    return details
