/**
 * LifeScope dashboard — application entry point.
 *
 * Loads a report for the selected range, renders every section, and runs a
 * lightweight poller for the live daemon/key-rotation status. No framework: just
 * typed data → DOM functions. State is a single `currentPreset`; everything else
 * is derived by re-fetch + re-render, which keeps the data flow trivial to reason
 * about.
 */

import { fetchCaptures, fetchReport, fetchStatus, fetchStreaks } from "./api.js";
import { barList, dailyTrend, donut, heatStrip, hourlyChart, type Segment } from "./charts.js";
import { h, mount, must, relativeTime, shortTime } from "./dom.js";
import type {
  ActivityRow,
  AppRow,
  CaptureDetail,
  Captures,
  Report,
  Status,
  TimeBreakdownRow,
  TimelineEntry,
} from "./types.js";

const PRESET_LABELS: Record<string, string> = {
  today: "Today",
  yesterday: "Yesterday",
  week: "This week",
  last_week: "Last week",
  month: "This month",
  "7d": "Last 7 days",
  "30d": "Last 30 days",
};
const PRESET_ORDER = ["today", "yesterday", "7d", "week", "last_week", "30d", "month"];

const CATEGORY_LABELS: Record<string, string> = {
  deep_work: "Deep work",
  learning: "Learning",
  communication: "Communication",
  distraction: "Distraction",
  break: "Break",
};

const STATUS_POLL_MS = 5000;

let currentPreset = "today";

// ── Boot ──────────────────────────────────────────────────────────────────────
function main(): void {
  buildRangeBar();
  void load(currentPreset);
  void refreshStatus();
  window.setInterval(() => void refreshStatus(), STATUS_POLL_MS);
}

function buildRangeBar(): void {
  const bar = must("#range-bar");
  const buttons = PRESET_ORDER.map((preset) => {
    const btn = h("button", { class: "range-btn", "data-preset": preset });
    btn.textContent = PRESET_LABELS[preset] ?? preset;
    btn.addEventListener("click", () => {
      currentPreset = preset;
      updateRangeButtons();
      void load(preset);
    });
    return btn;
  });
  mount(bar, ...buttons);
  updateRangeButtons();
}

function updateRangeButtons(): void {
  document.querySelectorAll<HTMLButtonElement>(".range-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.preset === currentPreset);
  });
}

// ── Load + render report ────────────────────────────────────────────────────
async function load(preset: string): Promise<void> {
  const root = must("#report");
  root.classList.add("loading");
  try {
    const report = await fetchReport(preset);
    if (report.error) {
      renderError(report.error);
      return;
    }
    renderReport(report);
    void renderStreaks();
  } catch (err) {
    renderError(err instanceof Error ? err.message : String(err));
  } finally {
    root.classList.remove("loading");
  }
}

function renderError(message: string): void {
  mount(
    must("#report"),
    h("div", { class: "empty-state" }, h("h2", {}, "Couldn’t load data"), h("p", {}, message)),
  );
}

function renderReport(report: Report): void {
  must<HTMLElement>("#range-label").textContent = report.meta.label;

  if (report.overview.screenshots === 0) {
    mount(
      must("#report"),
      h(
        "div",
        { class: "empty-state" },
        h("h2", {}, "No data for this range"),
        h("p", {}, "Run the tracker (lifescope track) to start collecting snapshots."),
      ),
    );
    return;
  }

  mount(
    must("#report"),
    briefBanner(report),
    overviewCards(report),
    h(
      "div",
      { class: "grid-2" },
      timeCard(report),
      hourlyCard(report),
    ),
    trendCard(report),
    h(
      "div",
      { class: "grid-2" },
      activitiesCard(report.top_activities),
      appsCard(report.apps),
    ),
    h(
      "div",
      { class: "grid-2" },
      dopamineCard(report),
      alertsCard(report),
    ),
    insightsCard(report),
    timelineCard(report),
  );
}

// ── Brief: a one-glance narrative summary of the range ────────────────────────
function briefBanner(report: Report): HTMLElement {
  const o = report.overview;
  const top = report.time_breakdown[0];
  const topLabel = top ? (CATEGORY_LABELS[top.category] ?? top.category) : "—";
  const peak = report.insights.peak_focus_hours;

  const focusTone = o.avg_focus >= 60 ? "good" : o.avg_focus >= 40 ? "warn" : "bad";
  const sentence =
    `You tracked ${o.hours_str} ` +
    `with an average focus of ${o.avg_focus}/100. ` +
    `Most time went to ${topLabel.toLowerCase()}` +
    (top ? ` (${top.pct}%)` : "") +
    `. Discipline held at ${report.discipline_score}%` +
    (peak ? `, sharpest around ${peak.window}.` : ".");

  const chips: HTMLElement[] = [
    briefChip("Focus", `${o.avg_focus}`, focusTone),
    briefChip("Discipline", `${report.discipline_score}%`,
      report.discipline_score >= 60 ? "good" : "warn"),
    briefChip("Alerts", `${report.alerts.total}`,
      report.alerts.total === 0 ? "good" : "bad"),
  ];

  return h(
    "section",
    { class: "brief" },
    h("p", { class: "brief-text" }, sentence),
    h("div", { class: "brief-chips" }, ...chips),
  );
}

function briefChip(label: string, value: string, tone: string): HTMLElement {
  return h(
    "div",
    { class: `brief-chip tone-${tone}` },
    h("span", { class: "brief-chip-value" }, value),
    h("span", { class: "brief-chip-label" }, label),
  );
}

function trendCard(report: Report): HTMLElement {
  const days = report.daily_focus;
  if (days.length <= 1) {
    // A single day has no trend to show — skip the card entirely.
    return h("div", { class: "trend-skip", style: "display:none" });
  }
  return card("Daily focus trend", dailyTrend(days));
}

// ── Sections ────────────────────────────────────────────────────────────────
function overviewCards(report: Report): HTMLElement {
  const o = report.overview;
  const cards: [string, string, string][] = [
    ["Tracked", o.hours_str, `${o.screenshots} snapshots`],
    ["Avg focus", `${o.avg_focus}`, "/ 100"],
    ["Discipline", `${report.discipline_score}%`, "deep work + learning"],
    ["Sessions", `${o.sessions}`, `${o.monitors} monitors`],
    ["Alerts", `${report.alerts.total}`, report.alerts.peak_window ?? "none flagged"],
  ];
  return h(
    "section",
    { class: "stat-row" },
    ...cards.map(([label, value, sub]) =>
      h(
        "div",
        { class: "stat-card" },
        h("div", { class: "stat-label" }, label),
        h("div", { class: "stat-value" }, value),
        h("div", { class: "stat-sub" }, sub),
      ),
    ),
  );
}

function timeCard(report: Report): HTMLElement {
  const rows: TimeBreakdownRow[] = report.time_breakdown;
  const segments: Segment[] = rows.map((r) => ({
    label: CATEGORY_LABELS[r.category] ?? r.category,
    value: r.minutes,
    colorVar: `--cat-${r.category}`,
  }));

  const legend = h(
    "div",
    { class: "legend" },
    ...rows.map((r) =>
      h(
        "div",
        { class: "legend-item" },
        h("span", { class: "legend-dot", style: `background:var(--cat-${r.category})` }),
        h("span", { class: "legend-name" }, CATEGORY_LABELS[r.category] ?? r.category),
        h("span", { class: "legend-val" }, `${r.hours_str} · ${r.pct}%`),
      ),
    ),
  );

  return card(
    "Where the time went",
    h(
      "div",
      { class: "donut-wrap" },
      donut(segments, { headline: report.overview.hours_str, sub: "tracked" }),
      legend,
    ),
  );
}

function hourlyCard(report: Report): HTMLElement {
  return card("Focus by hour", hourlyChart(report.hourly_focus));
}

function activitiesCard(rows: ActivityRow[]): HTMLElement {
  const bars = barList(
    rows.slice(0, 8).map((r) => ({
      label: r.activity,
      value: r.minutes,
      display: r.hours_str,
      colorVar: "--accent",
      onClick: () => void openCaptures({ activity: r.activity }, r.activity),
    })),
  );
  const body = wrapBars(bars, rows.length === 0);
  return card("Top activities", withDrillHint(body, rows.length > 0));
}

function appsCard(rows: AppRow[]): HTMLElement {
  const bars = barList(
    rows.slice(0, 8).map((r) => ({
      label: r.app_name,
      value: r.minutes,
      display: r.hours_str,
      colorVar: "--accent-2",
      onClick: () => void openCaptures({ app: r.app_name }, r.app_name),
    })),
  );
  const body = wrapBars(bars, rows.length === 0);
  return card("Apps & sites", withDrillHint(body, rows.length > 0));
}

// A tiny "click a row…" affordance so the drill-down is discoverable.
function withDrillHint(body: Node, show: boolean): Node {
  if (!show) return body;
  return h(
    "div",
    {},
    body,
    h("div", { class: "drill-hint" }, "Click a row to see the captures behind it →"),
  );
}

function dopamineCard(report: Report): HTMLElement {
  const colorByLevel: Record<string, string> = {
    low: "--dopamine-low",
    medium: "--dopamine-medium",
    high: "--dopamine-high",
  };
  const bars = barList(
    report.dopamine.map((d) => ({
      label: d.level.toUpperCase(),
      value: d.cnt,
      display: `${d.pct}%`,
      colorVar: colorByLevel[d.level] ?? "--accent",
    })),
  );
  return card("Dopamine load", wrapBars(bars, report.dopamine.every((d) => d.cnt === 0)));
}

function alertsCard(report: Report): HTMLElement {
  if (report.alerts.total === 0) {
    return card(
      "Discipline alerts",
      h("div", { class: "good-note" }, "No discipline alerts in this range. Clean run. ✦"),
    );
  }
  const bars = barList(
    report.alerts.offenders.slice(0, 6).map((o) => ({
      label: o.app,
      value: o.count,
      display: `${o.count}`,
      colorVar: "--cat-distraction",
    })),
  );
  const note = report.alerts.peak_window
    ? h("div", { class: "card-note" }, `Most alerts around ${report.alerts.peak_window}.`)
    : null;
  return card("Discipline alerts", h("div", {}, bars, note));
}

function insightsCard(report: Report): HTMLElement {
  const ins = report.insights;
  const items: HTMLElement[] = [];
  if (ins.peak_focus_hours) {
    items.push(
      insightLine("▲", `Sharpest around ${ins.peak_focus_hours.window}`, `focus ${ins.peak_focus_hours.avg_focus}`),
    );
  }
  if (ins.worst_hours) {
    items.push(
      insightLine("🔻", `Dips around ${ins.worst_hours.window}`, `focus ${ins.worst_hours.avg_focus}`),
    );
  }
  if (ins.morning_vs_afternoon) {
    const m = ins.morning_vs_afternoon;
    items.push(
      insightLine("☀", `More focused in the ${m.more_focused}`, `${m.delta_pct}% delta`),
    );
  }
  const health = report.health;
  if (health.longest_stretch_str) {
    items.push(insightLine("∞", "Longest unbroken stretch", health.longest_stretch_str));
  }
  if (health.avg_session_len_str) {
    items.push(insightLine("◷", "Average session length", health.avg_session_len_str));
  }
  if (health.late_night_count > 0) {
    items.push(insightLine("☾", "Late-night snapshots", `${health.late_night_count}`));
  }
  if (items.length === 0) {
    items.push(h("div", { class: "card-note" }, "Not enough data yet for insights."));
  }
  return card("Insights", h("div", { class: "insight-list" }, ...items));
}

function insightLine(icon: string, text: string, value: string): HTMLElement {
  return h(
    "div",
    { class: "insight-row" },
    h("span", { class: "insight-icon" }, icon),
    h("span", { class: "insight-text" }, text),
    h("span", { class: "insight-value" }, value),
  );
}

// ── Timeline: the auditable, per-capture history ──────────────────────────────
// Aggregates can hide a wrong reading; this scrollable log shows exactly what the
// model reported for each snapshot — the view where a bad/repeated entry is
// obvious at a glance. Capped server-side; we show the most recent first.
const TIMELINE_VISIBLE = 40;

function timelineCard(report: Report): HTMLElement {
  const entries = report.timeline;
  const note =
    report.dropped_frames > 0
      ? h(
          "span",
          { class: "timeline-dropped", title: "Captures the model couldn't read (e.g. blank frames) — excluded from analytics" },
          `${report.dropped_frames} dropped`,
        )
      : null;

  const head = h(
    "div",
    { class: "timeline-head" },
    h("h2", { class: "card-title" }, "Activity timeline"),
    h(
      "span",
      { class: "timeline-meta" },
      note,
      h("span", { class: "timeline-count" }, `${entries.length} captures`),
    ),
  );

  if (entries.length === 0) {
    return h(
      "section",
      { class: "card timeline-card" },
      head,
      h("div", { class: "card-note" }, "No captures in this range."),
    );
  }

  const rows = entries.slice(0, TIMELINE_VISIBLE).map(timelineRow);
  const more =
    entries.length > TIMELINE_VISIBLE
      ? h(
          "div",
          { class: "timeline-more" },
          `+ ${entries.length - TIMELINE_VISIBLE} earlier captures`,
        )
      : null;

  return h(
    "section",
    { class: "card timeline-card" },
    head,
    h("div", { class: "timeline" }, ...rows),
    more,
  );
}

function timelineRow(e: TimelineEntry): HTMLElement {
  const focusTone = e.focus_score >= 60 ? "good" : e.focus_score >= 40 ? "warn" : "bad";
  const label = CATEGORY_LABELS[e.category] ?? e.category;
  return h(
    "div",
    { class: `tl-row${e.alert ? " tl-alert" : ""}` },
    h("span", { class: "tl-time" }, e.clock),
    h("span", { class: "tl-cat-dot", style: `background:var(--cat-${e.category})`, title: label }),
    h(
      "div",
      { class: "tl-body" },
      h(
        "div",
        { class: "tl-line" },
        h("span", { class: "tl-activity" }, e.activity),
        e.app_name && e.app_name !== "—"
          ? h("span", { class: "tl-app" }, e.app_name)
          : null,
      ),
      e.details ? h("div", { class: "tl-detail" }, e.details) : null,
    ),
    h("span", { class: `tl-focus tone-${focusTone}`, title: "Focus score" }, `${e.focus_score}`),
  );
}

async function renderStreaks(): Promise<void> {
  try {
    const streaks = await fetchStreaks();
    const host = must("#streaks");
    mount(
      host,
      h(
        "div",
        { class: "streak-head" },
        h("span", {}, "Focus streak"),
        h(
          "span",
          { class: "streak-nums" },
          `current ${streaks.current_streak}d · best ${streaks.longest_streak}d`,
        ),
      ),
      h("div", { class: "heat-strip" }, heatStrip(streaks.days, { max: 90 })),
    );
  } catch {
    /* streaks are non-critical; ignore */
  }
}

// ── Live status panel ───────────────────────────────────────────────────────
async function refreshStatus(): Promise<void> {
  try {
    const status = await fetchStatus();
    renderStatus(status);
  } catch {
    renderStatusUnavailable();
  }
}

function renderStatus(s: Status): void {
  const dot = must<HTMLElement>("#status-dot");
  const text = must<HTMLElement>("#status-text");
  const detail = must<HTMLElement>("#status-detail");

  let cls = "off";
  let label = "Daemon stopped";
  if (s.running && s.paused) {
    cls = "paused";
    label = `Paused · ${s.state}`;
  } else if (s.running) {
    cls = "on";
    label = "Tracking";
  } else if (!s.stale && s.state === "starting") {
    cls = "on";
    label = "Starting…";
  }
  dot.className = `status-dot ${cls}`;
  text.textContent = label;

  const bits: string[] = [];
  if (s.running) {
    bits.push(`last capture ${relativeTime(s.last_capture_at)}`);
    if (!s.paused && s.next_capture_eta) bits.push(`next ~${shortTime(s.next_capture_eta)}`);
    bits.push(`${s.snapshots_this_session} this session`);
  } else {
    bits.push(`last seen ${relativeTime(s.updated_at)}`);
  }
  detail.textContent = bits.join("  ·  ");

  renderKeyRing(s);
}

function renderKeyRing(s: Status): void {
  const host = must("#keyring");
  if (!s.key_stats || s.key_stats.length === 0) {
    mount(
      host,
      h("div", { class: "keyring-head" }, h("span", {}, "API keys"), h("span", {}, "—")),
    );
    return;
  }
  const rows = s.key_stats.map((k) => {
    const cooling = k.cooling_down_for > 0;
    return h(
      "div",
      { class: `key-row ${cooling ? "cooling" : "ready"}` },
      h("span", { class: "key-dot" }),
      h("span", { class: "key-label" }, k.label),
      h("span", { class: "key-stats" }, `${k.successes}✓ ${k.failures}✗`),
      h(
        "span",
        { class: "key-state" },
        cooling ? `cooling ${Math.ceil(k.cooling_down_for)}s` : "ready",
      ),
    );
  });
  mount(
    host,
    h(
      "div",
      { class: "keyring-head" },
      h("span", {}, "API key rotation"),
      h("span", { class: "keyring-count" }, `${s.keys_available}/${s.keys_total} ready`),
    ),
    h("div", { class: "key-list" }, ...rows),
  );
}

function renderStatusUnavailable(): void {
  must<HTMLElement>("#status-dot").className = "status-dot off";
  must<HTMLElement>("#status-text").textContent = "Status unavailable";
  must<HTMLElement>("#status-detail").textContent = "";
}

// ── Drill-down modal: the real captures behind one activity / app ─────────────
// This is the answer to "what is 'idle or screen…' actually?" — clicking a row
// opens the individual snapshots that were summed into it: the real screenshots,
// the full (untruncated) activity + details text, and a plain explanation of how
// the minutes were estimated (count × per-capture interval).
async function openCaptures(
  selector: { activity: string } | { app: string },
  title: string,
): Promise<void> {
  const overlay = ensureModal();
  const bodyHost = must<HTMLElement>("#modal-body");
  must<HTMLElement>("#modal-title").textContent = title || "(untitled)";
  mount(bodyHost, h("div", { class: "card-note" }, "Loading captures…"));
  overlay.classList.add("open");
  document.body.classList.add("modal-open");

  try {
    const data = await fetchCaptures(currentPreset, selector);
    if (data.error) {
      mount(bodyHost, h("div", { class: "card-note" }, data.error));
      return;
    }
    renderCaptures(bodyHost, data);
  } catch (err) {
    mount(
      bodyHost,
      h("div", { class: "card-note" }, err instanceof Error ? err.message : String(err)),
    );
  }
}

function renderCaptures(host: HTMLElement, data: Captures): void {
  const summary = h(
    "div",
    { class: "capture-summary" },
    h(
      "div",
      { class: "capture-summary-line" },
      h("span", { class: "capture-summary-total" }, data.hours_str),
      h("span", { class: "capture-summary-count" }, `${data.count} capture${data.count === 1 ? "" : "s"}`),
    ),
    h("p", { class: "capture-estimation" }, data.estimation),
  );

  if (data.captures.length === 0) {
    mount(host, summary, h("div", { class: "card-note" }, "No captures in this range."));
    return;
  }

  const grid = h("div", { class: "capture-grid" }, ...data.captures.map(captureCard));
  mount(host, summary, grid);
}

function captureCard(c: CaptureDetail): HTMLElement {
  const focusTone = c.focus_score >= 60 ? "good" : c.focus_score >= 40 ? "warn" : "bad";
  const shot = c.image_url
    ? (() => {
        const img = h("img", {
          class: "capture-shot",
          src: c.image_url,
          alt: `Screenshot at ${c.clock}`,
          loading: "lazy",
        });
        img.addEventListener("click", () => openLightbox(c.image_url!));
        return img;
      })()
    : h("div", { class: "capture-noshot" }, "No screenshot saved");

  const tags =
    c.tags.length > 0
      ? h("div", { class: "capture-tags" }, ...c.tags.map((t) => h("span", { class: "capture-tag" }, t)))
      : null;

  return h(
    "div",
    { class: `capture-card${c.alert ? " capture-alert" : ""}` },
    shot,
    h(
      "div",
      { class: "capture-meta" },
      h(
        "div",
        { class: "capture-head" },
        h("span", { class: "capture-when" }, `${c.day} · ${c.clock}`),
        h("span", { class: `capture-focus tone-${focusTone}`, title: "Focus score" }, `${c.focus_score}`),
      ),
      h(
        "div",
        { class: "capture-line" },
        h("span", { class: "tl-cat-dot", style: `background:var(--cat-${c.category})`, title: c.category }),
        h("span", { class: "capture-activity" }, c.activity),
      ),
      c.app_name && c.app_name !== "—" ? h("div", { class: "capture-app" }, c.app_name) : null,
      c.details ? h("div", { class: "capture-detail" }, c.details) : null,
      h(
        "div",
        { class: "capture-foot" },
        h("span", { class: "capture-mins" }, `counts as ${c.minutes} min`),
        c.monitor_index ? h("span", { class: "capture-mon" }, `monitor ${c.monitor_index}`) : null,
      ),
      tags,
    ),
  );
}

// A single, reusable modal shell created lazily and reused across opens.
function ensureModal(): HTMLElement {
  const existing = document.querySelector<HTMLElement>("#modal-overlay");
  if (existing) return existing;

  const close = h("button", { class: "modal-close", type: "button", "aria-label": "Close" }, "✕");
  close.addEventListener("click", closeModal);

  const dialog = h(
    "div",
    { class: "modal-dialog", role: "dialog", "aria-modal": "true" },
    h(
      "div",
      { class: "modal-header" },
      h("h2", { class: "modal-title", id: "modal-title" }, ""),
      close,
    ),
    h("div", { class: "modal-body", id: "modal-body" }),
  );

  const overlay = h("div", { class: "modal-overlay", id: "modal-overlay" }, dialog);
  overlay.addEventListener("click", (ev) => {
    if (ev.target === overlay) closeModal();
  });
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") closeModal();
  });
  document.body.appendChild(overlay);
  return overlay;
}

function closeModal(): void {
  const overlay = document.querySelector<HTMLElement>("#modal-overlay");
  const lightbox = document.querySelector<HTMLElement>("#lightbox");
  // If a lightbox is open, close that first (one Escape at a time).
  if (lightbox) {
    lightbox.remove();
    return;
  }
  if (overlay) overlay.classList.remove("open");
  document.body.classList.remove("modal-open");
}

function openLightbox(url: string): void {
  document.querySelector("#lightbox")?.remove();
  const img = h("img", { class: "lightbox-img", src: url, alt: "Screenshot" });
  const box = h("div", { class: "lightbox", id: "lightbox" }, img);
  box.addEventListener("click", () => box.remove());
  document.body.appendChild(box);
}

// ── Shared card shell ───────────────────────────────────────────────────────
function card(title: string, body: Node): HTMLElement {
  return h("section", { class: "card" }, h("h2", { class: "card-title" }, title), body);
}

function wrapBars(bars: DocumentFragment, empty: boolean): Node {
  if (empty) return h("div", { class: "card-note" }, "No data.");
  const wrap = h("div", { class: "bar-list" });
  wrap.appendChild(bars);
  return wrap;
}

document.addEventListener("DOMContentLoaded", main);
