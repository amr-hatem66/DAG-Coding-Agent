// Interactive Full-Stack Frontend Client for complete_nti_official
const API_BASE = window.API_BASE ?? "/generated-api";
const TOKEN_KEY = "complete_nti_official_token";
const USER_KEY = "complete_nti_official_user";

let currentUser = JSON.parse(localStorage.getItem(USER_KEY) || "null");
let currentToken = localStorage.getItem(TOKEN_KEY) || "";
let allPrograms = [];

function showToast(msg) {
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = msg;
  el.classList.remove("hidden");
  setTimeout(() => el.classList.add("hidden"), 3500);
}

async function apiFetch(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (currentToken) headers["Authorization"] = `Bearer ${currentToken}`;
  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `Request failed (${res.status})`);
  return data;
}

function syncAuthUI() {
  const guest = document.getElementById("nav-auth-guest");
  const userNav = document.getElementById("nav-auth-user");
  const userName = document.getElementById("nav-user-name");
  if (!guest || !userNav) return;
  if (currentUser && currentToken) {
    guest.classList.add("hidden");
    userNav.classList.remove("hidden");
    userName.textContent = currentUser.full_name;
  } else {
    guest.classList.remove("hidden");
    userNav.classList.add("hidden");
  }
}

async function loadPrograms() {
  const search = document.getElementById("search-input")?.value || "";
  const category = document.getElementById("category-filter")?.value || "all";
  const track = document.getElementById("track-filter")?.value || "all";
  const qs = new URLSearchParams({ search, category, track });
  try {
    const data = await apiFetch(`/api/programs?${qs}`);
    allPrograms = data.programs || [];
    populateFilter("category-filter", data.categories || [], "All Categories");
    populateFilter("track-filter", data.tracks || [], "All Tracks");
    renderPrograms(allPrograms);
  } catch (err) {
    const grid = document.getElementById("programs-grid");
    if (grid) grid.innerHTML = `<p class="muted">Could not load programs: ${err.message}</p>`;
  }
}

function populateFilter(selectId, items, defaultLabel) {
  const sel = document.getElementById(selectId);
  if (!sel || sel.dataset.populated === "true") return;
  sel.innerHTML = `<option value="all">${defaultLabel}</option>` +
    items.map((i) => `<option value="${i}">${i}</option>`).join("");
  sel.dataset.populated = "true";
}

function renderPrograms(programs) {
  const grid = document.getElementById("programs-grid");
  if (!grid) return;
  if (!programs.length) {
    grid.innerHTML = `<p class="muted">No matching programs found.</p>`;
    return;
  }
  grid.innerHTML = programs.map((p) => `
    <article class="prog-card">
      <div>
        <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;margin-bottom:0.5rem;">
          <span class="tag">${p.category}</span>
          <span class="status-badge">${p.status}</span>
        </div>
        <h3 style="margin:0 0 0.4rem;">${p.title}</h3>
        <p class="muted" style="margin:0 0 0.7rem;">${p.description}</p>
        <div class="prog-meta">
          <span>Track: ${p.track}</span> •
          <span>${p.duration}</span> •
          <span>Deadline: ${p.deadline}</span>
        </div>
      </div>
      <button class="btn-primary" onclick="openProgramModal(${p.id})">View Details &amp; Apply</button>
    </article>
  `).join("");
}

window.openProgramModal = function(programId) {
  const p = allPrograms.find((x) => x.id === programId);
  if (!p) return;
  document.getElementById("pm-title").textContent = p.title;
  document.getElementById("apply-program-id").value = p.id;
  document.getElementById("apply-error").classList.add("hidden");
  document.getElementById("pm-body").innerHTML = `
    <p>${p.description}</p>
    <p><strong>Category:</strong> ${p.category} | <strong>Track:</strong> ${p.track}</p>
    <p><strong>Duration:</strong> ${p.duration} | <strong>Format:</strong> ${p.format}</p>
    <p><strong>Eligibility:</strong> ${p.eligibility}</p>
    <p><strong>Deadline:</strong> ${p.deadline} | <strong>Status:</strong> ${p.status}</p>
    <ul>${(p.objectives || []).map((o) => `<li>${o}</li>`).join("")}</ul>
  `;
  document.getElementById("program-modal").classList.remove("hidden");
};

function openAuthModal(mode = "login") {
  const modal = document.getElementById("auth-modal");
  modal.classList.remove("hidden");
  document.getElementById("auth-error").classList.add("hidden");
  const isReg = mode === "register";
  document.getElementById("auth-modal-title").textContent = isReg ? "Create Student Account" : "Sign In";
  document.getElementById("login-form").classList.toggle("hidden", isReg);
  document.getElementById("register-form").classList.toggle("hidden", !isReg);
  document.getElementById("tab-login").classList.toggle("active", !isReg);
  document.getElementById("tab-register").classList.toggle("active", isReg);
}

async function openDashboard() {
  if (!currentUser) {
    openAuthModal("login");
    return;
  }
  document.getElementById("public-view").classList.add("hidden");
  document.getElementById("dashboard-view").classList.remove("hidden");
  document.getElementById("dash-welcome").textContent = `Welcome, ${currentUser.full_name} (${currentUser.role})`;
  document.getElementById("prof-name").value = currentUser.full_name || "";
  document.getElementById("prof-email").value = currentUser.email || "";
  document.getElementById("prof-phone").value = currentUser.phone || "";
  document.getElementById("prof-track").value = currentUser.track_interest || "";
  document.getElementById("prof-bio").value = currentUser.bio || "";

  try {
    const [appsData, notifData] = await Promise.all([
      apiFetch(`/api/applications?email=${encodeURIComponent(currentUser.email)}`),
      apiFetch(`/api/notifications?email=${encodeURIComponent(currentUser.email)}`),
    ]);
    const apps = appsData.applications || [];
    document.getElementById("applications-list").innerHTML = apps.length
      ? apps.map((a) => `
          <div class="app-item">
            <div style="display:flex;justify-content:space-between;align-items:center;">
              <strong>${a.program_title}</strong>
              <span class="status-badge">${a.status}</span>
            </div>
            <p class="muted" style="margin:0.3rem 0 0;">Category: ${a.category} • Education: ${a.education_level}</p>
          </div>
        `).join("")
      : `<p class="muted">No applications submitted yet. Browse Training Programs to apply!</p>`;

    const notifs = notifData.notifications || [];
    document.getElementById("notifications-list").innerHTML = notifs.map((n) => `
      <div class="notif-item">
        <strong>${n.title}</strong>
        <p class="muted" style="margin:0.25rem 0 0;">${n.message}</p>
      </div>
    `).join("");
  } catch (err) {
    showToast(err.message);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  syncAuthUI();
  loadPrograms();

  document.getElementById("search-input")?.addEventListener("input", loadPrograms);
  document.getElementById("category-filter")?.addEventListener("change", loadPrograms);
  document.getElementById("track-filter")?.addEventListener("change", loadPrograms);

  document.getElementById("open-login-btn")?.addEventListener("click", () => openAuthModal("login"));
  document.getElementById("open-register-btn")?.addEventListener("click", () => openAuthModal("register"));
  document.getElementById("hero-register-btn")?.addEventListener("click", () => openAuthModal("register"));
  document.getElementById("tab-login")?.addEventListener("click", () => openAuthModal("login"));
  document.getElementById("tab-register")?.addEventListener("click", () => openAuthModal("register"));
  document.getElementById("close-auth-modal")?.addEventListener("click", () => document.getElementById("auth-modal").classList.add("hidden"));
  document.getElementById("close-program-modal")?.addEventListener("click", () => document.getElementById("program-modal").classList.add("hidden"));

  document.getElementById("open-dashboard-btn")?.addEventListener("click", openDashboard);
  document.getElementById("back-to-site-btn")?.addEventListener("click", () => {
    document.getElementById("dashboard-view").classList.add("hidden");
    document.getElementById("public-view").classList.remove("hidden");
  });

  document.getElementById("logout-btn")?.addEventListener("click", async () => {
    try { await apiFetch("/api/auth/logout", { method: "POST" }); } catch {}
    currentUser = null;
    currentToken = "";
    localStorage.removeItem(USER_KEY);
    localStorage.removeItem(TOKEN_KEY);
    syncAuthUI();
    document.getElementById("dashboard-view").classList.add("hidden");
    document.getElementById("public-view").classList.remove("hidden");
    showToast("Logged out successfully.");
  });

  document.getElementById("register-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = document.getElementById("auth-error");
    errEl.classList.add("hidden");
    try {
      const data = await apiFetch("/api/auth/register", {
        method: "POST",
        body: JSON.stringify({
          full_name: document.getElementById("reg-name").value,
          email: document.getElementById("reg-email").value,
          password: document.getElementById("reg-password").value,
          phone: document.getElementById("reg-phone").value,
          track_interest: document.getElementById("reg-track").value,
        }),
      });
      currentToken = data.access_token;
      currentUser = data.user;
      localStorage.setItem(TOKEN_KEY, currentToken);
      localStorage.setItem(USER_KEY, JSON.stringify(currentUser));
      syncAuthUI();
      document.getElementById("auth-modal").classList.add("hidden");
      showToast("Account created! Welcome to your Dashboard.");
      openDashboard();
    } catch (err) {
      errEl.textContent = err.message;
      errEl.classList.remove("hidden");
    }
  });

  document.getElementById("login-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = document.getElementById("auth-error");
    errEl.classList.add("hidden");
    try {
      const data = await apiFetch("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({
          email: document.getElementById("login-email").value,
          password: document.getElementById("login-password").value,
        }),
      });
      currentToken = data.access_token;
      currentUser = data.user;
      localStorage.setItem(TOKEN_KEY, currentToken);
      localStorage.setItem(USER_KEY, JSON.stringify(currentUser));
      syncAuthUI();
      document.getElementById("auth-modal").classList.add("hidden");
      showToast("Signed in successfully!");
      openDashboard();
    } catch (err) {
      errEl.textContent = err.message;
      errEl.classList.remove("hidden");
    }
  });

  document.getElementById("profile-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const data = await apiFetch("/api/auth/me", {
        method: "PUT",
        body: JSON.stringify({
          full_name: document.getElementById("prof-name").value,
          phone: document.getElementById("prof-phone").value,
          track_interest: document.getElementById("prof-track").value,
          bio: document.getElementById("prof-bio").value,
        }),
      });
      currentUser = data.user;
      localStorage.setItem(USER_KEY, JSON.stringify(currentUser));
      syncAuthUI();
      showToast("Profile updated!");
    } catch (err) {
      showToast(err.message);
    }
  });

  document.getElementById("apply-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = document.getElementById("apply-error");
    errEl.classList.add("hidden");
    if (!currentUser) {
      document.getElementById("program-modal").classList.add("hidden");
      openAuthModal("register");
      showToast("Please register or sign in first to apply.");
      return;
    }
    try {
      await apiFetch("/api/applications", {
        method: "POST",
        body: JSON.stringify({
          program_id: Number(document.getElementById("apply-program-id").value),
          applicant_name: currentUser.full_name,
          applicant_email: currentUser.email,
          education_level: document.getElementById("apply-education").value,
          motivation: document.getElementById("apply-motivation").value,
        }),
      });
      document.getElementById("program-modal").classList.add("hidden");
      document.getElementById("apply-motivation").value = "";
      showToast("Application submitted! Check your Dashboard.");
      openDashboard();
    } catch (err) {
      errEl.textContent = err.message;
      errEl.classList.remove("hidden");
    }
  });
});
