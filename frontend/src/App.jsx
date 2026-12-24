import { useMemo, useState } from "react";

const initialInvoices = [
  { id: 1, client: "Northstar Studio", email: "accounts@northstar.example", number: "INV-2048", amount: 2450, due: "2026-12-08", status: "Overdue", days: 15, reply: "Our finance director still needs to approve this invoice.", history: ["Reminder draft created · 23 Dec"] },
  { id: 2, client: "Brightline Media", email: "billing@brightline.example", number: "INV-2047", amount: 1280, due: "2026-12-15", status: "Overdue", days: 8, reply: "We have scheduled payment for next Friday.", history: ["Initial reminder sent · 20 Dec"] },
  { id: 3, client: "Oak & Ember", email: "finance@oakember.example", number: "INV-2046", amount: 3720, due: "2026-12-28", status: "Due soon", days: 0, reply: "", history: [] },
  { id: 4, client: "Cedar Works", email: "ap@cedarworks.example", number: "INV-2045", amount: 860, due: "2026-12-02", status: "Overdue", days: 21, reply: "We cannot find the invoice attachment. Please resend it.", history: ["Invoice shared · 18 Dec"] }
];

function money(value) {
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 }).format(value);
}

function classifyReply(reply) {
  const value = reply.toLowerCase();
  if (value.includes("approv")) return { blocker: "Approval pending", action: "Ask for an approval update", tone: "Polite and helpful", wait: "3 business days" };
  if (value.includes("scheduled") || value.includes("next friday")) return { blocker: "Payment scheduled", action: "Confirm the expected payment date", tone: "Friendly and clear", wait: "Until the promised date" };
  if (value.includes("find") || value.includes("attachment") || value.includes("invoice")) return { blocker: "Invoice not received", action: "Resend the invoice and confirm receipt", tone: "Helpful and direct", wait: "2 business days" };
  if (value.includes("disput") || value.includes("incorrect")) return { blocker: "Invoice dispute", action: "Request details and resolve the discrepancy", tone: "Professional and collaborative", wait: "2 business days" };
  if (value.trim()) return { blocker: "Unclear blocker", action: "Ask what is preventing payment", tone: "Neutral and professional", wait: "3 business days" };
  return { blocker: "No client reply yet", action: "Send a courteous payment reminder", tone: "Friendly and professional", wait: "5 business days" };
}

export default function App() {
  const [invoices, setInvoices] = useState(initialInvoices);
  const [selectedId, setSelectedId] = useState(1);
  const [filter, setFilter] = useState("All invoices");
  const [search, setSearch] = useState("");
  const [reply, setReply] = useState(initialInvoices[0].reply);
  const [emailTo, setEmailTo] = useState(initialInvoices[0].email);
  const [emailSubject, setEmailSubject] = useState("Payment follow-up for {invoice}");
  const [emailBody, setEmailBody] = useState("");
  const [notice, setNotice] = useState("");

  const selected = invoices.find(item => item.id === selectedId) || invoices[0];
  const analysis = classifyReply(reply);
  const visibleInvoices = useMemo(() => invoices.filter(item => {
    const matchesFilter = filter === "All invoices" || (filter === "Overdue" ? item.status === "Overdue" : item.status === "Due soon");
    const matchesSearch = `${item.client} ${item.number}`.toLowerCase().includes(search.toLowerCase());
    return matchesFilter && matchesSearch;
  }), [invoices, filter, search]);

  function chooseInvoice(invoice) {
    setSelectedId(invoice.id);
    setReply(invoice.reply);
    setEmailTo(invoice.email);
    setEmailSubject(`Payment follow-up for ${invoice.number}`);
    setEmailBody(`Hi ${invoice.client},\n\nI hope you're well. I'm following up on ${invoice.number} for ${money(invoice.amount)}, which was due on ${invoice.due}.\n\n${analysis.action}. Please let us know if you need anything from us to help process the payment.\n\nKind regards`);
    setNotice("");
  }

  function makeDraft() {
    setEmailSubject(`Payment follow-up for ${selected.number}`);
    setEmailBody(`Hi ${selected.client},\n\nI hope you're well. I'm following up on ${selected.number} for ${money(selected.amount)}, which was due on ${selected.due}.\n\n${analysis.action}. Please let us know if you need anything from us to help process the payment.\n\nKind regards`);
    setNotice("Reminder draft generated. Review it before sending.");
  }

  function saveFollowup() {
    setInvoices(current => current.map(item => item.id === selected.id
      ? { ...item, reply, history: [...item.history, `Follow-up draft approved · ${new Date().toLocaleString()}`] }
      : item));
    setNotice("Follow-up saved in this session.");
  }

  function sendEmail() {
    if (!emailTo.trim() || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(emailTo)) {
      setNotice("Enter a valid recipient email address.");
      return;
    }
    if (!emailSubject.trim() || !emailBody.trim()) {
      setNotice("Add an email subject and message before sending.");
      return;
    }
    setNotice("Email interface is ready, but actual delivery is not connected yet. Ask the backend developer to implement the send-email API.");
  }

  function resetDemo() {
    setInvoices(initialInvoices);
    chooseInvoice(initialInvoices[0]);
    setNotice("Demo data reset.");
  }

  const overdueTotal = invoices.filter(item => item.status === "Overdue").reduce((sum, item) => sum + item.amount, 0);
  const overdueCount = invoices.filter(item => item.status === "Overdue").length;

  return (
    <div className="min-h-screen bg-[#0b1220] text-slate-100">
      <div className="flex min-h-screen">
        <aside className="hidden w-64 shrink-0 border-r border-slate-800 bg-[#0e1828] p-6 md:block">
          <div className="mb-10 flex items-center gap-3"><div className="grid h-10 w-10 place-items-center rounded-xl bg-red-500 text-xl font-black">L</div><div><div className="text-xl font-bold">Ledgerly</div><div className="text-xs muted">Invoice follow-up</div></div></div>
          <div className="mb-3 text-xs font-bold uppercase tracking-widest muted">Workspace</div>
          <div className="rounded-xl bg-red-500/10 px-4 py-3 font-semibold text-red-300">▦ &nbsp; Overview</div>
          <div className="mt-8 text-xs muted">Keep cash flow moving with thoughtful, timely follow-ups.</div>
          <div className="mt-8 rounded-xl border border-slate-700 p-4"><div className="text-sm font-semibold">Demo workspace</div><p className="mt-1 text-xs muted">Sample records only. No real clients or payments.</p></div>
        </aside>

        <main className="min-w-0 flex-1 p-5 md:p-8">
          <header className="mb-8 flex flex-wrap items-center justify-between gap-4">
            <div><div className="text-sm muted">Workspace / Overview</div><h1 className="mt-1 text-3xl font-bold">Invoice dashboard</h1><p className="mt-1 muted">Track overdue invoices and manage client follow-ups.</p></div>
            <button className="btn btn-secondary" onClick={resetDemo}>↻ Reset demo data</button>
          </header>

          <section className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <div className="panel p-5"><div className="text-sm muted">Total overdue</div><div className="mt-2 text-3xl font-bold">{money(overdueTotal)}</div><div className="mt-2 text-xs muted">Across overdue invoices</div></div>
            <div className="panel p-5"><div className="text-sm muted">Overdue invoices</div><div className="mt-2 text-3xl font-bold">{overdueCount}</div><div className="mt-2 text-xs muted">Need follow-up</div></div>
            <div className="panel p-5"><div className="text-sm muted">Average days late</div><div className="mt-2 text-3xl font-bold">{Math.round(invoices.filter(i => i.status === "Overdue").reduce((s, i) => s + i.days, 0) / Math.max(overdueCount, 1))}</div><div className="mt-2 text-xs muted">For overdue invoices</div></div>
            <div className="panel p-5"><div className="text-sm muted">Recovered this month</div><div className="mt-2 text-3xl font-bold">$0</div><div className="mt-2 text-xs muted">Demo metric</div></div>
          </section>

          <section className="grid gap-6 xl:grid-cols-[1.05fr_1.4fr]">
            <div className="panel overflow-hidden">
              <div className="border-b border-slate-700 p-5"><h2 className="text-lg font-bold">Invoices</h2><div className="mt-4 flex flex-wrap gap-2"><input className="field min-w-0 flex-1" placeholder="Search client or invoice..." value={search} onChange={e => setSearch(e.target.value)} /><select className="field w-auto" value={filter} onChange={e => setFilter(e.target.value)}><option>All invoices</option><option>Overdue</option><option>Due soon</option></select></div></div>
              <div className="divide-y divide-slate-800">
                {visibleInvoices.map(invoice => <button key={invoice.id} onClick={() => chooseInvoice(invoice)} className={`w-full p-5 text-left transition hover:bg-slate-800/60 ${selectedId === invoice.id ? "bg-red-500/5 border-l-2 border-red-400" : ""}`}>
                  <div className="flex items-start justify-between gap-3"><div><div className="font-semibold">{invoice.client}</div><div className="mt-1 text-xs muted">{invoice.number} · Due {invoice.due}</div></div><div className="text-right"><div className="font-bold">{money(invoice.amount)}</div><div className={`mt-1 text-xs ${invoice.status === "Overdue" ? "text-red-300" : "text-amber-300"}`}>{invoice.status}{invoice.days ? ` · ${invoice.days}d` : ""}</div></div></div>
                </button>)}
                {visibleInvoices.length === 0 && <div className="p-6 text-sm muted">No invoices match your search.</div>}
              </div>
            </div>

            <div className="space-y-6">
              <div className="panel p-5">
                <div className="flex flex-wrap items-center justify-between gap-2"><div><div className="text-xs uppercase tracking-widest muted">Selected invoice</div><h2 className="mt-1 text-xl font-bold">{selected.client}</h2><div className="text-sm muted">{selected.number} · {money(selected.amount)}</div></div><span className="rounded-full bg-red-500/10 px-3 py-1 text-xs text-red-300">{selected.status}</span></div>
                <label className="mt-5 mb-2 block text-sm font-semibold">Client reply</label>
                <textarea className="field min-h-24 resize-y" value={reply} onChange={e => setReply(e.target.value)} placeholder="Paste the client's reply here..." />
                <button className="btn btn-primary mt-3" onClick={makeDraft}>Analyse blocker & generate draft</button>
                <div className="mt-5 grid gap-3 sm:grid-cols-2">
                  <div className="rounded-xl bg-[#0b1423] p-4"><div className="text-xs muted">Detected blocker</div><div className="mt-1 font-semibold">{analysis.blocker}</div></div>
                  <div className="rounded-xl bg-[#0b1423] p-4"><div className="text-xs muted">Recommended next step</div><div className="mt-1 font-semibold">{analysis.action}</div></div>
                  <div className="rounded-xl bg-[#0b1423] p-4"><div className="text-xs muted">Suggested tone</div><div className="mt-1 font-semibold">{analysis.tone}</div></div>
                  <div className="rounded-xl bg-[#0b1423] p-4"><div className="text-xs muted">Wait window</div><div className="mt-1 font-semibold">{analysis.wait}</div></div>
                </div>
              </div>

              <div className="panel p-5">
                <div className="flex items-center justify-between gap-2"><h2 className="text-lg font-bold">Email reminder</h2><span className="text-xs muted">Review before sending</span></div>
                <label className="mb-2 mt-4 block text-sm font-semibold">Recipient email</label>
                <input className="field" type="email" value={emailTo} onChange={e => setEmailTo(e.target.value)} placeholder="client@example.com" />
                <label className="mb-2 mt-4 block text-sm font-semibold">Subject</label>
                <input className="field" value={emailSubject} onChange={e => setEmailSubject(e.target.value)} />
                <label className="mb-2 mt-4 block text-sm font-semibold">Message</label>
                <textarea className="field min-h-40 resize-y" value={emailBody} onChange={e => setEmailBody(e.target.value)} placeholder="Your reminder message..." />
                <div className="mt-4 flex flex-wrap gap-2"><button className="btn btn-secondary" onClick={saveFollowup}>Approve & save follow-up</button><button className="btn btn-primary" onClick={sendEmail}>Send email</button></div>
                {notice && <div className="mt-4 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-sm text-amber-200" role="status">{notice}</div>}
              </div>

              <div className="panel p-5"><h2 className="text-lg font-bold">Follow-up history</h2><div className="mt-3 space-y-3">{selected.history.length ? selected.history.map((entry, index) => <div key={index} className="border-l-2 border-slate-600 pl-3 text-sm">{entry}</div>) : <p className="text-sm muted">No follow-ups recorded for this invoice yet.</p>}</div></div>
            </div>
          </section>
          <footer className="mt-8 text-center text-xs muted">Ledgerly demo · Email delivery requires backend integration.</footer>
        </main>
      </div>
    </div>
  );
}
