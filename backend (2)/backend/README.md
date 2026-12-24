# Backend: Invoice Blocker Follow-Up API

FastAPI and SQLite. It keeps three jobs apart:

1. `app/classifier.py` labels the client's reply. It uses the hosted AI model, or keyword rules if the model is missing or fails.
2. `app/policy.py` picks the next step, recipient, tone and wait time with plain if-then rules. No AI is involved, and each decision names its rule.
3. `app/drafts.py` writes an email the user edits and approves.

## Run it

```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload
```

Open http://localhost:8000/docs to try every endpoint. Run the tests with `python -m pytest`.
Settings are environment variables, listed in `.env.example`. All are optional.

## Frontend guide

Set `VITE_API_URL` to the backend address with no path, such as `http://localhost:8000`.

| Screen or button | Call |
| --- | --- |
| KPI cards, aging and blocker totals | `GET /api/dashboard` |
| Invoice table | `GET /api/invoices?state=&blocker=&search=&min_days_overdue=&overdue_only=&sort=&order=` (leave out filters you don't use) |
| Blocker names for menus | `GET /api/blockers` |
| Invoice page, with open draft and history | `GET /api/invoices/{id}` |
| Paste a client reply | `POST /api/invoices/{id}/analyze-reply` with `{"reply_text": "..."}` |
| No reply yet, write a reminder | `POST /api/invoices/{id}/draft-reminder` |
| User picks a different blocker | `PATCH /api/analyses/{id}` with `{"blocker": "dispute"}` |
| Edit the draft | `PATCH /api/drafts/{id}` with any of `recipient_name`, `recipient_email`, `subject`, `body` |
| Approve the draft | `POST /api/drafts/{id}/approve` |
| Discard the draft | `POST /api/drafts/{id}/discard` |
| Mark as paid | `POST /api/invoices/{id}/mark-paid` |
| Add an invoice | `POST /api/invoices` |
| History only | `GET /api/invoices/{id}/history` (oldest first) |
| Sample replies for the demo | `GET /api/demo/sample-replies` |
| Reset Demo Data | `POST /api/demo/reset` |

`analyze-reply`, `draft-reminder` and the blocker correction all return `{invoice, analysis, decision, draft}`.
From `decision`, show `action_label`, `explanation`, `recipient`, `tone`, `follow_up_on`, `review_reasons` and `prep_steps`.

- `follow_up_state` is `not_due`, `needs_action`, `waiting` or `paid`.
- `tone` is `friendly`, `neutral`, `empathetic` or `firm`.
- Errors return `{"detail": ...}`: 404 for not found, 409 for a paid invoice or a closed draft, 422 for bad input. For 422, `detail` can be a list.

## AI guide

The model must return one of these labels:

`dispute`, `missing_po`, `missing_document`, `wrong_contact`, `pending_approval`, `payment_method_issue`, `cash_flow`, `already_paid`, `payment_scheduled`, `unclear`

They are in the priority order from `ai/labels.md`. If a reply gives two reasons, the first one in this list wins. The keyword rules follow the same order.
If that file changes, update `Blocker` in `app/schemas.py` to match.

Set the environment variable `ADAPTION_API_KEY` and the backend uses the model from `ai/backend-handoff.md`: `qwen4-35b-a3b`, hosted by Adaption. Nothing else is needed.
To try it on your computer, set the key in the same terminal before you start the backend. Keep the key out of GitHub.

| Terminal | Command |
| --- | --- |
| Windows Command Prompt | `set ADAPTION_API_KEY=your-key` |
| Windows PowerShell | `$env:ADAPTION_API_KEY="your-key"` |
| Mac or Linux | `export ADAPTION_API_KEY=your-key` |

`GET /api/health` then shows `"classifier": "model"`, which means a key is set. To check that the model really answers, send `{"reply_text": "..."}` to `POST /api/classify` and look for `"source": "model"`. Nothing is saved.

The text sent to the model is `app/prompt.txt`, a copy of `ai/prompt.txt`. If that file changes, copy it here again. A test fails when the two differ.
To use a different model, set `AI_API_URL` and the other `AI_` settings in `.env.example`.

If the model fails, takes too long or returns another label, the keyword rules answer and `fallback_reason` says why.

The keyword rules are a safety net, not a strong classifier. When they miss, they usually answer `unclear`, which asks the user to pick.

## Policy rules

| Rule | When | Next step | Wait |
| --- | --- | --- | --- |
| PO-1 | Client gave a PO number | Reissue the invoice with it | 5 days |
| PO-2 | PO needed and on file, and the client did not say it is wrong | Resend quoting it | 5 days |
| PO-3 | PO needed, and none on file or the one on file is wrong | Ask for it | 3 days |
| DOC-1 | Document missing | Send it | 3 days |
| CON-1 | Client gave a new contact | Send to them, after review | 4 days |
| CON-2 | Wrong contact, accounts payable on file | Send to accounts payable | 4 days |
| CON-3 | Wrong contact, nobody else known | Ask who handles payment | 3 days |
| APP-1 | Waiting for approval | Ask for a date | 5 days |
| APP-2 | Same, 45+ days overdue or 3+ reminders | Escalate, firm tone | 3 days |
| DIS-1 | Dispute | Pause reminders and resolve, after review | 2 days |
| METH-1 | Card, payment link or portal not working | Offer another way to pay | 3 days |
| CASH-1 | Cannot pay, $5,000 or more | Offer 3 payments, after review | 4 days |
| CASH-2 | Cannot pay, under $5,000 | Offer 2 payments, after review | 4 days |
| PAY-1 | Payment date promised | Confirm and wait | 2 days after that date |
| PAY-2 | Payment coming, no date | Ask for the date | 3 days |
| PAID-1 | Says paid, gave a reference | Trace it | 2 days |
| PAID-2 | Says paid, no reference | Ask for one | 2 days |
| UNC-1 | Reason unclear | Ask what is wrong, after review | 3 days |
| REM-1 | No reply, no reminders yet | Friendly reminder | 7 days |
| REM-2 | No reply after 1 or 2 reminders | Second reminder | 5 days |
| REM-3 | No reply, 45+ days overdue or 3+ reminders | Escalate, firm tone | 5 days |

A follow-up that lands on a weekend moves to Monday. A label under 60% confidence, or one where the model and keyword rules disagree, is flagged for review.

## Deploy on Render

Create a Web Service from the repository with these settings:

| Setting | Value |
| --- | --- |
| Root directory | `backend` (or `invoice-tracker/backend` if the project sits in a subfolder) |
| Build command | `pip install -r requirements.txt` |
| Start command | `uvicorn app.main:app --host 0.0.0.0 --port $PORT` |
| Health check path | `/api/health` |
| Environment | `PYTHON_VERSION` = `3.13.5`, and `ADAPTION_API_KEY` = the key from your AI teammate |

On the free plan the service sleeps after 15 minutes without traffic, takes about a minute to wake, and [loses its SQLite file](https://render.com/docs/free) each time.
The app reloads the demo data when it starts empty, so the demo still works, but changes are gone. Open `/api/health` a few minutes before presenting.

## Limits of this version

- Approving a draft records it as sent. No email leaves the app.
- There is no login, so anyone with the address can read, change or reset the data. Use demo data only.
- Amounts are in US dollars.
