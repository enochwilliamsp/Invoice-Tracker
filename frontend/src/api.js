// Every call to the backend goes through here. Set VITE_API_URL to the backend address, with no path.
export const API_URL = (import.meta.env.VITE_API_URL || "http://localhost:8000").trim().replace(/\/+$/, "");

async function request(path, method = "GET", body) {
  let response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      method,
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined
    });
  } catch {
    throw new Error(`Can't reach the backend at ${API_URL}. Check that it is running, then try again.`);
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    const message = Array.isArray(detail) ? detail.map(item => item.msg).join(". ") : detail;
    const error = new Error(message || `The backend returned an error (${response.status}).`);
    error.status = response.status;
    throw error;
  }
  if (data === null) throw new Error(`${API_URL} did not answer like the backend. Check VITE_API_URL.`);
  return data;
}

export const api = {
  dashboard: () => request("/api/dashboard"),
  invoices: () => request("/api/invoices"),
  invoice: id => request(`/api/invoices/${id}`),
  blockers: () => request("/api/blockers"),
  sampleReplies: () => request("/api/demo/sample-replies"),
  analyzeReply: (id, replyText) => request(`/api/invoices/${id}/analyze-reply`, "POST", { reply_text: replyText }),
  draftReminder: id => request(`/api/invoices/${id}/draft-reminder`, "POST"),
  correctBlocker: (analysisId, blocker) => request(`/api/analyses/${analysisId}`, "PATCH", { blocker }),
  editDraft: (draftId, changes) => request(`/api/drafts/${draftId}`, "PATCH", changes),
  approveDraft: draftId => request(`/api/drafts/${draftId}/approve`, "POST"),
  markPaid: id => request(`/api/invoices/${id}/mark-paid`, "POST"),
  resetDemo: () => request("/api/demo/reset", "POST")
};
