/* ============================================================
   Conversion Finder — Frontend Logic
   ============================================================ */

const API_BASE = "/api";
let currentJobId = null;
let pollTimer = null;
let currentJobData = null;

// ---------------------------------------------------------------------------
// API Key Management
// ---------------------------------------------------------------------------
function getApiKey() {
  return localStorage.getItem("cf_api_key") || "";
}

function saveApiKey() {
  const key = document.getElementById("api-key-input").value.trim();
  if (key) {
    localStorage.setItem("cf_api_key", key);
    document.getElementById("key-status").textContent = "Saved";
    setTimeout(() => { document.getElementById("key-status").textContent = ""; }, 2000);
  }
}

function initApiKey() {
  const saved = getApiKey();
  if (saved) {
    document.getElementById("api-key-input").value = saved;
  }
}

function apiHeaders() {
  return {
    "Content-Type": "application/json",
    "X-API-Key": getApiKey(),
  };
}

// ---------------------------------------------------------------------------
// Submit Analysis
// ---------------------------------------------------------------------------
async function handleSubmit(e) {
  e.preventDefault();
  const url = document.getElementById("url-input").value.trim();
  if (!url) return;

  // Reset UI
  hide("results-panel");
  hide("error-area");
  show("status-area");
  document.getElementById("status-text").textContent = "Submitting analysis...";
  document.getElementById("submit-btn").disabled = true;

  try {
    const res = await fetch(`${API_BASE}/analyze`, {
      method: "POST",
      headers: apiHeaders(),
      body: JSON.stringify({ url }),
    });

    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.detail || `HTTP ${res.status}`);
    }

    const data = await res.json();
    currentJobId = data.job_id;
    document.getElementById("status-text").textContent = "Crawling website...";
    startPolling(data.job_id);
  } catch (err) {
    showError(err.message);
  }
}

// ---------------------------------------------------------------------------
// Polling
// ---------------------------------------------------------------------------
function startPolling(jobId) {
  if (pollTimer) clearInterval(pollTimer);
  pollTimer = setInterval(() => pollJob(jobId), 3000);
}

async function pollJob(jobId) {
  try {
    const res = await fetch(`${API_BASE}/jobs/${jobId}`, { headers: apiHeaders() });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();

    if (data.status === "running") {
      document.getElementById("status-text").textContent =
        "Crawling and analyzing website... this takes 1-3 minutes";
    } else if (data.status === "completed") {
      clearInterval(pollTimer);
      pollTimer = null;
      hide("status-area");
      document.getElementById("submit-btn").disabled = false;
      currentJobData = data;
      renderResults(data);
      loadRecentJobs();
    } else if (data.status === "error") {
      clearInterval(pollTimer);
      pollTimer = null;
      hide("status-area");
      document.getElementById("submit-btn").disabled = false;
      showError(data.error || "Analysis failed");
    }
  } catch (err) {
    // Network error — keep polling
  }
}

// ---------------------------------------------------------------------------
// Render Results
// ---------------------------------------------------------------------------
function renderResults(data) {
  show("results-panel");

  // Archetype
  const badge = document.getElementById("archetype-badge");
  const archetype = data.archetype || "other";
  badge.textContent = archetype;
  badge.className = "archetype-badge " + archetype;

  document.getElementById("archetype-reasoning").textContent =
    data.archetype_reasoning || "";

  // Summary
  document.getElementById("summary-text").textContent = data.summary || "";

  // Crawl stats
  const stats = data.crawl_stats || {};
  document.getElementById("stat-pages").textContent = stats.pages_crawled || 0;
  document.getElementById("stat-duration").textContent =
    (stats.crawl_duration_seconds || 0).toFixed(1) + "s";
  document.getElementById("stat-events").textContent =
    (data.conversion_events || []).length;

  // Events table
  renderEventsTable(data.conversion_events || []);

  // Recommendations
  const recList = document.getElementById("recommendations-list");
  recList.innerHTML = "";
  (data.recommendations || []).forEach((rec) => {
    const li = document.createElement("li");
    li.textContent = rec;
    recList.appendChild(li);
  });
}

function renderEventsTable(events) {
  const tbody = document.getElementById("events-tbody");
  tbody.innerHTML = "";

  events.forEach((evt, i) => {
    // Main row
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${i + 1}</td>
      <td><strong>${esc(evt.event_name || "")}</strong></td>
      <td><span class="category-pill">${esc(evt.google_ads_category || "")}</span></td>
      <td>${esc(evt.trigger_type || "")}</td>
      <td><span class="confidence-${evt.confidence || "medium"}">${esc(evt.confidence || "medium")}</span></td>
    `;
    tr.addEventListener("click", () => toggleDetail(tr, evt));
    tbody.appendChild(tr);
  });
}

function toggleDetail(tr, evt) {
  const existing = tr.nextElementSibling;
  if (existing && existing.classList.contains("detail-row")) {
    existing.remove();
    tr.classList.remove("expanded");
    return;
  }

  // Remove other expanded
  document.querySelectorAll(".detail-row").forEach((r) => r.remove());
  document.querySelectorAll("tr.expanded").forEach((r) => r.classList.remove("expanded"));

  tr.classList.add("expanded");
  const detailTr = document.createElement("tr");
  detailTr.className = "detail-row";

  const gtag = evt.gtag_snippet || "No snippet available";
  const gtmInstructions =
    (evt.gtm_config && evt.gtm_config.instructions) || "No GTM config available";

  detailTr.innerHTML = `
    <td colspan="5">
      <div class="detail-content">
        <p><strong>Description:</strong> ${esc(evt.description || "")}</p>
        <p><strong>Source Page:</strong> ${esc(evt.source_page || "")}</p>
        <p><strong>Selector:</strong> <code>${esc(evt.trigger_selector || "N/A")}</code></p>

        <div class="code-label">gtag.js Implementation</div>
        <div class="code-block">${esc(gtag)}</div>

        <div class="code-label">GTM Setup Instructions</div>
        <div class="code-block">${esc(gtmInstructions)}</div>
      </div>
    </td>
  `;
  tr.after(detailTr);
}

// ---------------------------------------------------------------------------
// Recent Jobs
// ---------------------------------------------------------------------------
async function loadRecentJobs() {
  try {
    const res = await fetch(`${API_BASE}/jobs?limit=10`, { headers: apiHeaders() });
    if (!res.ok) return;
    const data = await res.json();
    const container = document.getElementById("recent-jobs");

    if (!data.jobs || data.jobs.length === 0) {
      container.innerHTML = '<p class="empty-state">No analyses yet</p>';
      return;
    }

    container.innerHTML = data.jobs
      .map((job) => {
        const date = job.created_at
          ? new Date(job.created_at).toLocaleDateString()
          : "";
        return `
          <div class="recent-item" onclick="loadJob('${job.job_id}')">
            <span class="recent-url">${esc(job.url || "")}</span>
            <span class="recent-meta">
              <span class="status-dot ${job.status}"></span>
              ${esc(job.archetype || job.status)}
              &middot; ${job.events_count || 0} events
              &middot; ${date}
            </span>
          </div>
        `;
      })
      .join("");
  } catch {
    // Silent fail for sidebar
  }
}

async function loadJob(jobId) {
  try {
    const res = await fetch(`${API_BASE}/jobs/${jobId}`, { headers: apiHeaders() });
    if (!res.ok) return;
    const data = await res.json();
    if (data.status === "completed") {
      currentJobData = data;
      hide("status-area");
      hide("error-area");
      renderResults(data);
    }
  } catch {
    // Silent fail
  }
}

// ---------------------------------------------------------------------------
// Download
// ---------------------------------------------------------------------------
function downloadMarkdown() {
  if (!currentJobData || !currentJobData.markdown_report) {
    alert("No report available to download");
    return;
  }
  const blob = new Blob([currentJobData.markdown_report], { type: "text/markdown" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `conversion_report_${currentJobData.url || "site"}.md`;
  a.click();
  URL.revokeObjectURL(url);
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------
function show(id) { document.getElementById(id).classList.remove("hidden"); }
function hide(id) { document.getElementById(id).classList.add("hidden"); }
function showError(msg) {
  hide("status-area");
  show("error-area");
  document.getElementById("error-text").textContent = msg;
  document.getElementById("submit-btn").disabled = false;
}

function esc(str) {
  const div = document.createElement("div");
  div.textContent = str;
  return div.innerHTML;
}

// ---------------------------------------------------------------------------
// Init
// ---------------------------------------------------------------------------
document.addEventListener("DOMContentLoaded", () => {
  initApiKey();
  loadRecentJobs();
});
