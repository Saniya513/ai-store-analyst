// The Ask screen. Everything from the server is shown with textContent, never as HTML.
const EXAMPLES = [
  "Which product category made the most revenue last month?",
  "Daily orders in November 2026",
  "Which products get returned the most, and why?",
  "Share of orders placed in the mobile app, by month",
];

const $ = (id) => document.getElementById(id);
let conversationId = null;

function el(tag, props = {}, children = []) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

function authHeaders() {
  const token = localStorage.getItem("token");
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...authHeaders(), ...(options.headers || {}) },
  });
  if (res.status === 401 && window.onUnauthorized) window.onUnauthorized();
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `Request failed (${res.status})`);
  return data;
}

function renderTable(table) {
  const head = el("tr", {}, table.columns.map((c) => el("th", { textContent: c })));
  const rows = table.rows.map((r) => el("tr", {}, r.map((v) => el("td", { textContent: v ?? "" }))));
  return el("div", { className: "table-wrap" }, [el("table", {}, [el("thead", {}, [head]), el("tbody", {}, rows)])]);
}

let viewToken = 0; // changes every time a different chat is shown
const pending = new Set(); // chats that are waiting for an answer

function addUser(text) {
  $("welcome")?.remove();
  $("messages").append(el("div", { className: "msg user" }, [el("p", { textContent: text })]));
}

function addThinking() {
  $("messages").append(el("div", { className: "msg thinking" }, [
    el("div", { className: "bot" }, [el("p", { className: "meta", textContent: "Thinking… (a local model can take a few minutes)" })]),
  ]));
}

function addError(text) {
  $("messages").append(el("div", { className: "msg" }, [el("div", { className: "bot" }, [el("p", { className: "error", textContent: text })])]));
}

function addAnswer(m) {
  const box = el("div", { className: "bot" }, [el("p", { textContent: m.answer ?? m.content })]);
  if (m.chart && window.Plotly) {
    const chart = el("div", { className: "chart" });
    box.append(chart);
    const layout = { ...m.chart.layout, margin: { t: 40, r: 10, b: 60, l: 60 },
      paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
      font: { color: getComputedStyle(document.body).color } };
    requestAnimationFrame(() => Plotly.newPlot(chart, m.chart.data, layout, { responsive: true, displayModeBar: false }));
  }
  for (const s of m.sources || []) {
    box.append(el("div", { className: "source" }, [
      el("strong", { textContent: `${s.document} — ${s.section}` }), el("br"), document.createTextNode(s.quote || ""),
    ]));
  }
  if (m.sql && m.sql.length) {
    box.append(el("details", { className: "extra" }, [
      el("summary", { textContent: "Show SQL" }),
      ...m.sql.map((q) => el("pre", { className: "sql", textContent: q })),
    ]));
  }
  if (m.table && m.table.rows.length) {
    box.append(el("details", { className: "extra" }, [el("summary", { textContent: `Show data (${m.table.rows.length} rows)` }), renderTable(m.table)]));
  }
  if (m.model) box.append(el("p", { className: "meta", textContent: `Answered by ${m.model}${m.duration_ms ? ` in ${(m.duration_ms / 1000).toFixed(1)} s` : ""}` }));
  $("messages").append(el("div", { className: "msg" }, [box]));
  box.scrollIntoView({ behavior: "smooth", block: "end" });
}

async function ask(question) {
  if (conversationId !== null && pending.has(conversationId)) {
    addError("Please wait for the answer above before asking another question in this chat, or start a new chat.");
    return;
  }
  let id = conversationId;
  const token = viewToken;
  try {
    if (id === null) {
      // Create the chat first, so it shows in Past chats straight away.
      const convo = await api("/api/conversations", { method: "POST", body: JSON.stringify({ title: question.slice(0, 200) }) });
      id = convo.id;
      if (viewToken === token) conversationId = id;
    }
  } catch (err) {
    addError(err.message);
    return;
  }

  const showing = () => conversationId === id;
  if (showing()) { addUser(question); addThinking(); }
  pending.add(id);
  loadChats();
  try {
    const data = await api("/api/ask", { method: "POST", body: JSON.stringify({ question, conversation_id: id }) });
    pending.delete(id);
    loadChats();
    // Only draw the answer if its chat is still on screen. Otherwise it is saved and shows when the chat is opened.
    if (showing()) { document.querySelector(".thinking")?.remove(); addAnswer(data); }
  } catch (err) {
    pending.delete(id);
    loadChats();
    if (showing()) { document.querySelector(".thinking")?.remove(); addError(err.message); }
  }
}

async function loadChats() {
  try {
    const chats = await api("/api/conversations");
    $("chats").replaceChildren(...chats.map((c) => {
      const label = pending.has(c.id) ? `⏳ ${c.title}` : c.title;
      const b = el("button", { type: "button", className: "open", textContent: label, title: c.title });
      if (c.id === conversationId) b.setAttribute("aria-current", "true");
      b.onclick = () => openChat(c.id);
      const del = el("button", { type: "button", className: "delete", textContent: "×", title: "Delete this chat" });
      del.setAttribute("aria-label", `Delete chat: ${c.title}`);
      del.onclick = () => deleteChat(c.id, c.title);
      return el("li", {}, [b, del]);
    }));
  } catch { /* not signed in yet */ }
}

async function deleteChat(id, title) {
  if (!confirm(`Delete the chat "${title}"? This can't be undone.`)) return;
  try {
    await api(`/api/conversations/${id}`, { method: "DELETE" });
  } catch (err) {
    addError(err.message);
    return;
  }
  if (id === conversationId) newChat(); else loadChats();
}

async function openChat(id) {
  const token = ++viewToken;
  conversationId = id;
  const convo = await api(`/api/conversations/${id}`);
  if (token !== viewToken) return; // another chat was opened meanwhile
  $("messages").replaceChildren();
  for (const m of convo.messages) m.role === "user" ? addUser(m.content) : addAnswer(m);
  if (pending.has(id)) addThinking();
  loadChats();
}

function newChat() {
  viewToken++;
  conversationId = null;
  const welcome = el("div", { id: "welcome" }, [
    el("h2", { textContent: "Ask about Sample Store's data" }),
    el("p", { textContent: "Plain English is fine. You'll get the answer, a chart, and the SQL that was run." }),
    el("div", { id: "examples" }, EXAMPLES.map((q) => {
      const b = el("button", { type: "button", textContent: q });
      b.onclick = () => ask(q);
      return b;
    })),
  ]);
  $("messages").replaceChildren(welcome);
  loadChats();
}

function showHelp(help) {
  $("suggestions").replaceChildren(...help.suggestions.flatMap((group) => [
    el("h3", { textContent: group.topic }),
    ...group.questions.map((q) => {
      const b = el("button", { type: "button", textContent: q });
      b.onclick = () => ask(q);
      return b;
    }),
  ]));
  $("tables").replaceChildren(...help.tables.flatMap((t) => [
    el("dt", { textContent: t.table }), el("dd", { textContent: t.about }),
  ]));
}

function start() {
  $("ask-form").onsubmit = (e) => {
    e.preventDefault();
    const q = $("question").value.trim();
    if (!q) return;
    $("question").value = "";
    ask(q);
  };
  $("new-chat").onclick = newChat;
  api("/api/schema").then(showHelp).catch(() => {});
  newChat();
}

window.startApp = start;
if (!window.waitForLogin) start();
