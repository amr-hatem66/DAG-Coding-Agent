const state = {
  runId: null,
  runData: null,
  selectedVersion: 1,
  selectedTaskId: null,
  ws: null,
};

const STATUS_COLORS = {
  Pending: "#94a3b8",
  Ready: "#60a5fa",
  Running: "#38bdf8",
  Completed: "#22c55e",
  Failed: "#ef4444",
  Blocked: "#64748b",
};

const requestInput = document.getElementById("request-input");
const runBtn = document.getElementById("run-btn");
const demoRecovery = document.getElementById("demo-recovery");
const dagSvg = document.getElementById("dag-svg");
const dagMeta = document.getElementById("dag-meta");
const versionTabs = document.getElementById("version-tabs");
const progressFill = document.getElementById("progress-fill");
const taskInspector = document.getElementById("task-inspector");
const eventLog = document.getElementById("event-log");
const summaryPanel = document.getElementById("summary-panel");
const runStatusPill = document.getElementById("run-status-pill");
const sqlStatusPill = document.getElementById("sql-status-pill");

async function loadHealth() {
  try {
    const res = await fetch("/api/health");
    const data = await res.json();
    const sql = data.sqlserver || {};
    if (sql.configured) {
      sqlStatusPill.textContent = `SQL Server: ${sql.server}/${sql.database}`;
      sqlStatusPill.className = "pill pill-ok";
    } else {
      sqlStatusPill.textContent = "SQL Server: Env Vars Unset (Offline Mode)";
      sqlStatusPill.className = "pill pill-warn";
    }
  } catch {
    sqlStatusPill.textContent = "SQL Server: Unknown";
  }
}

document.querySelectorAll(".chip").forEach((btn) => {
  btn.addEventListener("click", () => {
    requestInput.value = btn.dataset.preset;
  });
});

runBtn.addEventListener("click", async () => {
  const text = requestInput.value.trim();
  if (!text) return;
  runBtn.disabled = true;
  eventLog.innerHTML = "";
  summaryPanel.innerHTML = `<p class="muted">Running dynamic DAG workflow...</p>`;
  taskInspector.innerHTML = `<p class="muted">Click any node in the DAG to inspect details.</p>`;

  const payload = {
    user_request: text,
    simulated_delay_sec: 0.35,
  };
  if (demoRecovery.checked) {
    payload.simulate_failure_task = "T_BE_API";
  }

  try {
    const res = await fetch("/api/runs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    state.runId = data.run_id;
    applyRunSnapshot(data);
    connectWebSocket(data.run_id);
  } catch (err) {
    appendEvent("error", `Failed to start run: ${err.message}`);
    runBtn.disabled = false;
  }
});

function connectWebSocket(runId) {
  if (state.ws) state.ws.close();
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws/runs/${runId}`);
  state.ws = ws;

  ws.onmessage = async (msg) => {
    const ev = JSON.parse(msg.data);
    if (ev.event_type === "snapshot" && ev.state) {
      applyRunSnapshot(ev.state);
      return;
    }
    appendEvent(ev.event_type, ev.message);
    // Refresh full state snapshot on key transitions
    if (["dag_ready", "task_status", "recovery", "integration_complete", "run_completed"].includes(ev.event_type)) {
      const res = await fetch(`/api/runs/${runId}`);
      if (res.ok) {
        const latest = await res.json();
        applyRunSnapshot(latest);
      }
    }
    if (ev.event_type === "run_completed") {
      runBtn.disabled = false;
    }
  };
  ws.onclose = () => {
    runBtn.disabled = false;
  };
}

function applyRunSnapshot(data) {
  state.runData = data;
  const status = data.status || "Pending";
  runStatusPill.textContent = status;
  runStatusPill.className =
    status === "Completed"
      ? "pill pill-ok"
      : status === "Failed"
      ? "pill pill-err"
      : "pill pill-warn";

  updateStepper(status);

  const layouts = data.dag_layouts || [];
  if (layouts.length > 0) {
    // Auto-select latest version when a new DAG version arrives
    if (!layouts.some((l) => l.version === state.selectedVersion) || data.current_dag_version > state.selectedVersion) {
      state.selectedVersion = data.current_dag_version || layouts[layouts.length - 1].version;
    }
    renderVersionTabs(layouts);
    const activeLayout = layouts.find((l) => l.version === state.selectedVersion) || layouts[layouts.length - 1];
    renderDag(activeLayout);
  }

  if (data.summary) {
    renderSummary(data.summary);
    runBtn.disabled = false;
  }
}

function updateStepper(status) {
  const order = ["Planning", "DAGReady", "Running", "Recovering", "Integrating", "Completed"];
  const idx = order.indexOf(status);
  document.querySelectorAll(".step").forEach((el) => {
    const sIdx = order.indexOf(el.dataset.step);
    el.classList.remove("active", "done");
    if (sIdx === idx) el.classList.add("active");
    else if (idx >= 0 && sIdx < idx) el.classList.add("done");
  });
}

function renderVersionTabs(layouts) {
  versionTabs.innerHTML = "";
  layouts.forEach((l) => {
    const btn = document.createElement("button");
    btn.className = `vtab ${l.version === state.selectedVersion ? "active" : ""}`;
    btn.textContent = `DAG v${l.version}`;
    btn.onclick = () => {
      state.selectedVersion = l.version;
      renderVersionTabs(layouts);
      renderDag(l);
    };
    versionTabs.appendChild(btn);
  });
}

function renderDag(layout) {
  const completed = layout.nodes.filter((n) => n.status === "Completed").length;
  const pct = layout.nodes.length ? Math.round((completed / layout.nodes.length) * 100) : 0;
  progressFill.style.width = `${pct}%`;

  dagMeta.textContent =
    `Version ${layout.version} • ${layout.nodes.length} tasks • ${layout.edges.length} dependencies • ` +
    `SQL Server: ${layout.requires_database ? "Required" : "Not Required"}` +
    (layout.replan_reason ? ` • Replan: ${layout.replan_reason}` : "");

  dagSvg.setAttribute("width", layout.width);
  dagSvg.setAttribute("height", layout.height);
  dagSvg.setAttribute("viewBox", `0 0 ${layout.width} ${layout.height}`);

  let svg = `
    <defs>
      <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
        <path d="M 0 0 L 10 5 L 0 10 z" fill="#64748b"></path>
      </marker>
    </defs>
  `;

  // Draw curved dependency edges
  layout.edges.forEach((e) => {
    const midX = (e.x1 + e.x2) / 2;
    svg += `<path d="M ${e.x1} ${e.y1} C ${midX} ${e.y1}, ${midX} ${e.y2}, ${e.x2} ${e.y2}"
      fill="none" stroke="#475569" stroke-width="2" marker-end="url(#arrow)" />`;
  });

  // Draw task nodes
  layout.nodes.forEach((n) => {
    const statusColor = STATUS_COLORS[n.status] || "#94a3b8";
    const shortTitle = n.title.length > 26 ? n.title.slice(0, 24) + "…" : n.title;
    svg += `
      <g class="dag-node status-${n.status}" data-task-id="${n.task_id}" transform="translate(${n.x}, ${n.y})">
        <rect class="node-bg" width="${n.width}" height="${n.height}" />
        <rect x="0" y="0" width="6" height="${n.height}" rx="3" fill="${n.agent_color}" />
        <text x="16" y="22" fill="#94a3b8" font-size="11" font-weight="700">${escapeHtml(n.task_id)}</text>
        <text x="${n.width - 12}" y="22" text-anchor="end" fill="${statusColor}" font-size="11" font-weight="700">${escapeHtml(n.status)}</text>
        <text x="16" y="45" fill="#f8fafc" font-size="12.5" font-weight="600">${escapeHtml(shortTitle)}</text>
        <text x="16" y="68" fill="${n.agent_color}" font-size="11">${escapeHtml(n.assigned_agent)}</text>
        <text x="${n.width - 12}" y="68" text-anchor="end" fill="#64748b" font-size="10.5">${n.duration_ms != null ? n.duration_ms + " ms" : ""}</text>
      </g>
    `;
  });

  dagSvg.innerHTML = svg;

  dagSvg.querySelectorAll(".dag-node").forEach((el) => {
    el.addEventListener("click", () => {
      state.selectedTaskId = el.dataset.taskId;
      inspectTask(layout.version, state.selectedTaskId);
    });
  });

  if (state.selectedTaskId) {
    inspectTask(layout.version, state.selectedTaskId);
  }
}

function inspectTask(version, taskId) {
  if (!state.runData) return;
  const dag = (state.runData.dag_versions || []).find((d) => d.version === version);
  if (!dag) return;
  const node = (dag.nodes || []).find((n) => n.task_id === taskId);
  if (!node) return;

  const files = node.execution_result?.files?.map((f) => f.path) || [];
  taskInspector.innerHTML = `
    <div class="kv"><strong>Task</strong>${escapeHtml(node.task_id)} — ${escapeHtml(node.title)}</div>
    <div class="kv"><strong>Assigned Subagent</strong>${escapeHtml(node.assigned_agent)}</div>
    <div class="kv"><strong>Status</strong>${escapeHtml(node.status)} ${node.duration_ms != null ? `(${node.duration_ms} ms)` : ""}</div>
    <div class="kv"><strong>Dependencies</strong>${node.dependencies.length ? node.dependencies.join(", ") : "None (Wave 0)"}</div>
    <div class="kv"><strong>Description</strong>${escapeHtml(node.description)}</div>
    <div class="kv"><strong>Expected Output</strong>${escapeHtml(node.expected_output)}</div>
    ${node.error_message ? `<div class="kv"><strong style="color:#f87171">Error</strong>${escapeHtml(node.error_message)}</div>` : ""}
    ${node.execution_result ? `<div class="kv"><strong>Result Summary</strong>${escapeHtml(node.execution_result.summary)}</div>` : ""}
    ${files.length ? `<div class="kv"><strong>Generated Files</strong><ul class="file-list">${files.map((f) => `<li>${escapeHtml(f)}</li>`).join("")}</ul></div>` : ""}
  `;
}

function renderSummary(summary) {
  const htmlFile = (summary.files_generated || []).find((f) => f.endsWith(".html"));
  const previewBtnHtml = htmlFile
    ? `<div style="margin:0.5rem 0;"><a href="/preview/${encodeURI(htmlFile)}" target="_blank" rel="noopener" class="btn-primary" style="display:inline-block;text-decoration:none;background:linear-gradient(135deg,#10b981,#0ea5e9);">Open Generated Website (Live Preview) ↗</a></div>`
    : "";

  const filesHtml = summary.files_generated?.length
    ? `<ul class="file-list">${summary.files_generated.map((f) => `<li>${escapeHtml(f)}</li>`).join("")}</ul>`
    : `<p class="muted">No files written.</p>`;

  summaryPanel.innerHTML = `
    ${previewBtnHtml}
    <div><strong>Status:</strong> ${escapeHtml(summary.status)} (${summary.duration_ms} ms)</div>
    <div><strong>DAG Versions Executed:</strong> ${summary.total_dag_versions} (Final: v${summary.final_dag_version})</div>
    <div><strong>Subagents Used:</strong> ${summary.agents_used.join(", ")}</div>
    <div><strong>Tasks:</strong> ${summary.tasks_completed}/${summary.total_tasks} completed • ${summary.recovery_attempts} recovery attempt(s)</div>
    <div><strong>QA Verification:</strong> ${summary.qa_passed ? "PASSED" : "FAILED"} ${summary.qa_details?.summary ? `— ${escapeHtml(summary.qa_details.summary)}` : ""}</div>
    <div><strong>Integrated Files (${summary.files_generated.length}):</strong>${filesHtml}</div>
  `;
}

function appendEvent(type, message) {
  const div = document.createElement("div");
  let cls = "ev";
  if (type === "recovery") cls += " ev-recovery";
  else if (type === "error") cls += " ev-error";
  else if (type === "run_completed") cls += " ev-done";
  div.className = cls;
  div.textContent = `[${new Date().toLocaleTimeString()}] [${type}] ${message}`;
  eventLog.appendChild(div);
  eventLog.scrollTop = eventLog.scrollHeight;
}

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

loadHealth();
