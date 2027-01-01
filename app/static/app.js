// The Ask screen. Everything from the server is shown with textContent, never as HTML.

const $ = (id) => document.getElementById(id);
let conversationId = null;
let help = null; // example questions and tables, from /api/schema
let overview = null; // headline numbers, from /api/overview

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

// Models often answer in Markdown. This shows the common parts (paragraphs, lists, **bold**, *italic*,
// `code`) by building elements with textContent, so text from the model can never become HTML or script.
function inline(text) {
  const out = [];
  const pattern = /\*\*(.+?)\*\*|`([^`]+)`|\*([^*\s][^*]*?)\*/g;
  let last = 0;
  for (const m of text.matchAll(pattern)) {
    if (m.index > last) out.push(document.createTextNode(text.slice(last, m.index)));
    if (m[1]) out.push(el("strong", {}, inline(m[1])));
    else if (m[2]) out.push(el("code", { textContent: m[2] }));
    else out.push(el("em", {}, inline(m[3])));
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push(document.createTextNode(text.slice(last)));
  return out;
}

function formatAnswer(text) {
  const blocks = [];
  let list = null;
  // A list squeezed onto one line ("...: - **A**: x - **B**: y") is split back into lines.
  const lines = (text || "").split("\n").flatMap((line) =>
    (line.match(/\s-\s+\*\*/g) || []).length >= 2 ? line.split(/\s+(?=-\s+\*\*)/) : [line]);
  for (const raw of lines) {
    const line = raw.trim();
    const item = line.match(/^(?:[-*•]|(\d+)[.)])\s+(.*)$/);
    const heading = line.match(/^#{1,6}\s+(.*)$/);
    if (item) {
      const tag = item[1] ? "ol" : "ul";
      if (!list || list.tagName.toLowerCase() !== tag) { list = el(tag); blocks.push(list); }
      list.append(el("li", {}, inline(item[2])));
    } else if (!line) {
      list = null;
    } else {
      list = null;
      blocks.push(heading ? el("p", {}, [el("strong", {}, inline(heading[1]))]) : el("p", {}, inline(line)));
    }
  }
  return el("div", { className: "answer" }, blocks);
}

let viewToken = 0; // changes every time a different chat is shown
const pending = new Set(); // chats that are waiting for an answer

function addUser(text) {
  $("welcome")?.remove();
  $("messages").append(el("div", { className: "msg user" }, [el("span", { className: "tag", textContent: "You asked" }), el("p", { textContent: text })]));
}

function addThinking() {
  $("messages").append(el("div", { className: "msg thinking" }, [
    el("div", { className: "bot" }, [el("p", { className: "meta", textContent: "Thinking… (a local model can take a few minutes)" })]),
  ]));
}

function addNotice(text) {
  $("messages").append(el("div", { className: "msg" }, [el("p", { className: "notice", textContent: text })]));
}

function addError(text) {
  $("messages").append(el("div", { className: "msg" }, [el("div", { className: "bot" }, [el("p", { className: "error", textContent: text })])]));
}

function addAnswer(m) {
  const box = el("div", { className: "bot" }, [formatAnswer(m.answer ?? m.content)]);
  if (m.chart && window.Plotly) {
    const chart = el("div", { className: "chart" });
    box.append(chart);
    const layout = { ...m.chart.layout, margin: { t: 40, r: 10, b: 60, l: 60 },
      paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
      font: { color: getComputedStyle(document.body).color, family: "IBM Plex Sans, sans-serif" },
      colorway: ["--c1", "--c2", "--c3", "--c4"].map((v) => getComputedStyle(document.body).getPropertyValue(v).trim()) };
    // Draw the chart in the page's own colours, whatever colour was saved with it.
    const colour = getComputedStyle(document.body).getPropertyValue("--chart").trim();
    const data = m.chart.data.map((t) => ({ ...t, line: { ...t.line, color: colour }, marker: { ...t.marker, color: colour } }));
    requestAnimationFrame(() => Plotly.newPlot(chart, data, layout, { responsive: true, displayModeBar: false }));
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
    box.append(el("details", { className: "extra" }, [el("summary", { textContent: `Show data (${m.table.rows.length} ${m.table.rows.length === 1 ? "row" : "rows"})` }), renderTable(m.table)]));
  }
  if (m.model) box.append(el("p", { className: "meta", textContent: `Answered by ${m.model}${m.duration_ms ? ` in ${(m.duration_ms / 1000).toFixed(1)} s` : ""}` }));
  $("messages").append(el("div", { className: "msg" }, [box]));
  box.scrollIntoView({ behavior: "smooth", block: "end" });
}

async function ask(question) {
  if (conversationId !== null && pending.has(conversationId)) {
    addNotice("Please wait for the answer above before asking another question in this chat, or start a new chat.");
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

const money = (n) => "$" + Math.round(n).toLocaleString("en-CA");
const shortDate = (iso) => new Date(iso + "T00:00").toLocaleDateString("en-CA", { month: "short", day: "numeric", year: "numeric" });

function overviewBand() {
  const o = overview;
  const kpi = (label, value) => el("div", { className: "kpi" }, [el("div", { className: "label", textContent: label }), el("div", { className: "value", textContent: value })]);
  const most = o ? Math.max(1, ...o.daily_orders.map((d) => d.orders)) : 1;
  const bars = (o?.daily_orders || []).map((d) => {
    const bar = el("span", { title: `${d.day}: ${d.orders} orders` });
    bar.style.height = `${(100 * d.orders) / most}%`;
    return bar;
  });
  return el("section", { className: "band" }, [
    el("div", { className: "band-head" }, [
      el("h1", { textContent: "Sample Store at a glance" }),
      el("span", { className: "period", textContent: o ? `Last 30 days of data: ${shortDate(o.first_day)} to ${shortDate(o.last_day)}` : "Loading…" }),
    ]),
    el("div", { className: "kpis" }, [
      kpi("Revenue", o ? money(o.revenue) : "…"),
      kpi("Orders", o ? o.orders.toLocaleString("en-CA") : "…"),
      kpi("Customers who ordered", o ? o.customers.toLocaleString("en-CA") : "…"),
      kpi("Items returned", o ? `${o.return_rate}%` : "…"),
      el("div", { className: "kpi trend" }, [el("div", { className: "label", textContent: "Orders per day" }), el("div", { className: "spark" }, bars)]),
    ]),
  ]);
}

function topicCards() {
  if (!help) return [];
  return [
    el("div", { className: "topics-head" }, [el("h2", { textContent: "Start with a question" }), el("p", { className: "note", textContent: "Click one, or type your own below." })]),
    el("div", { className: "topics" }, help.suggestions.map((group) => el("section", { className: "topic" }, [
      el("h3", { textContent: group.topic }),
      el("ul", {}, group.questions.map((q) => {
        const b = el("button", { type: "button", textContent: q });
        b.onclick = () => ask(q);
        return el("li", {}, [b]);
      })),
    ]))),
    el("details", { className: "db" }, [
      el("summary", { textContent: "What's in the database?" }),
      el("dl", {}, help.tables.flatMap((t) => [el("dt", { textContent: t.table }), el("dd", { textContent: t.about })])),
    ]),
  ];
}

function drawWelcome() {
  const welcome = $("welcome");
  if (welcome) welcome.replaceChildren(overviewBand(), ...topicCards());
}

function newChat() {
  viewToken++;
  conversationId = null;
  $("messages").replaceChildren(el("div", { id: "welcome" }));
  drawWelcome();
  loadChats();
  $("question").focus();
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
  api("/api/schema").then((h) => { help = h; drawWelcome(); }).catch(() => {});
  api("/api/overview").then((o) => { overview = o; drawWelcome(); }).catch(() => {});
  newChat();
}

window.startApp = start;
if (!window.waitForLogin) start();
