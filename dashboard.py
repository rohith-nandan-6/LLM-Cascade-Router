from fastapi import FastAPI
from fastapi.responses import HTMLResponse

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>LLM Cascade Router</title>
<style>
  @import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;700&family=Inter:wght@300;400;500;600&display=swap');

  :root {
    --bg:       #0a0a0f;
    --surface:  #111118;
    --border:   #1e1e2e;
    --text:     #e2e2f0;
    --muted:    #6b6b8a;
    --local:    #00e5a0;
    --cloud:    #ff6b6b;
    --cache:    #a78bfa;
    --accent:   #3b82f6;
    --mono:     'JetBrains Mono', monospace;
    --sans:     'Inter', sans-serif;
  }

  * { box-sizing: border-box; margin: 0; padding: 0; }

  body {
    background: var(--bg);
    color: var(--text);
    font-family: var(--sans);
    font-size: 14px;
    min-height: 100vh;
    padding: 32px;
  }

  /* subtle grid background */
  body::before {
    content: '';
    position: fixed;
    inset: 0;
    background-image:
      linear-gradient(rgba(59,130,246,0.03) 1px, transparent 1px),
      linear-gradient(90deg, rgba(59,130,246,0.03) 1px, transparent 1px);
    background-size: 40px 40px;
    pointer-events: none;
    z-index: 0;
  }

  .wrap { position: relative; z-index: 1; max-width: 1100px; margin: 0 auto; }

  /* ── header ── */
  header {
    display: flex;
    align-items: baseline;
    gap: 16px;
    margin-bottom: 40px;
  }
  header h1 {
    font-family: var(--mono);
    font-size: 13px;
    font-weight: 700;
    letter-spacing: 0.2em;
    text-transform: uppercase;
    color: var(--accent);
  }
  header .pulse {
    width: 7px; height: 7px;
    border-radius: 50%;
    background: var(--local);
    animation: pulse 2s ease-in-out infinite;
    flex-shrink: 0;
  }
  @keyframes pulse {
    0%, 100% { opacity: 1; transform: scale(1); }
    50%       { opacity: 0.4; transform: scale(0.7); }
  }
  header .status {
    font-family: var(--mono);
    font-size: 11px;
    color: var(--muted);
  }
  header .status span { color: var(--local); }

  /* ── stat cards ── */
  .cards {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 16px;
    margin-bottom: 24px;
  }

  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 20px;
    position: relative;
    overflow: hidden;
    transition: border-color 0.2s;
  }
  .card::before {
    content: '';
    position: absolute;
    top: 0; left: 0; right: 0;
    height: 2px;
    border-radius: 12px 12px 0 0;
  }
  .card.c-local::before  { background: var(--local); }
  .card.c-cloud::before  { background: var(--cloud); }
  .card.c-cache::before  { background: var(--cache); }
  .card.c-accent::before { background: var(--accent); }

  .card-label {
    font-family: var(--mono);
    font-size: 10px;
    letter-spacing: 0.15em;
    text-transform: uppercase;
    color: var(--muted);
    margin-bottom: 10px;
  }
  .card-value {
    font-family: var(--mono);
    font-size: 36px;
    font-weight: 700;
    line-height: 1;
  }
  .card.c-local  .card-value { color: var(--local); }
  .card.c-cloud  .card-value { color: var(--cloud); }
  .card.c-cache  .card-value { color: var(--cache); }
  .card.c-accent .card-value { color: var(--accent); }

  .card-sub {
    font-size: 11px;
    color: var(--muted);
    margin-top: 6px;
  }

  /* bar inside local card */
  .bar-track {
    margin-top: 12px;
    height: 4px;
    background: var(--border);
    border-radius: 2px;
    overflow: hidden;
  }
  .bar-fill {
    height: 100%;
    background: var(--local);
    border-radius: 2px;
    transition: width 0.6s cubic-bezier(0.4,0,0.2,1);
    width: 0%;
  }

  /* ── log table ── */
  .log-wrap {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    overflow: hidden;
  }
  .log-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 16px 20px;
    border-bottom: 1px solid var(--border);
  }
  .log-header h2 {
    font-family: var(--mono);
    font-size: 11px;
    font-weight: 500;
    letter-spacing: 0.15em;
    text-transform: uppercase;
    color: var(--muted);
  }
  .log-header .counter {
    font-family: var(--mono);
    font-size: 11px;
    color: var(--muted);
  }

  table {
    width: 100%;
    border-collapse: collapse;
  }
  thead th {
    padding: 10px 20px;
    text-align: left;
    font-family: var(--mono);
    font-size: 10px;
    font-weight: 500;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    color: var(--muted);
    border-bottom: 1px solid var(--border);
    background: rgba(255,255,255,0.01);
  }
  tbody tr {
    border-bottom: 1px solid rgba(30,30,46,0.6);
    transition: background 0.15s;
    animation: rowIn 0.3s ease both;
  }
  @keyframes rowIn {
    from { opacity: 0; transform: translateY(-4px); }
    to   { opacity: 1; transform: translateY(0); }
  }
  tbody tr:hover { background: rgba(255,255,255,0.02); }
  tbody tr:last-child { border-bottom: none; }

  td {
    padding: 11px 20px;
    font-family: var(--mono);
    font-size: 12px;
    vertical-align: middle;
  }

  .td-prompt {
    color: var(--text);
    max-width: 340px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-family: var(--sans);
    font-size: 13px;
  }

  .badge {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 3px 10px;
    border-radius: 20px;
    font-family: var(--mono);
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
  }
  .badge-dot {
    width: 5px; height: 5px;
    border-radius: 50%;
    flex-shrink: 0;
  }
  .badge.local  { background: rgba(0,229,160,0.1);  color: var(--local);  }
  .badge.local  .badge-dot { background: var(--local); }
  .badge.cloud  { background: rgba(255,107,107,0.1); color: var(--cloud);  }
  .badge.cloud  .badge-dot { background: var(--cloud); }
  .badge.cache  { background: rgba(167,139,250,0.1); color: var(--cache);  }
  .badge.cache  .badge-dot { background: var(--cache); }

  .score-bar {
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .score-val {
    font-family: var(--mono);
    font-size: 12px;
    min-width: 28px;
    text-align: right;
  }
  .score-track {
    flex: 1;
    height: 4px;
    background: var(--border);
    border-radius: 2px;
    overflow: hidden;
    min-width: 60px;
  }
  .score-fill {
    height: 100%;
    border-radius: 2px;
    transition: width 0.5s ease;
  }

  .latency { color: var(--muted); }
  .latency.fast { color: var(--local); }
  .latency.slow { color: var(--cloud); }

  /* empty state */
  .empty {
    padding: 60px 20px;
    text-align: center;
    color: var(--muted);
  }
  .empty .empty-icon {
    font-size: 32px;
    margin-bottom: 12px;
    opacity: 0.4;
  }
  .empty p {
    font-family: var(--mono);
    font-size: 12px;
    letter-spacing: 0.05em;
  }
  .empty code {
    display: inline-block;
    margin-top: 8px;
    padding: 6px 12px;
    background: var(--border);
    border-radius: 6px;
    font-size: 11px;
    color: var(--accent);
  }

  /* error banner */
  .error-banner {
    display: none;
    background: rgba(255,107,107,0.1);
    border: 1px solid rgba(255,107,107,0.3);
    border-radius: 8px;
    padding: 10px 16px;
    margin-bottom: 20px;
    font-family: var(--mono);
    font-size: 11px;
    color: var(--cloud);
  }
</style>
</head>
<body>
<div class="wrap">

  <header>
    <div class="pulse"></div>
    <h1>LLM Cascade Router</h1>
    <div class="status">live &mdash; polling every <span>2s</span></div>
  </header>

  <div class="error-banner" id="err-banner">
    ⚠ Cannot reach API at localhost:8000 — is uvicorn running?
  </div>

  <div class="cards">
    <div class="card c-accent">
      <div class="card-label">Total requests</div>
      <div class="card-value" id="total">0</div>
      <div class="card-sub">this session</div>
    </div>

    <div class="card c-local">
      <div class="card-label">Handled locally</div>
      <div class="card-value" id="local-pct">0%</div>
      <div class="card-sub" id="local-sub">0 requests · $0 cost</div>
      <div class="bar-track"><div class="bar-fill" id="local-bar"></div></div>
    </div>

    <div class="card c-cloud">
      <div class="card-label">Cloud escalations</div>
      <div class="card-value" id="cloud-count">0</div>
      <div class="card-sub">complex prompts → Gemini</div>
    </div>

    <div class="card c-cache">
      <div class="card-label">Cache hits</div>
      <div class="card-value" id="cache-count">0</div>
      <div class="card-sub">instant · &lt;10ms</div>
    </div>
  </div>

  <div class="log-wrap">
    <div class="log-header">
      <h2>Request log</h2>
      <div class="counter" id="log-counter">— entries</div>
    </div>
    <table>
      <thead>
        <tr>
          <th>Prompt</th>
          <th>Decision</th>
          <th>Complexity</th>
          <th>Latency</th>
        </tr>
      </thead>
      <tbody id="log-body">
        <tr>
          <td colspan="4">
            <div class="empty">
              <div class="empty-icon">◎</div>
              <p>No requests yet. Send a prompt to see routing decisions.</p>
              <code>POST localhost:8000/v1/chat/completions</code>
            </div>
          </td>
        </tr>
      </tbody>
    </table>
  </div>

</div>

<script>
  const $ = id => document.getElementById(id);

  function scoreColor(score) {
    if (score <= 40)  return '#00e5a0';
    if (score <= 65)  return '#f59e0b';
    return '#ff6b6b';
  }

  function latencyClass(ms) {
    if (ms < 1000)  return 'fast';
    if (ms > 8000)  return 'slow';
    return '';
  }

  function formatLatency(ms) {
    if (ms < 1000) return ms + 'ms';
    return (ms / 1000).toFixed(1) + 's';
  }

  function badgeHtml(row) {
    if (row.cache_hit)       return '<span class="badge cache"><span class="badge-dot"></span>cache</span>';
    if (row.routed_to_cloud) return '<span class="badge cloud"><span class="badge-dot"></span>cloud</span>';
    return '<span class="badge local"><span class="badge-dot"></span>local</span>';
  }

  let lastTotal = 0;

  async function refresh() {
    try {
      const r = await fetch('/dashboard/data');
      if (!r.ok) throw new Error('non-200');
      const d = await r.json();

      $('err-banner').style.display = 'none';

      // stat cards
      $('total').textContent       = d.total_requests;
      $('local-pct').textContent   = d.local_percentage + '%';
      $('local-bar').style.width   = d.local_percentage + '%';
      $('local-sub').textContent   = d.local_count + ' requests · $0 cost';
      $('cloud-count').textContent = d.cloud_count;
      $('cache-count').textContent = d.cache_count;

      // log
      const rows = d.recent_log || [];
      $('log-counter').textContent = rows.length + ' entries';

      if (rows.length === 0) {
        $('log-body').innerHTML = `<tr><td colspan="4">
          <div class="empty">
            <div class="empty-icon">◎</div>
            <p>No requests yet. Send a prompt to see routing decisions.</p>
            <code>POST localhost:8000/v1/chat/completions</code>
          </div></td></tr>`;
        return;
      }

      // Only re-render if something changed
      if (d.total_requests === lastTotal) return;
      lastTotal = d.total_requests;

      $('log-body').innerHTML = rows.map(row => {
        const score = row.complexity_score ?? 0;
        const color = scoreColor(score);
        const latMs = row.latency_ms ?? 0;
        return `<tr>
          <td class="td-prompt" title="${row.prompt_preview}">${row.prompt_preview}</td>
          <td>${badgeHtml(row)}</td>
          <td>
            <div class="score-bar">
              <span class="score-val" style="color:${color}">${score}</span>
              <div class="score-track">
                <div class="score-fill" style="width:${score}%;background:${color}"></div>
              </div>
            </div>
          </td>
          <td class="latency ${latencyClass(latMs)}">${formatLatency(latMs)}</td>
        </tr>`;
      }).join('');

    } catch(e) {
      $('err-banner').style.display = 'block';
    }
  }

  refresh();
  setInterval(refresh, 2000);
</script>
</body>
</html>
"""

def mount_dashboard(app: FastAPI):
    @app.get("/dashboard", response_class=HTMLResponse)
    async def dashboard():
        return DASHBOARD_HTML
