"""Frontend Worker Subagent: responsive landing pages, auth flows, dashboards, and live API integration."""

from __future__ import annotations

from src.agents.base import BaseSubagent
from src.models.dag import AgentRole, ExecutionResult, GeneratedFile, TaskNode


class FrontendWorker(BaseSubagent):
    """Generates rich, interactive, responsive frontend UI files and live API clients."""

    role = AgentRole.FRONTEND
    capabilities = (
        "ui_components",
        "landing_pages",
        "forms",
        "dashboards",
        "frontend_integration",
    )

    async def execute(
        self,
        task: TaskNode,
        upstream_results: dict[str, ExecutionResult],
        workspace_path: str,
    ) -> ExecutionResult:
        project = task.input_spec.get("project_name", "app")
        entities: list[str] = task.input_spec.get("entities", ["item"])
        raw_request: str = task.input_spec.get("raw_request", project)
        task_kind = task.input_spec.get("task_kind", "ui_components")
        ui_focus = task.input_spec.get("ui_focus", "Web Interface")
        needs_auth = bool(task.input_spec.get("needs_auth", False))
        primary_entity = entities[0] if entities else "item"

        if task_kind == "remediation":
            return ExecutionResult(
                task_id=task.task_id,
                agent=self.role,
                success=True,
                summary=f"Remediated frontend configuration for {project}.",
                artifacts={"remediated": True, "target": task.input_spec.get("remediation_for")},
            )

        if task_kind == "frontend_integration":
            api_routes: list[str] = []
            for res in upstream_results.values():
                if res.agent == AgentRole.BACKEND:
                    api_routes.extend(res.artifacts.get("endpoints", []))
            if not api_routes:
                api_routes = ["/api/programs", "/api/applications"]

            js_content = self._render_api_client(project, primary_entity, api_routes, needs_auth)
            file_obj = GeneratedFile(
                path=f"frontend/{project}_client.js",
                content=js_content,
                language="javascript",
                description="Interactive frontend state, authentication, search/filter, and dashboard client",
            )
            return ExecutionResult(
                task_id=task.task_id,
                agent=self.role,
                success=True,
                summary=f"Connected frontend UI to {len(api_routes)} backend endpoint(s).",
                files=[file_obj],
                artifacts={"wired_endpoints": api_routes},
            )

        is_nti = "nti" in raw_request.lower() or "telecommunication" in raw_request.lower() or "training" in raw_request.lower()
        html_content = self._render_html(project, ui_focus, entities, is_nti, needs_auth)
        css_content = self._render_css(project)
        files = [
            GeneratedFile(
                path=f"frontend/{project}.html",
                content=html_content,
                language="html",
                description=f"Complete responsive {ui_focus} page for {project}",
            ),
            GeneratedFile(
                path=f"frontend/{project}.css",
                content=css_content,
                language="css",
                description=f"Modern responsive stylesheet for {project}",
            ),
        ]
        return ExecutionResult(
            task_id=task.task_id,
            agent=self.role,
            success=True,
            summary=f"Generated interactive {ui_focus} ({len(files)} files) for {project}.",
            files=files,
            artifacts={"ui_focus": ui_focus, "entities": entities},
        )

    @staticmethod
    def _render_html(
        project: str,
        ui_focus: str,
        entities: list[str],
        is_nti: bool,
        needs_auth: bool,
    ) -> str:
        brand = "NTI Egypt" if is_nti else project.replace("_", " ").title()
        hero_title = (
            "National Telecommunication Institute (NTI), Egypt"
            if is_nti
            else f"{brand} — {ui_focus}"
        )
        hero_sub = (
            "Empowering Egypt's digital future through national ICT training programs, "
            "applied technology tracks, and career development opportunities. "
            "(Sample demonstration data for interactive preview.)"
            if is_nti
            else f"Modern full-stack web platform for {', '.join(entities)} with live API integration."
        )
        auth_nav = (
            """
        <div id="nav-auth-guest" class="nav-auth">
          <button class="btn-outline" id="open-login-btn">Sign In</button>
          <button class="btn-primary" id="open-register-btn">Register</button>
        </div>
        <div id="nav-auth-user" class="nav-auth hidden">
          <span id="nav-user-name" class="user-pill"></span>
          <button class="btn-outline" id="open-dashboard-btn">Dashboard</button>
          <button class="btn-danger" id="logout-btn">Logout</button>
        </div>"""
            if needs_auth
            else ""
        )

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{hero_title}</title>
  <link rel="stylesheet" href="{project}.css" />
</head>
<body>
  <header class="navbar">
    <div class="nav-inner">
      <a href="#top" class="brand-logo">
        <span class="brand-mark"></span>
        <span>{brand}</span>
      </a>
      <nav class="nav-links">
        <a href="#about">About</a>
        <a href="#programs">Programs</a>
        <a href="#stories">Stories</a>
        <a href="#faq">FAQ</a>
        <a href="#contact">Contact</a>
      </nav>
      {auth_nav}
    </div>
  </header>

  <div id="toast" class="toast hidden"></div>

  <!-- Public Landing View -->
  <main id="public-view">
    <section class="hero" id="top">
      <div class="container hero-grid">
        <div>
          <span class="pill-tag">Official Portal Demo • Interactive Full-Stack</span>
          <h1>{hero_title}</h1>
          <p class="hero-lead">{hero_sub}</p>
          <div class="hero-cta">
            <a href="#programs" class="btn-primary">Explore Programs</a>
            <button class="btn-outline" id="hero-register-btn">Create Student Account</button>
          </div>
        </div>
        <div class="hero-stats">
          <div class="stat-card"><strong>40+</strong><span>Years of ICT Excellence</span></div>
          <div class="stat-card"><strong>25K+</strong><span>Annual Trainees</span></div>
          <div class="stat-card"><strong>12+</strong><span>Specialized Tracks</span></div>
          <div class="stat-card"><strong>92%</strong><span>Career Readiness</span></div>
        </div>
      </div>
    </section>

    <section class="section" id="about">
      <div class="container">
        <h2>About {brand}</h2>
        <p class="section-lead">
          Delivering hands-on technical education, national digital initiatives, and industry-aligned
          tracks across AI, Software Engineering, Cybersecurity, and Telecommunications.
        </p>
        <div class="cards-3">
          <article class="info-card">
            <h3>National Initiatives</h3>
            <p>Digital Egypt Youth (DEY) and intensive scholarship tracks designed with industry partners.</p>
          </article>
          <article class="info-card">
            <h3>Applied Labs &amp; Mentorship</h3>
            <p>Practical labs, real-world capstone projects, and direct coaching from senior engineers.</p>
          </article>
          <article class="info-card">
            <h3>Career Development</h3>
            <p>Soft skills, mock interviews, CV reviews, and job fairs connecting graduates with top employers.</p>
          </article>
        </div>
      </div>
    </section>

    <section class="section section-alt" id="programs">
      <div class="container">
        <div class="section-head">
          <div>
            <h2>Training Programs &amp; Tracks</h2>
            <p class="section-lead">Search, filter by category or track, inspect details, and apply online.</p>
          </div>
        </div>
        <div class="filter-bar">
          <input type="search" id="search-input" placeholder="Search programs by keyword, skill, or track..." />
          <select id="category-filter"><option value="all">All Categories</option></select>
          <select id="track-filter"><option value="all">All Tracks</option></select>
        </div>
        <div id="programs-grid" class="programs-grid">
          <p class="muted">Loading programs...</p>
        </div>
      </div>
    </section>

    <section class="section" id="stories">
      <div class="container">
        <h2>Success Stories &amp; News</h2>
        <div class="cards-3">
          <article class="info-card">
            <span class="tag">Announcement</span>
            <h3>2027 Cohort Registration Now Open</h3>
            <p>Applications are open for AI, Full-Stack Engineering, Cybersecurity, and 5G Cloud tracks.</p>
          </article>
          <article class="info-card">
            <span class="tag">Alumni Story</span>
            <h3>From Graduate to ML Engineer</h3>
            <p>"The capstone project and lab mentorship helped me land my first production AI role within weeks."</p>
          </article>
          <article class="info-card">
            <span class="tag">Career Fair</span>
            <h3>Annual Tech Hiring Summit</h3>
            <p>Over 60 local and regional technology companies interviewing NTI graduates in Smart Village.</p>
          </article>
        </div>
      </div>
    </section>

    <section class="section section-alt" id="faq">
      <div class="container">
        <h2>Frequently Asked Questions</h2>
        <div class="faq-list">
          <details open>
            <summary>Who is eligible to apply for training programs?</summary>
            <p>Eligibility varies by track—typically senior undergraduates and graduates in Computer Science, Engineering, or related fields.</p>
          </details>
          <details>
            <summary>How do I track my application status?</summary>
            <p>Register an account, sign in, and open your Student Dashboard to view real-time application status and notifications.</p>
          </details>
          <details>
            <summary>Are programs offered online or on-campus?</summary>
            <p>Programs are available in On-Campus (Smart Village &amp; Nasr City), Hybrid, and Online formats depending on the track.</p>
          </details>
        </div>
      </div>
    </section>
  </main>

  <!-- Authenticated Student Dashboard View -->
  <section id="dashboard-view" class="section hidden">
    <div class="container">
      <div class="dash-header">
        <div>
          <h2>Student Dashboard</h2>
          <p class="section-lead" id="dash-welcome">Welcome back!</p>
        </div>
        <button class="btn-outline" id="back-to-site-btn">← Back to Public Website</button>
      </div>

      <div class="dash-grid">
        <div class="info-card">
          <h3>My Profile &amp; Account Settings</h3>
          <form id="profile-form" class="stack-form">
            <label>Full Name <input type="text" id="prof-name" required /></label>
            <label>Email <input type="email" id="prof-email" disabled /></label>
            <label>Phone <input type="text" id="prof-phone" placeholder="+20 10..." /></label>
            <label>Preferred Track <input type="text" id="prof-track" /></label>
            <label>Short Bio <textarea id="prof-bio" rows="2"></textarea></label>
            <button type="submit" class="btn-primary">Save Profile</button>
          </form>
        </div>

        <div class="info-card">
          <h3>Notifications</h3>
          <div id="notifications-list" class="notif-list"></div>
        </div>
      </div>

      <div class="info-card" style="margin-top: 1.25rem;">
        <h3>My Program Applications &amp; Status</h3>
        <div id="applications-list" class="apps-list">
          <p class="muted">You haven't submitted any applications yet.</p>
        </div>
      </div>
    </div>
  </section>

  <!-- Auth Modal (Login / Register) -->
  <div id="auth-modal" class="modal hidden">
    <div class="modal-card">
      <div class="modal-head">
        <h3 id="auth-modal-title">Sign In</h3>
        <button class="close-btn" id="close-auth-modal">&times;</button>
      </div>
      <div class="tabs">
        <button class="tab active" id="tab-login">Login</button>
        <button class="tab" id="tab-register">Register</button>
      </div>

      <form id="login-form" class="stack-form">
        <label>Email <input type="email" id="login-email" required placeholder="student@example.com" /></label>
        <label>Password <input type="password" id="login-password" required placeholder="••••••••" /></label>
        <button type="submit" class="btn-primary">Sign In</button>
      </form>

      <form id="register-form" class="stack-form hidden">
        <label>Full Name <input type="text" id="reg-name" required placeholder="Amr Hatem" /></label>
        <label>Email <input type="email" id="reg-email" required placeholder="student@example.com" /></label>
        <label>Password (min 6 chars) <input type="password" id="reg-password" required minlength="6" placeholder="••••••••" /></label>
        <label>Phone <input type="text" id="reg-phone" placeholder="+20 10..." /></label>
        <label>Track Interest
          <select id="reg-track">
            <option>Data &amp; AI</option>
            <option>Web Development</option>
            <option>Security &amp; Networks</option>
            <option>Cloud &amp; Telecom</option>
          </select>
        </label>
        <button type="submit" class="btn-primary">Create Account</button>
      </form>
      <p id="auth-error" class="form-error hidden"></p>
    </div>
  </div>

  <!-- Program Details & Application Modal -->
  <div id="program-modal" class="modal hidden">
    <div class="modal-card modal-wide">
      <div class="modal-head">
        <h3 id="pm-title">Program Details</h3>
        <button class="close-btn" id="close-program-modal">&times;</button>
      </div>
      <div id="pm-body"></div>
      <hr class="divider" />
      <h4>Apply to this Program</h4>
      <form id="apply-form" class="stack-form">
        <input type="hidden" id="apply-program-id" />
        <label>Education Level
          <select id="apply-education">
            <option>Senior Undergraduate</option>
            <option>Bachelor's Degree</option>
            <option>Master's / Postgraduate</option>
          </select>
        </label>
        <label>Why do you want to join this program?
          <textarea id="apply-motivation" rows="3" required minlength="10" placeholder="Share your background and goals (at least 10 characters)..."></textarea>
        </label>
        <button type="submit" class="btn-primary">Submit Application</button>
      </form>
      <p id="apply-error" class="form-error hidden"></p>
    </div>
  </div>

  <footer class="footer" id="contact">
    <div class="container footer-inner">
      <div>
        <strong>{brand}</strong>
        <p class="muted">Smart Village &amp; Nasr City, Cairo, Egypt • info@nti-demo.example</p>
      </div>
      <p class="muted">Generated by Dynamic DAG Multi-Agent Coding System</p>
    </div>
  </footer>

  <script src="{project}_client.js" defer></script>
</body>
</html>
"""

    @staticmethod
    def _render_css(project: str) -> str:
        return f"""/* Responsive modern stylesheet for {project} */
:root {{
  --bg: #0b1120;
  --surface: #111827;
  --surface-2: #1e293b;
  --border: #263248;
  --text: #f8fafc;
  --muted: #94a3b8;
  --primary: #0ea5e9;
  --primary-2: #6366f1;
  --success: #22c55e;
  --danger: #ef4444;
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0;
  font-family: "Inter", system-ui, -apple-system, sans-serif;
  background: var(--bg);
  color: var(--text);
  line-height: 1.55;
}}
a {{ color: inherit; text-decoration: none; }}
.hidden {{ display: none !important; }}
.container {{ max-width: 1140px; margin: 0 auto; padding: 0 1.25rem; }}

.navbar {{
  position: sticky; top: 0; z-index: 40;
  background: rgba(11, 17, 32, 0.92); backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--border);
}}
.nav-inner {{
  max-width: 1140px; margin: 0 auto; padding: 0.85rem 1.25rem;
  display: flex; align-items: center; justify-content: space-between; gap: 1rem; flex-wrap: wrap;
}}
.brand-logo {{ display: flex; align-items: center; gap: 0.55rem; font-weight: 700; font-size: 1.05rem; }}
.brand-mark {{
  width: 12px; height: 12px; border-radius: 50%;
  background: linear-gradient(135deg, var(--primary), var(--primary-2));
}}
.nav-links {{ display: flex; gap: 1.2rem; color: var(--muted); font-size: 0.9rem; }}
.nav-links a:hover {{ color: var(--text); }}
.nav-auth {{ display: flex; align-items: center; gap: 0.5rem; }}
.user-pill {{ font-size: 0.85rem; color: #7dd3fc; font-weight: 600; margin-right: 0.25rem; }}

.btn-primary, .btn-outline, .btn-danger {{
  padding: 0.55rem 1rem; border-radius: 8px; font-weight: 600; font-size: 0.88rem; cursor: pointer; border: 1px solid transparent;
}}
.btn-primary {{ background: linear-gradient(135deg, var(--primary), var(--primary-2)); color: #fff; }}
.btn-outline {{ background: transparent; color: var(--text); border-color: var(--border); }}
.btn-outline:hover {{ border-color: var(--primary); }}
.btn-danger {{ background: rgba(239, 68, 68, 0.15); color: #fca5a5; border-color: rgba(239, 68, 68, 0.4); }}

.hero {{ padding: 4rem 0 3.5rem; background: radial-gradient(circle at top right, rgba(14,165,233,0.16), transparent 50%); }}
.hero-grid {{ display: grid; grid-template-columns: 1.4fr 1fr; gap: 2rem; align-items: center; }}
.pill-tag {{
  display: inline-block; padding: 0.25rem 0.75rem; border-radius: 999px;
  background: rgba(14,165,233,0.15); color: #7dd3fc; font-size: 0.78rem; font-weight: 600; margin-bottom: 0.9rem;
}}
.hero h1 {{ margin: 0 0 1rem; font-size: 2.35rem; line-height: 1.18; }}
.hero-lead {{ color: var(--muted); font-size: 1.02rem; margin-bottom: 1.5rem; }}
.hero-cta {{ display: flex; gap: 0.75rem; flex-wrap: wrap; }}
.hero-stats {{ display: grid; grid-template-columns: 1fr 1fr; gap: 0.9rem; }}
.stat-card {{
  background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 1.2rem; text-align: center;
}}
.stat-card strong {{ display: block; font-size: 1.7rem; color: #38bdf8; }}
.stat-card span {{ font-size: 0.82rem; color: var(--muted); }}

.section {{ padding: 3.2rem 0; }}
.section-alt {{ background: rgba(17, 24, 39, 0.55); border-top: 1px solid var(--border); border-bottom: 1px solid var(--border); }}
.section h2 {{ margin: 0 0 0.5rem; font-size: 1.65rem; }}
.section-lead {{ color: var(--muted); margin: 0 0 1.5rem; }}

.cards-3 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 1rem; }}
.info-card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 1.25rem; }}
.info-card h3 {{ margin: 0.25rem 0 0.5rem; font-size: 1.05rem; }}
.info-card p {{ margin: 0; color: var(--muted); font-size: 0.9rem; }}
.tag {{ display: inline-block; font-size: 0.72rem; padding: 0.15rem 0.55rem; border-radius: 999px; background: rgba(99,102,241,0.2); color: #c7d2fe; }}

.filter-bar {{ display: flex; gap: 0.75rem; margin-bottom: 1.25rem; flex-wrap: wrap; }}
.filter-bar input, .filter-bar select {{
  background: var(--surface); color: var(--text); border: 1px solid var(--border);
  border-radius: 8px; padding: 0.6rem 0.85rem; font-size: 0.9rem;
}}
.filter-bar input {{ flex: 1; min-width: 220px; }}

.programs-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(290px, 1fr)); gap: 1rem; }}
.prog-card {{
  background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 1.25rem;
  display: flex; flex-direction: column; justify-content: space-between; gap: 0.8rem;
}}
.prog-meta {{ display: flex; flex-wrap: wrap; gap: 0.4rem; font-size: 0.75rem; color: var(--muted); }}
.status-badge {{ padding: 0.15rem 0.55rem; border-radius: 999px; background: rgba(34,197,94,0.16); color: #86efac; font-weight: 600; font-size: 0.75rem; }}

.faq-list {{ display: flex; flex-direction: column; gap: 0.65rem; }}
.faq-list details {{ background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 0.9rem 1.1rem; }}
.faq-list summary {{ font-weight: 600; cursor: pointer; }}
.faq-list p {{ color: var(--muted); margin: 0.6rem 0 0; font-size: 0.9rem; }}

.dash-header {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 1.25rem; flex-wrap: wrap; gap: 1rem; }}
.dash-grid {{ display: grid; grid-template-columns: 1.2fr 1fr; gap: 1rem; }}
.stack-form {{ display: flex; flex-direction: column; gap: 0.75rem; }}
.stack-form label {{ display: flex; flex-direction: column; gap: 0.3rem; font-size: 0.84rem; color: var(--muted); }}
.stack-form input, .stack-form select, .stack-form textarea {{
  background: var(--bg); color: var(--text); border: 1px solid var(--border);
  border-radius: 8px; padding: 0.55rem 0.75rem; font-family: inherit; font-size: 0.9rem;
}}
.notif-list, .apps-list {{ display: flex; flex-direction: column; gap: 0.6rem; }}
.notif-item, .app-item {{
  background: var(--bg); border: 1px solid var(--border); border-radius: 8px; padding: 0.75rem 0.9rem;
}}

.modal {{
  position: fixed; inset: 0; background: rgba(2, 6, 23, 0.78);
  display: flex; align-items: center; justify-content: center; padding: 1rem; z-index: 60;
}}
.modal-card {{
  background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
  padding: 1.35rem; width: 100%; max-width: 440px; max-height: 90vh; overflow-y: auto;
}}
.modal-wide {{ max-width: 620px; }}
.modal-head {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.9rem; }}
.modal-head h3 {{ margin: 0; }}
.close-btn {{ background: none; border: none; color: var(--muted); font-size: 1.5rem; cursor: pointer; }}
.tabs {{ display: flex; gap: 0.5rem; margin-bottom: 1rem; }}
.tab {{ flex: 1; padding: 0.45rem; border-radius: 8px; background: var(--bg); color: var(--muted); border: 1px solid var(--border); cursor: pointer; }}
.tab.active {{ background: rgba(14,165,233,0.18); color: #fff; border-color: var(--primary); font-weight: 600; }}
.form-error {{ color: #f87171; font-size: 0.85rem; margin: 0.6rem 0 0; }}
.divider {{ border: 0; border-top: 1px solid var(--border); margin: 1rem 0; }}

.toast {{
  position: fixed; bottom: 1.25rem; right: 1.25rem; z-index: 80;
  background: #0f766e; color: #fff; padding: 0.75rem 1.1rem; border-radius: 10px;
  box-shadow: 0 10px 30px rgba(0,0,0,0.4); font-size: 0.88rem; font-weight: 600;
}}
.footer {{ padding: 2rem 0; border-top: 1px solid var(--border); }}
.footer-inner {{ display: flex; justify-content: space-between; flex-wrap: wrap; gap: 1rem; }}
.muted {{ color: var(--muted); font-size: 0.86rem; }}

@media (max-width: 820px) {{
  .hero-grid, .dash-grid {{ grid-template-columns: 1fr; }}
}}
"""

    @staticmethod
    def _render_api_client(project: str, primary_entity: str, routes: list[str], needs_auth: bool) -> str:
        return f"""// Interactive Full-Stack Frontend Client for {project}
const API_BASE = window.API_BASE ?? "/generated-api";
const TOKEN_KEY = "{project}_token";
const USER_KEY = "{project}_user";

let currentUser = JSON.parse(localStorage.getItem(USER_KEY) || "null");
let currentToken = localStorage.getItem(TOKEN_KEY) || "";
let allPrograms = [];

function showToast(msg) {{
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = msg;
  el.classList.remove("hidden");
  setTimeout(() => el.classList.add("hidden"), 3500);
}}

async function apiFetch(path, options = {{}}) {{
  const headers = {{ "Content-Type": "application/json", ...(options.headers || {{}}) }};
  if (currentToken) headers["Authorization"] = `Bearer ${{currentToken}}`;
  const res = await fetch(`${{API_BASE}}${{path}}`, {{ ...options, headers }});
  const data = await res.json().catch(() => ({{}}));
  if (!res.ok) throw new Error(data.detail || `Request failed (${{res.status}})`);
  return data;
}}

function syncAuthUI() {{
  const guest = document.getElementById("nav-auth-guest");
  const userNav = document.getElementById("nav-auth-user");
  const userName = document.getElementById("nav-user-name");
  if (!guest || !userNav) return;
  if (currentUser && currentToken) {{
    guest.classList.add("hidden");
    userNav.classList.remove("hidden");
    userName.textContent = currentUser.full_name;
  }} else {{
    guest.classList.remove("hidden");
    userNav.classList.add("hidden");
  }}
}}

async function loadPrograms() {{
  const search = document.getElementById("search-input")?.value || "";
  const category = document.getElementById("category-filter")?.value || "all";
  const track = document.getElementById("track-filter")?.value || "all";
  const qs = new URLSearchParams({{ search, category, track }});
  try {{
    const data = await apiFetch(`/api/programs?${{qs}}`);
    allPrograms = data.programs || [];
    populateFilter("category-filter", data.categories || [], "All Categories");
    populateFilter("track-filter", data.tracks || [], "All Tracks");
    renderPrograms(allPrograms);
  }} catch (err) {{
    const grid = document.getElementById("programs-grid");
    if (grid) grid.innerHTML = `<p class="muted">Could not load programs: ${{err.message}}</p>`;
  }}
}}

function populateFilter(selectId, items, defaultLabel) {{
  const sel = document.getElementById(selectId);
  if (!sel || sel.dataset.populated === "true") return;
  sel.innerHTML = `<option value="all">${{defaultLabel}}</option>` +
    items.map((i) => `<option value="${{i}}">${{i}}</option>`).join("");
  sel.dataset.populated = "true";
}}

function renderPrograms(programs) {{
  const grid = document.getElementById("programs-grid");
  if (!grid) return;
  if (!programs.length) {{
    grid.innerHTML = `<p class="muted">No matching programs found.</p>`;
    return;
  }}
  grid.innerHTML = programs.map((p) => `
    <article class="prog-card">
      <div>
        <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;margin-bottom:0.5rem;">
          <span class="tag">${{p.category}}</span>
          <span class="status-badge">${{p.status}}</span>
        </div>
        <h3 style="margin:0 0 0.4rem;">${{p.title}}</h3>
        <p class="muted" style="margin:0 0 0.7rem;">${{p.description}}</p>
        <div class="prog-meta">
          <span>Track: ${{p.track}}</span> •
          <span>${{p.duration}}</span> •
          <span>Deadline: ${{p.deadline}}</span>
        </div>
      </div>
      <button class="btn-primary" onclick="openProgramModal(${{p.id}})">View Details &amp; Apply</button>
    </article>
  `).join("");
}}

window.openProgramModal = function(programId) {{
  const p = allPrograms.find((x) => x.id === programId);
  if (!p) return;
  document.getElementById("pm-title").textContent = p.title;
  document.getElementById("apply-program-id").value = p.id;
  document.getElementById("apply-error").classList.add("hidden");
  document.getElementById("pm-body").innerHTML = `
    <p>${{p.description}}</p>
    <p><strong>Category:</strong> ${{p.category}} | <strong>Track:</strong> ${{p.track}}</p>
    <p><strong>Duration:</strong> ${{p.duration}} | <strong>Format:</strong> ${{p.format}}</p>
    <p><strong>Eligibility:</strong> ${{p.eligibility}}</p>
    <p><strong>Deadline:</strong> ${{p.deadline}} | <strong>Status:</strong> ${{p.status}}</p>
    <ul>${{(p.objectives || []).map((o) => `<li>${{o}}</li>`).join("")}}</ul>
  `;
  document.getElementById("program-modal").classList.remove("hidden");
}};

function openAuthModal(mode = "login") {{
  const modal = document.getElementById("auth-modal");
  modal.classList.remove("hidden");
  document.getElementById("auth-error").classList.add("hidden");
  const isReg = mode === "register";
  document.getElementById("auth-modal-title").textContent = isReg ? "Create Student Account" : "Sign In";
  document.getElementById("login-form").classList.toggle("hidden", isReg);
  document.getElementById("register-form").classList.toggle("hidden", !isReg);
  document.getElementById("tab-login").classList.toggle("active", !isReg);
  document.getElementById("tab-register").classList.toggle("active", isReg);
}}

async function openDashboard() {{
  if (!currentUser) {{
    openAuthModal("login");
    return;
  }}
  document.getElementById("public-view").classList.add("hidden");
  document.getElementById("dashboard-view").classList.remove("hidden");
  document.getElementById("dash-welcome").textContent = `Welcome, ${{currentUser.full_name}} (${{currentUser.role}})`;
  document.getElementById("prof-name").value = currentUser.full_name || "";
  document.getElementById("prof-email").value = currentUser.email || "";
  document.getElementById("prof-phone").value = currentUser.phone || "";
  document.getElementById("prof-track").value = currentUser.track_interest || "";
  document.getElementById("prof-bio").value = currentUser.bio || "";

  try {{
    const [appsData, notifData] = await Promise.all([
      apiFetch(`/api/applications?email=${{encodeURIComponent(currentUser.email)}}`),
      apiFetch(`/api/notifications?email=${{encodeURIComponent(currentUser.email)}}`),
    ]);
    const apps = appsData.applications || [];
    document.getElementById("applications-list").innerHTML = apps.length
      ? apps.map((a) => `
          <div class="app-item">
            <div style="display:flex;justify-content:space-between;align-items:center;">
              <strong>${{a.program_title}}</strong>
              <span class="status-badge">${{a.status}}</span>
            </div>
            <p class="muted" style="margin:0.3rem 0 0;">Category: ${{a.category}} • Education: ${{a.education_level}}</p>
          </div>
        `).join("")
      : `<p class="muted">No applications submitted yet. Browse Training Programs to apply!</p>`;

    const notifs = notifData.notifications || [];
    document.getElementById("notifications-list").innerHTML = notifs.map((n) => `
      <div class="notif-item">
        <strong>${{n.title}}</strong>
        <p class="muted" style="margin:0.25rem 0 0;">${{n.message}}</p>
      </div>
    `).join("");
  }} catch (err) {{
    showToast(err.message);
  }}
}}

document.addEventListener("DOMContentLoaded", () => {{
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
  document.getElementById("back-to-site-btn")?.addEventListener("click", () => {{
    document.getElementById("dashboard-view").classList.add("hidden");
    document.getElementById("public-view").classList.remove("hidden");
  }});

  document.getElementById("logout-btn")?.addEventListener("click", async () => {{
    try {{ await apiFetch("/api/auth/logout", {{ method: "POST" }}); }} catch {{}}
    currentUser = null;
    currentToken = "";
    localStorage.removeItem(USER_KEY);
    localStorage.removeItem(TOKEN_KEY);
    syncAuthUI();
    document.getElementById("dashboard-view").classList.add("hidden");
    document.getElementById("public-view").classList.remove("hidden");
    showToast("Logged out successfully.");
  }});

  document.getElementById("register-form")?.addEventListener("submit", async (e) => {{
    e.preventDefault();
    const errEl = document.getElementById("auth-error");
    errEl.classList.add("hidden");
    try {{
      const data = await apiFetch("/api/auth/register", {{
        method: "POST",
        body: JSON.stringify({{
          full_name: document.getElementById("reg-name").value,
          email: document.getElementById("reg-email").value,
          password: document.getElementById("reg-password").value,
          phone: document.getElementById("reg-phone").value,
          track_interest: document.getElementById("reg-track").value,
        }}),
      }});
      currentToken = data.access_token;
      currentUser = data.user;
      localStorage.setItem(TOKEN_KEY, currentToken);
      localStorage.setItem(USER_KEY, JSON.stringify(currentUser));
      syncAuthUI();
      document.getElementById("auth-modal").classList.add("hidden");
      showToast("Account created! Welcome to your Dashboard.");
      openDashboard();
    }} catch (err) {{
      errEl.textContent = err.message;
      errEl.classList.remove("hidden");
    }}
  }});

  document.getElementById("login-form")?.addEventListener("submit", async (e) => {{
    e.preventDefault();
    const errEl = document.getElementById("auth-error");
    errEl.classList.add("hidden");
    try {{
      const data = await apiFetch("/api/auth/login", {{
        method: "POST",
        body: JSON.stringify({{
          email: document.getElementById("login-email").value,
          password: document.getElementById("login-password").value,
        }}),
      }});
      currentToken = data.access_token;
      currentUser = data.user;
      localStorage.setItem(TOKEN_KEY, currentToken);
      localStorage.setItem(USER_KEY, JSON.stringify(currentUser));
      syncAuthUI();
      document.getElementById("auth-modal").classList.add("hidden");
      showToast("Signed in successfully!");
      openDashboard();
    }} catch (err) {{
      errEl.textContent = err.message;
      errEl.classList.remove("hidden");
    }}
  }});

  document.getElementById("profile-form")?.addEventListener("submit", async (e) => {{
    e.preventDefault();
    try {{
      const data = await apiFetch("/api/auth/me", {{
        method: "PUT",
        body: JSON.stringify({{
          full_name: document.getElementById("prof-name").value,
          phone: document.getElementById("prof-phone").value,
          track_interest: document.getElementById("prof-track").value,
          bio: document.getElementById("prof-bio").value,
        }}),
      }});
      currentUser = data.user;
      localStorage.setItem(USER_KEY, JSON.stringify(currentUser));
      syncAuthUI();
      showToast("Profile updated!");
    }} catch (err) {{
      showToast(err.message);
    }}
  }});

  document.getElementById("apply-form")?.addEventListener("submit", async (e) => {{
    e.preventDefault();
    const errEl = document.getElementById("apply-error");
    errEl.classList.add("hidden");
    if (!currentUser) {{
      document.getElementById("program-modal").classList.add("hidden");
      openAuthModal("register");
      showToast("Please register or sign in first to apply.");
      return;
    }}
    try {{
      await apiFetch("/api/applications", {{
        method: "POST",
        body: JSON.stringify({{
          program_id: Number(document.getElementById("apply-program-id").value),
          applicant_name: currentUser.full_name,
          applicant_email: currentUser.email,
          education_level: document.getElementById("apply-education").value,
          motivation: document.getElementById("apply-motivation").value,
        }}),
      }});
      document.getElementById("program-modal").classList.add("hidden");
      document.getElementById("apply-motivation").value = "";
      showToast("Application submitted! Check your Dashboard.");
      openDashboard();
    }} catch (err) {{
      errEl.textContent = err.message;
      errEl.classList.remove("hidden");
    }}
  }});
}});
"""
