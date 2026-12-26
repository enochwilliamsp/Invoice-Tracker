import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api.js";
import logo from "./logo.png";

const FILTERS = {
  "All invoices": () => true,
  "Overdue": item => item.days_overdue > 0,
  "Needs action": item => item.follow_up_state === "needs_action",
  "Waiting": item => item.follow_up_state === "waiting",
  "Not due yet": item => item.follow_up_state === "not_due",
  "Paid": item => item.status === "paid"
};
const EMPTY_EMAIL = { recipient_email: "", subject: "", body: "" };

function money(value) {
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: Number.isInteger(value) ? 0 : 2 }).format(value);
}

function day(value) {
  return new Date(`${value}T00:00:00Z`).toLocaleDateString("en-US", { timeZone: "UTC", month: "short", day: "numeric", year: "numeric" });
}

function statusOf(invoice) {
  if (invoice.status === "paid") return { label: "Paid", color: "text-emerald-300" };
  if (invoice.days_overdue > 0) return { label: `Overdue · ${invoice.days_overdue}d`, color: "text-red-300" };
  return { label: "Not due yet", color: "text-amber-300" };
}

function emailFrom(invoice) {
  const draft = invoice.open_draft;
  return draft ? { recipient_email: draft.recipient_email, subject: draft.subject, body: draft.body } : EMPTY_EMAIL;
}

// The next step comes from the open draft. Once that is approved, the history still has it.
function nextStep(invoice) {
  if (invoice.open_draft) return invoice.open_draft.decision;
  const event = invoice.history.filter(item => item.type === "next_step_chosen").at(-1);
  return event && { action_label: event.title, explanation: event.detail, tone: event.data.tone, wait_days: event.data.wait_days };
}

function detectedBy({ source, confidence }) {
  if (source === "user") return "Chosen by you";
  const name = source === "model" ? "AI model" : "keyword rules";
  return `Detected by ${name}${confidence === null ? "" : `, ${Math.round(confidence * 100)}% confident`}`;
}

// One row of a dashboard tile: how much of the overdue money falls in this group.
function Bar({ label, count, amount, total }) {
  return (
    <div>
      <div className="flex justify-between gap-3 text-sm"><span>{label} <span className="muted">· {count}</span></span><span className="font-semibold">{money(amount)}</span></div>
      <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-slate-700/60"><div className="h-full rounded-full bg-gradient-to-r from-sky-600 to-teal-300" style={{ width: `${total ? amount / total * 100 : 0}%` }} /></div>
    </div>
  );
}

// Shows the email the way the client would get it, then what happens once it is sent. Demo only: nothing leaves the app.
function SendDialog({ email, sentUntil, busy, onSend, onClose }) {
  const box = useRef(null);
  useEffect(() => { if (!box.current.open) box.current.showModal(); }, []);
  return (
    <dialog ref={box} aria-labelledby="send-title" className="panel m-auto w-full max-w-xl p-5 text-slate-100 backdrop:bg-black/70" onCancel={event => { event.preventDefault(); if (!busy) onClose(); }}>
      <div className="flex items-center justify-between gap-2"><h2 id="send-title" className="text-lg font-bold">{sentUntil ? "Email sent" : "Ready to send?"}</h2><span className="rounded-full bg-amber-500/10 px-3 py-1 text-xs text-amber-200">Demo mode · no real email</span></div>
      <p className="mt-2 text-sm muted">{sentUntil ? "In a live account, this email would now be in the client's inbox." : "This is what the client would receive."}</p>
      <div className="mt-4 overflow-hidden rounded-xl bg-white text-sm text-slate-900">
        <div className="border-b border-slate-200 p-4"><div className="break-words text-base font-bold">{email.subject}</div><div className="mt-1 break-words text-slate-600">To: {email.recipient_email}</div></div>
        <div className="max-h-[40vh] overflow-y-auto whitespace-pre-wrap break-words p-4">{email.body}</div>
      </div>
      {sentUntil && <div className="mt-4 rounded-lg border border-slate-700 bg-[#0b1423] p-3 text-sm"><div className="font-semibold">What happens next</div><ul className="mt-1 list-disc pl-5"><li>The email is saved in the follow-up history.</li><li>The invoice waits for a reply until {day(sentUntil)}.</li><li>If nothing comes back by then, it returns to Needs action.</li></ul></div>}
      <div className="mt-4 flex flex-wrap gap-2">
        {sentUntil
          ? <button className="btn btn-primary" onClick={onClose}>Done</button>
          : <><button className="btn btn-primary" disabled={busy} onClick={onSend}>{busy ? "Sending..." : "Approve & send"}</button><button className="btn btn-secondary" disabled={busy} onClick={onClose}>Keep editing</button></>}
      </div>
    </dialog>
  );
}

export default function App() {
  const [invoices, setInvoices] = useState([]);
  const [dashboard, setDashboard] = useState(null);
  const [blockers, setBlockers] = useState([]);
  const [samples, setSamples] = useState([]);
  const [selected, setSelected] = useState(null);
  const [filter, setFilter] = useState("All invoices");
  const [search, setSearch] = useState("");
  const [reply, setReply] = useState("");
  const [email, setEmail] = useState(EMPTY_EMAIL);
  const [outbox, setOutbox] = useState(null); // The email in the send window, and its follow-up date once sent
  const [notice, setNotice] = useState(null);
  const [busy, setBusy] = useState("");
  const [loadError, setLoadError] = useState("");
  const [slow, setSlow] = useState(false);
  const [introDone, setIntroDone] = useState(false); // True once the opening logo animation has played
  const working = useRef(false);

  const visibleInvoices = useMemo(() => invoices.filter(item =>
    FILTERS[filter](item) && `${item.client_name} ${item.number}`.toLowerCase().includes(search.trim().toLowerCase())
  ), [invoices, filter, search]);

  function show(invoice) {
    const draft = invoice.open_draft;
    setSelected(invoice);
    setReply(draft?.analysis_id ? invoice.latest_analysis.reply_text : "");
    setEmail(emailFrom(invoice));
  }

  // Reads everything again, so the cards, list, draft and history always match the backend.
  async function refresh(id) {
    const [totals, list] = await Promise.all([api.dashboard(), api.invoices()]);
    const next = list.find(item => item.id === id) || list[0];
    const detail = next && await api.invoice(next.id);
    setDashboard(totals);
    setInvoices(list);
    if (detail) show(detail);
  }

  async function load() {
    setLoadError("");
    setSlow(false);
    const timer = setTimeout(() => setSlow(true), 4000);
    try {
      const [names, replies] = await Promise.all([api.blockers(), api.sampleReplies(), refresh()]);
      setBlockers(names);
      setSamples(replies);
    } catch (error) {
      setLoadError(error.message);
    } finally {
      clearTimeout(timer);
    }
  }

  useEffect(() => { load(); }, []);

  // Runs one action at a time and shows its result or its error.
  async function run(name, action) {
    if (working.current) return;
    working.current = true;
    setBusy(name);
    setNotice(null);
    try {
      const message = await action();
      if (message) setNotice({ text: message });
    } catch (error) {
      setNotice({ text: error.message, error: true });
      // Not found or already closed: the data changed somewhere else, so show what is there now.
      if (error.status === 404 || error.status === 409) {
        await refresh(selected?.id).catch(() => {});
        api.sampleReplies().then(setSamples).catch(() => {});
      }
    } finally {
      working.current = false;
      setBusy("");
    }
  }

  const draft = selected?.open_draft;
  const savedEmail = selected ? emailFrom(selected) : EMPTY_EMAIL;
  const edited = Boolean(draft) && Object.keys(savedEmail).some(key => email[key] !== savedEmail[key]);

  async function saveEdits() {
    if (!edited) return;
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.recipient_email.trim())) throw new Error("Enter a valid recipient email address.");
    if (!email.subject.trim() || !email.body.trim()) throw new Error("Add an email subject and message first.");
    await api.editDraft(draft.id, { ...email, recipient_email: email.recipient_email.trim() });
  }

  const chooseInvoice = invoice => invoice.id !== selected.id && run("open", async () => {
    await saveEdits();
    show(await api.invoice(invoice.id));
  });

  const analyseReply = () => run("analyse", async () => {
    await api.analyzeReply(selected.id, reply);
    await refresh(selected.id);
    return "Blocker found and draft written. Review it before sending.";
  });

  const writeReminder = () => run("reminder", async () => {
    await api.draftReminder(selected.id);
    await refresh(selected.id);
    return "Reminder draft written. Review it before sending.";
  });

  const changeBlocker = blocker => run("blocker", async () => {
    await api.correctBlocker(selected.latest_analysis.id, blocker);
    await refresh(selected.id);
    return "Blocker changed. The next step and draft were updated.";
  });

  const saveDraft = () => run("save", async () => {
    await saveEdits();
    await refresh(selected.id);
    return "Draft saved.";
  });

  const reviewEmail = () => run("review", async () => {
    await saveEdits();
    if (edited) await refresh(selected.id);
    setOutbox({ email: { ...email, recipient_email: email.recipient_email.trim() } });
  });

  const sendEmail = () => run("send", async () => {
    try {
      const invoice = await api.approveDraft(draft.id);
      setOutbox({ ...outbox, sentUntil: invoice.next_follow_up_on });
      await refresh(selected.id);
      return `Demo: email to ${outbox.email.recipient_email} marked as sent. Next follow-up: ${day(invoice.next_follow_up_on)}.`;
    } catch (error) {
      setOutbox(null);
      throw error;
    }
  });

  const markPaid = () => {
    if (!window.confirm(`Mark ${selected.number} as paid?`)) return;
    run("paid", async () => {
      await api.markPaid(selected.id);
      await refresh(selected.id);
      return `${selected.number} marked as paid.`;
    });
  };

  const resetDemo = () => run("reset", async () => {
    await api.resetDemo();
    await refresh();
    setSamples(await api.sampleReplies());
    return "Demo data reset.";
  });

  function fillSample() {
    const options = samples.filter(item => item.invoice_id === selected.id).map(item => item.reply_text);
    setReply(options[(options.indexOf(reply) + 1) % options.length]);
  }

  if (!selected || !introDone) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center bg-[#0b1220] p-5 text-slate-100">
        <div className="intro" onAnimationEnd={event => event.animationName === "intro-open" && setIntroDone(true)}>
          <img src={logo} alt="" className="intro-logo h-20 w-20 sm:h-24 sm:w-24" />
          <div className="intro-word brand text-5xl sm:text-6xl">Ledgerly</div>
        </div>
        <div className="mt-6 min-h-28 max-w-md text-center" role="status">
          {loadError
            ? <><p className="text-sm text-amber-200">{loadError}</p><button className="btn btn-primary mt-4" onClick={load}>Try again</button></>
            : introDone && <p className="text-sm muted">{slow ? "Still loading. The backend may be waking up, which can take about a minute." : "Loading invoices..."}</p>}
        </div>
      </div>
    );
  }

  const paid = selected.status === "paid";
  const step = nextStep(selected);
  const analysis = selected.latest_analysis;
  const canCorrect = Boolean(analysis) && draft?.analysis_id === analysis.id;
  const blockerName = value => blockers.find(item => item.value === value)?.label || value;
  const hasSample = samples.some(item => item.invoice_id === selected.id);

  return (
    <div className="page-in min-h-screen bg-[#0b1220] text-slate-100">
      <div className="flex min-h-screen">
        <aside className="hidden w-64 shrink-0 border-r border-slate-800 bg-[#0e1828] p-6 md:block">
          <div className="mb-10 flex items-center gap-3"><img src={logo} alt="" className="h-11 w-11" /><div><div className="brand text-xl">Ledgerly</div><div className="text-xs muted">Invoice follow-up</div></div></div>
          <div className="mb-3 text-xs font-bold uppercase tracking-widest muted">Workspace</div>
          <div className="rounded-xl bg-teal-400/10 px-4 py-3 font-semibold text-teal-300">▦ &nbsp; Overview</div>
          <div className="mt-8 text-xs muted">Keep cash flow moving with thoughtful, timely follow-ups.</div>
          <div className="mt-8 rounded-xl border border-slate-700 p-4"><div className="text-sm font-semibold">Demo workspace</div><p className="mt-1 text-xs muted">Sample records only. No real clients or payments.</p></div>
        </aside>

        <main className="min-w-0 flex-1 p-5 md:p-8">
          <header className="mb-8 flex flex-wrap items-center justify-between gap-4">
            <div><div className="mb-5 flex items-center gap-3 md:hidden"><img src={logo} alt="" className="h-10 w-10" /><div className="brand text-xl">Ledgerly</div></div><div className="text-sm muted">Workspace / Overview</div><h1 className="mt-1 text-3xl font-bold">Invoice dashboard</h1><p className="mt-1 muted">Track overdue invoices and manage client follow-ups.</p></div>
            <button className="btn btn-secondary" disabled={Boolean(busy)} onClick={resetDemo}>↻ Reset demo data</button>
          </header>

          <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
            <section className="panel hero p-6">
              <div className="text-sm muted">Total overdue</div>
              <div className="mt-1 text-4xl font-bold sm:text-5xl">{money(dashboard.total_overdue_amount)}</div>
              <h2 className="mt-6 text-sm font-bold">How late it is</h2>
              <div className="mt-3 space-y-3">{dashboard.aging.map(item => <Bar key={item.label} {...item} total={dashboard.total_overdue_amount} />)}</div>
            </section>

            <section className="grid grid-cols-2 gap-4 sm:grid-cols-3">
              <div className="panel p-5"><div className="text-sm muted">Overdue invoices</div><div className="mt-2 text-3xl font-bold">{dashboard.overdue_count}</div><div className="mt-2 text-xs muted">{dashboard.needs_action_count} need action · {dashboard.waiting_count} waiting</div></div>
              <div className="panel p-5"><div className="text-sm muted">Average days late</div><div className="mt-2 text-3xl font-bold">{Math.round(dashboard.average_days_overdue)}</div><div className="mt-2 text-xs muted">For overdue invoices</div></div>
              <div className="panel col-span-2 p-5 sm:col-span-1"><div className="text-sm muted">Paid</div><div className="mt-2 text-3xl font-bold">{money(dashboard.paid_amount)}</div><div className="mt-2 text-xs muted">{dashboard.paid_count} {dashboard.paid_count === 1 ? "invoice" : "invoices"}</div></div>
              <div className="panel col-span-2 p-5 sm:col-span-3"><h2 className="text-sm font-bold">Why invoices are stuck</h2><div className="mt-3 grid gap-x-6 gap-y-3 sm:grid-cols-2">{dashboard.by_blocker.map(item => <Bar key={item.label} {...item} total={dashboard.total_overdue_amount} />)}</div></div>
            </section>

            <section className="panel relative overflow-hidden xl:min-h-[36rem]"><div className="flex flex-col xl:absolute xl:inset-0">
              <div className="border-b border-slate-700 p-5"><h2 className="text-lg font-bold">Invoices</h2><div className="mt-4 flex flex-wrap gap-2"><input className="field min-w-0 flex-1" placeholder="Search client or invoice..." value={search} onChange={e => setSearch(e.target.value)} /><select className="field w-auto" value={filter} onChange={e => setFilter(e.target.value)}>{Object.keys(FILTERS).map(name => <option key={name}>{name}</option>)}</select></div></div>
              <div className="divide-y divide-slate-800 xl:min-h-0 xl:flex-1 xl:overflow-y-auto">
                {visibleInvoices.map(invoice => <button key={invoice.id} disabled={Boolean(busy)} onClick={() => chooseInvoice(invoice)} className={`w-full p-5 text-left transition hover:bg-slate-800/60 ${selected.id === invoice.id ? "bg-teal-400/5 border-l-2 border-teal-400" : ""}`}>
                  <div className="flex items-start justify-between gap-3"><div><div className="font-semibold">{invoice.client_name}</div><div className="mt-1 text-xs muted">{invoice.number} · Due {day(invoice.due_date)}</div>{invoice.current_blocker && <div className="mt-1 text-xs text-slate-300">{blockerName(invoice.current_blocker)}</div>}</div><div className="text-right"><div className="font-bold">{money(invoice.amount)}</div><div className={`mt-1 text-xs ${statusOf(invoice).color}`}>{statusOf(invoice).label}</div>{invoice.follow_up_state === "waiting" && <div className="mt-1 text-xs muted">Waiting until {day(invoice.next_follow_up_on)}</div>}</div></div>
                </button>)}
                {visibleInvoices.length === 0 && <div className="p-6 text-sm muted">No invoices match your search.</div>}
              </div>
            </div></section>

            <section className="grid grid-cols-2 gap-4 sm:grid-cols-3">
              <div className="panel col-span-2 p-5 sm:col-span-3">
                <div className="flex flex-wrap items-center justify-between gap-2"><div><div className="text-xs uppercase tracking-widest muted">Selected invoice</div><h2 className="mt-1 text-xl font-bold">{selected.client_name}</h2><div className="text-sm muted">{selected.number} · {money(selected.amount)}</div></div><div className="flex items-center gap-2"><span className={`rounded-full bg-slate-500/10 px-3 py-1 text-xs ${statusOf(selected).color}`}>{statusOf(selected).label}</span>{!paid && <button className="btn btn-secondary text-xs" disabled={Boolean(busy)} onClick={markPaid}>Mark as paid</button>}</div></div>
                <label htmlFor="reply" className="mt-5 mb-2 block text-sm font-semibold">Client reply</label>
                <textarea id="reply" className="field min-h-24 resize-y" value={reply} disabled={paid || Boolean(busy)} onChange={e => setReply(e.target.value)} placeholder={paid ? "This invoice is paid." : "Paste the client's reply here..."} />
                {!paid && <div className="mt-3 flex flex-wrap gap-2">
                  <button className="btn btn-primary" disabled={Boolean(busy) || !reply.trim()} onClick={analyseReply}>{busy === "analyse" ? "Analysing..." : "Analyse blocker & generate draft"}</button>
                  <button className="btn btn-secondary" disabled={Boolean(busy)} onClick={writeReminder}>No reply? Write a reminder</button>
                  {hasSample && <button className="btn btn-secondary" disabled={Boolean(busy)} onClick={fillSample}>Use a sample reply</button>}
                </div>}
              </div>
              <div className="panel col-span-2 p-5"><label htmlFor="blocker" className="text-xs muted">Detected blocker</label>
                {canCorrect
                  ? <><select id="blocker" className="field mt-1 font-semibold" value={analysis.classification.blocker} disabled={Boolean(busy)} onChange={e => changeBlocker(e.target.value)}>{blockers.map(item => <option key={item.value} value={item.value}>{item.label}</option>)}</select><div className="mt-2 text-xs muted">{detectedBy(analysis.classification)}. Wrong? Pick another.</div></>
                  : <div className="mt-1 font-semibold">{selected.current_blocker ? blockerName(selected.current_blocker) : "No client reply yet"}</div>}
              </div>
              <div className="panel p-5"><div className="text-xs muted">Suggested tone</div><div className="mt-1 font-semibold capitalize">{step?.tone || "–"}</div></div>
              <div className="panel p-5"><div className="text-xs muted">Wait window</div><div className="mt-1 font-semibold">{step ? `${step.wait_days} ${step.wait_days === 1 ? "day" : "days"}` : "–"}</div>{(step?.follow_up_on || selected.follow_up_state === "waiting") && <div className="mt-2 text-xs muted">Follow up on {day(step?.follow_up_on || selected.next_follow_up_on)}</div>}</div>
              <div className="panel col-span-2 p-5"><div className="text-xs muted">Recommended next step</div><div className="mt-1 font-semibold">{step?.action_label || "Not chosen yet"}</div>{step && <div className="mt-2 text-xs muted">{step.explanation}</div>}</div>
            </section>

            <section className="panel p-5 xl:order-last">
              <div className="flex items-center justify-between gap-2"><h2 className="text-lg font-bold">Email reminder</h2><span className="text-xs muted">Review before sending</span></div>
              {draft ? <>
                {draft.decision.review_reasons.length > 0 && <div className="mt-4 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-sm text-amber-200"><div className="font-semibold">Check first</div><ul className="mt-1 list-disc pl-5">{draft.decision.review_reasons.map(text => <li key={text}>{text}</li>)}</ul></div>}
                {draft.decision.prep_steps.length > 0 && <div className="mt-4 rounded-lg border border-slate-700 bg-[#0b1423] p-3 text-sm"><div className="font-semibold">Before you send it</div><ul className="mt-1 list-disc pl-5">{draft.decision.prep_steps.map(text => <li key={text}>{text}</li>)}</ul></div>}
                <label htmlFor="to" className="mb-2 mt-4 block text-sm font-semibold">Recipient email</label>
                <input id="to" className="field" type="email" value={email.recipient_email} disabled={Boolean(busy)} onChange={e => setEmail({ ...email, recipient_email: e.target.value })} placeholder="client@example.com" />
                <label htmlFor="subject" className="mb-2 mt-4 block text-sm font-semibold">Subject</label>
                <input id="subject" className="field" value={email.subject} disabled={Boolean(busy)} onChange={e => setEmail({ ...email, subject: e.target.value })} />
                <label htmlFor="message" className="mb-2 mt-4 block text-sm font-semibold">Message</label>
                <textarea id="message" className="field min-h-72 resize-y" value={email.body} disabled={Boolean(busy)} onChange={e => setEmail({ ...email, body: e.target.value })} placeholder="Your reminder message..." />
                <div className="mt-4 flex flex-wrap gap-2"><button className="btn btn-primary" disabled={Boolean(busy)} onClick={reviewEmail}>Send email</button><button className="btn btn-secondary" disabled={Boolean(busy) || !edited} onClick={saveDraft}>Save changes</button></div>
              </> : <p className="mt-3 text-sm muted">{paid ? "This invoice is paid, so there is nothing to send." : "No draft yet. Analyse a client reply or write a reminder to create one."}</p>}
              {notice && <div className={`mt-4 rounded-lg border p-3 text-sm ${notice.error ? "border-red-500/40 bg-red-500/10 text-red-200" : "border-amber-500/30 bg-amber-500/10 text-amber-200"}`} role="status">{notice.text}</div>}
            </section>

            <section className="panel p-5"><h2 className="text-lg font-bold">Follow-up history</h2><div className="mt-3 space-y-3">{selected.history.length ? selected.history.map(entry => <div key={entry.id} className="border-l-2 border-slate-600 pl-3 text-sm"><div>{entry.title} <span className="text-xs muted">· {new Date(entry.created_at).toLocaleString()}</span></div>{entry.detail && <div className="mt-1 text-xs muted">{entry.detail}</div>}</div>) : <p className="text-sm muted">No follow-ups recorded for this invoice yet.</p>}</div></section>
          </div>
          <footer className="mt-8 flex flex-col items-center gap-2 text-center text-xs muted"><div className="flex items-center gap-2 text-slate-100"><img src={logo} alt="" className="h-8 w-8" /><span className="brand text-base">Ledgerly</span></div>Ledgerly demo · No real emails are sent.</footer>
          {outbox && <SendDialog {...outbox} busy={Boolean(busy)} onSend={sendEmail} onClose={() => setOutbox(null)} />}
        </main>
      </div>
    </div>
  );
}
