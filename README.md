<p align="center"><img src="frontend/src/logo.png" alt="Ledgerly logo" width="96"></p>

# Ledgerly

**Find out why an invoice is stuck, then send the right follow-up.**

Ledgerly helps freelancers and small businesses get paid. You paste in a client's reply about an overdue invoice. Ledgerly works out why payment is stuck, picks the next step, and writes an email for you to check and approve.

**[Try the live app](https://invoice-tracker-bus.vercel.app/)** · **[Watch the demo video](https://www.youtube.com/watch?v=UnGiNrmN8Cw)** · [API docs](https://invoice-tracker-v1t8.onrender.com/docs)

Built for ForgeHacks Winter 2026. No login is needed. If the app has been idle, the first load can take about a minute while the free server wakes up.

## The problem

Most invoice tools send the same reminder to everyone: "Your invoice is overdue." But clients pay late for different reasons. One needs a purchase order number. Another disagrees with the amount. Another is short of cash this month.

The same reminder does not fix any of these. It wastes time, and it can annoy a client who is waiting on you.

## What Ledgerly does

1. **Shows what is overdue.** The dashboard has the total owed, how late it is, and why invoices are stuck.
2. **Reads the client's reply.** AI sorts it into one of 10 reasons, such as a missing document, a dispute or a cash flow problem.
3. **Picks the next step.** Fixed rules choose what to do, who to write to, the tone, and how long to wait.
4. **Writes a draft.** You can change the reason, edit the email, and approve it. Nothing is approved without you.
5. **Keeps a history.** Every reply, decision and email is saved in order for each invoice.

### An example

> "Honestly it's been a really slow quarter and cash flow is tight. Is there any way we could split this into smaller payments?"

For this reply about a $5,400 invoice, Ledgerly gives:

| | |
|---|---|
| **Reason** | Cash flow |
| **Next step** | Offer to split payment into 3 parts of $1,800 |
| **Tone** | Empathetic |
| **Wait** | 4 days, then follow up |
| **Check first** | This offers new payment terms, so confirm you are happy with them |

## Try it in one minute

1. Open the [live app](https://invoice-tracker-bus.vercel.app/) and pick **Atlas Fitness Studio**.
2. Click **Use a sample reply**, then **Analyse blocker & generate draft**.
3. Look at the reason, the next step and the email. Change anything you like.
4. Click **Send email**, then **Approve & send**. This is a demo, so no real email goes out.
5. Click **Reset demo data** to start again.

All clients and invoices in the app are made up.

## How it works

We kept three jobs apart, so the AI never decides what happens to your money or your client.

```mermaid
flowchart TD
    U["User pastes a client reply"] --> F["Frontend<br/>React on Vercel"]
    F --> B["Backend<br/>FastAPI on Render"]
    B --> C["1. Find the reason<br/>AI model: qwen4-35b-a3b on Adaption"]
    C -->|"model fails, or takes over 8 seconds"| K["Backup<br/>keyword rules"]
    C --> P["2. Choose the next step<br/>21 fixed rules, no AI"]
    K --> P
    P --> D["3. Write the draft<br/>fixed templates, no AI"]
    D --> H["User checks, edits and approves"]
    H --> S[("SQLite<br/>invoices, drafts, history")]
```

| Job | How it is done | Why |
|---|---|---|
| Find the reason | AI model, with keyword rules as a backup | People word things in many ways, and AI handles that well |
| Choose the next step | 21 plain if-then rules | The same facts always give the same decision, and each decision explains itself |
| Write the draft | Templates filled with facts from the invoice and the reply | The draft can't make up an amount, a date or a promise |

Simple text patterns also pull out details such as dates, PO numbers, amounts and new contacts.

Some drafts come with a "Check first" warning. This happens for sensitive steps, such as a dispute or a payment plan, and when the AI and the keyword rules clearly disagree about the reason.

## AI and results

We wrote 1,571 labelled example replies with AI help and checked them. We also set aside 50 test replies, five for each reason, and never trained on them. All four options below were scored on those same 50.

| Option | Correct | Accuracy |
|---|---|---|
| Keyword rules (our backup) | 32 of 50 | 64% |
| **`qwen4-35b-a3b`, hosted by Adaption (used in the app)** | **47 of 50** | **94%** |
| Qwen 3.5 4B, trained by us on Adaption | 47 of 50 | 94% |
| Qwen 3.5 4B, untrained | 48 of 50 | 96% |

**What we learned:**

- **AI beats keywords here.** On the same replies, the model got 15 more right than our keyword rules.
- **Our training did not help.** The three AI models are within one reply of each other, which is too close to call. A clear prompt was already enough.
- **So we used the simpler option.** The app uses the hosted model, which we did not train. Our own trained model scored no higher and would need its own GPU server, so we kept it as an experiment.
- **The backup fails safely.** In 16 of its 18 mistakes, the keyword rules said "unclear", and the app then asks the user to pick the reason.

The test set is small, so treat these numbers as a guide. The labels, data, prompt and training setup are in [`ai/`](ai/README.md).

## Built with

| Part | Tools |
|---|---|
| Frontend | React, Vite, Tailwind CSS, hosted on Vercel |
| Backend | Python, FastAPI, SQLite, hosted on Render |
| AI | Adaption: hosted `qwen4-35b-a3b` in the app, AutoScientist for our training experiment |

## Run it on your computer

You need Python 3.13 and Node.js 20 or newer.

**1. Start the backend**

```bash
git clone https://github.com/enochwilliamsp/Invoice-Tracker.git
cd Invoice-Tracker/backend
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload
```

The API runs at http://localhost:8000 and loads the demo data by itself. You can try every endpoint at http://localhost:8000/docs.

**2. Start the frontend** in a second terminal, from the `Invoice-Tracker` folder

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173.

**3. Turn on the AI model (optional).** Without a key, the app uses the keyword rules. To use the model, set `ADAPTION_API_KEY` in the backend terminal before you start it. The commands for each system are in [`backend/README.md`](backend/README.md). Never put the key in GitHub.

**Run the tests:** in `backend`, run `python -m pytest`. There are 121 tests covering the API, the reply sorting and the rules.

## What's in this repo

| Folder | What it holds |
|---|---|
| [`frontend/`](frontend) | The website |
| [`backend/`](backend/README.md) | The API, the rules, the draft templates and the tests |
| [`ai/`](ai/README.md) | Labels, training and test data, the prompt and the results |

## Limits

- **No real emails are sent.** Approving a draft only records it as sent.
- **There is no login.** Everyone shares the same demo data, so please don't enter real client details.
- **Demo changes don't last.** The free server clears its data when it sleeps, then loads the demo again.
- **Replies are pasted in by hand.** The app is not connected to an inbox. With the AI on, the pasted reply is sent to Adaption to be sorted.
- **English and US dollars only.**

## What's next

- Send approved emails from the user's own account
- Read client replies straight from the inbox
- Add accounts, so each business has its own private data
- Test on more replies, including real ones shared with permission

## Team

| Name | Part |
|---|---|
| Kwaku Okyere Asante | Backend |
| Enoch Williams Peniel | AI |
| Chinedum Uzoho | Frontend |

[See Ledgerly on Devpost](https://devpost.com/software/ledgerly-a4cuzy)
