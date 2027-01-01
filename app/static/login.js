// Sign-in screen. The token is kept in localStorage and sent as a Bearer header.
window.waitForLogin = true;

function showLogin() {
  localStorage.removeItem("token");
  document.getElementById("login-screen").hidden = false;
  document.getElementById("username").focus();
}

window.onUnauthorized = showLogin;

async function afterLogin() {
  const res = await fetch("/api/auth/me", { headers: { Authorization: `Bearer ${localStorage.getItem("token")}` } });
  if (!res.ok) return showLogin();
  const me = await res.json();
  document.getElementById("login-screen").hidden = true;
  document.getElementById("who").textContent = me.username;
  document.getElementById("avatar").textContent = me.username.slice(0, 1);
  document.getElementById("admin-link").hidden = me.role !== "admin";
  window.startApp();
}

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("login-form").onsubmit = async (e) => {
    e.preventDefault();
    const error = document.getElementById("login-error");
    error.textContent = "";
    const res = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: document.getElementById("username").value, password: document.getElementById("password").value }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { error.textContent = data.detail || "Sign-in failed"; return; }
    localStorage.setItem("token", data.access_token);
    document.getElementById("password").value = "";
    afterLogin();
  };
  document.getElementById("sign-out").onclick = showLogin;
  // app.js has loaded by now (scripts are deferred, in order).
  if (localStorage.getItem("token")) afterLogin(); else showLogin();
});
