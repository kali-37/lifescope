/**
 * Hand-rolled SVG charts — no chart library, no canvas.
 *
 * Every chart is a pure function from data to an `SVGElement`, sized by a
 * `viewBox` so the CSS controls actual pixels (the charts scale fluidly). Colors
 * come from CSS custom properties so the single theme in `styles.css` drives
 * everything.
 */

import { svg } from "./dom.js";

export interface Segment {
  label: string;
  value: number;
  colorVar: string; // e.g. "--cat-deep_work"
}

/** A donut chart. Renders a centered headline + sub-label in the hole. */
export function donut(
  segments: Segment[],
  opts: { headline: string; sub: string },
): SVGElement {
  const size = 180;
  const stroke = 26;
  const radius = (size - stroke) / 2;
  const cx = size / 2;
  const cy = size / 2;
  const circumference = 2 * Math.PI * radius;
  const total = segments.reduce((acc, s) => acc + s.value, 0);

  const root = svg("svg", {
    viewBox: `0 0 ${size} ${size}`,
    class: "chart-donut",
    role: "img",
  });

  // Track ring.
  root.appendChild(
    svg("circle", {
      cx,
      cy,
      r: radius,
      fill: "none",
      stroke: "var(--surface-3)",
      "stroke-width": stroke,
    }),
  );

  let offset = 0;
  if (total > 0) {
    for (const seg of segments) {
      if (seg.value <= 0) continue;
      const frac = seg.value / total;
      const dash = frac * circumference;
      const arc = svg("circle", {
        cx,
        cy,
        r: radius,
        fill: "none",
        stroke: `var(${seg.colorVar})`,
        "stroke-width": stroke,
        "stroke-dasharray": `${dash} ${circumference - dash}`,
        "stroke-dashoffset": -offset,
        transform: `rotate(-90 ${cx} ${cy})`,
        "stroke-linecap": "butt",
      });
      arc.appendChild(svg("title", {}, `${seg.label}: ${Math.round(frac * 100)}%`));
      root.appendChild(arc);
      offset += dash;
    }
  }

  root.appendChild(
    svg(
      "text",
      { x: cx, y: cy - 4, "text-anchor": "middle", class: "donut-headline" },
      opts.headline,
    ),
  );
  root.appendChild(
    svg(
      "text",
      { x: cx, y: cy + 16, "text-anchor": "middle", class: "donut-sub" },
      opts.sub,
    ),
  );
  return root;
}

export interface BarRow {
  label: string;
  value: number;
  display: string; // pre-formatted value text (e.g. "2h 10m")
  colorVar?: string;
  focus?: number; // optional 0..100 to tint the row
  onClick?: () => void; // when set, the row becomes clickable (drill-down)
}

/**
 * A horizontal bar list rendered as plain HTML/CSS (not SVG) so labels wrap and
 * stay accessible. Returns a DocumentFragment of `.bar-row` nodes. Rows with an
 * `onClick` render as keyboard-accessible buttons so they can open a drill-down.
 */
export function barList(rows: BarRow[], opts: { colorVar?: string } = {}): DocumentFragment {
  const frag = document.createDocumentFragment();
  const max = Math.max(1, ...rows.map((r) => r.value));
  for (const row of rows) {
    const pct = Math.round((row.value / max) * 100);
    const colorVar = row.colorVar ?? opts.colorVar ?? "--accent";

    const fill = document.createElement("div");
    fill.className = "bar-fill";
    fill.style.width = `${pct}%`;
    fill.style.background = `var(${colorVar})`;

    const track = document.createElement("div");
    track.className = "bar-track";
    track.appendChild(fill);

    const label = document.createElement("span");
    label.className = "bar-label";
    label.textContent = row.label;

    const value = document.createElement("span");
    value.className = "bar-value";
    value.textContent = row.display;

    let el: HTMLElement;
    if (row.onClick) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "bar-row bar-row-clickable";
      btn.title = `See the captures behind “${row.label}”`;
      btn.addEventListener("click", row.onClick);
      el = btn;
    } else {
      el = document.createElement("div");
      el.className = "bar-row";
    }
    el.appendChild(label);
    el.appendChild(track);
    el.appendChild(value);
    frag.appendChild(el);
  }
  return frag;
}

/**
 * An hourly focus chart: a smooth area for focus score (0..100) across 0..23h,
 * with faint columns for time spent. Missing hours render as gaps.
 */
export function hourlyChart(
  hours: { hour: number; avg_focus: number; minutes: number }[],
): SVGElement {
  const width = 720;
  const height = 220;
  const padL = 32;
  const padR = 12;
  const padT = 16;
  const padB = 28;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;

  const byHour = new Map(hours.map((h) => [h.hour, h]));
  const maxMinutes = Math.max(1, ...hours.map((h) => h.minutes));

  const xOf = (hour: number) => padL + (hour / 23) * plotW;
  const yOf = (focus: number) => padT + (1 - focus / 100) * plotH;

  const root = svg("svg", {
    viewBox: `0 0 ${width} ${height}`,
    class: "chart-hourly",
    preserveAspectRatio: "none",
    role: "img",
  });

  // Horizontal gridlines at 0/25/50/75/100 focus.
  for (const level of [0, 25, 50, 75, 100]) {
    const y = yOf(level);
    root.appendChild(
      svg("line", {
        x1: padL,
        y1: y,
        x2: width - padR,
        y2: y,
        stroke: "var(--surface-3)",
        "stroke-width": 1,
      }),
    );
    root.appendChild(
      svg(
        "text",
        { x: padL - 6, y: y + 3, "text-anchor": "end", class: "axis-label" },
        String(level),
      ),
    );
  }

  // Minute columns (faint).
  for (const h of hours) {
    const colH = (h.minutes / maxMinutes) * plotH;
    root.appendChild(
      svg("rect", {
        x: xOf(h.hour) - 6,
        y: padT + plotH - colH,
        width: 12,
        height: colH,
        rx: 2,
        fill: "var(--surface-3)",
        opacity: 0.6,
      }),
    );
  }

  // Focus line + area, over the hours that actually have data, in order.
  const present = [...byHour.values()].sort((a, b) => a.hour - b.hour);
  if (present.length > 0) {
    const linePts = present.map((h) => `${xOf(h.hour)},${yOf(h.avg_focus)}`).join(" ");
    const first = present[0];
    const last = present[present.length - 1];
    const areaPts =
      `${xOf(first.hour)},${padT + plotH} ` +
      linePts +
      ` ${xOf(last.hour)},${padT + plotH}`;

    root.appendChild(
      svg("polygon", { points: areaPts, fill: "var(--accent)", opacity: 0.14 }),
    );
    root.appendChild(
      svg("polyline", {
        points: linePts,
        fill: "none",
        stroke: "var(--accent)",
        "stroke-width": 2.5,
        "stroke-linejoin": "round",
        "stroke-linecap": "round",
      }),
    );
    for (const h of present) {
      const dot = svg("circle", {
        cx: xOf(h.hour),
        cy: yOf(h.avg_focus),
        r: 3.5,
        fill: "var(--accent)",
      });
      dot.appendChild(svg("title", {}, `${label12(h.hour)}: focus ${h.avg_focus}`));
      root.appendChild(dot);
    }
  }

  // X axis labels every 3 hours.
  for (let hour = 0; hour <= 23; hour += 3) {
    root.appendChild(
      svg(
        "text",
        { x: xOf(hour), y: height - 8, "text-anchor": "middle", class: "axis-label" },
        label12(hour),
      ),
    );
  }
  return root;
}

export interface DailyTrendDay {
  date: string;
  weekday: string;
  avg_focus: number;
  alerts: number;
}

/**
 * A daily focus trend: one vertical bar per day (height = avg focus), tinted
 * green/amber by a 60-focus threshold, with a small marker above days that had
 * discipline alerts. Surfaces the already-computed `daily_focus` series that the
 * dashboard otherwise never showed.
 */
export function dailyTrend(days: DailyTrendDay[]): SVGElement {
  const width = 720;
  const height = 200;
  const padL = 30;
  const padR = 12;
  const padT = 18;
  const padB = 30;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;
  const good = 60;

  const root = svg("svg", {
    viewBox: `0 0 ${width} ${height}`,
    class: "chart-trend",
    preserveAspectRatio: "none",
    role: "img",
  });

  // Gridlines + focus axis labels at 0/50/100.
  for (const level of [0, 50, 100]) {
    const y = padT + (1 - level / 100) * plotH;
    root.appendChild(
      svg("line", {
        x1: padL, y1: y, x2: width - padR, y2: y,
        stroke: "var(--surface-3)", "stroke-width": 1,
      }),
    );
    root.appendChild(
      svg("text", { x: padL - 6, y: y + 3, "text-anchor": "end", class: "axis-label" },
        String(level)),
    );
  }

  if (days.length === 0) return root;

  const slotW = plotW / days.length;
  const barW = Math.min(34, slotW * 0.6);

  days.forEach((day, i) => {
    const cx = padL + slotW * (i + 0.5);
    const focus = Math.max(0, Math.min(100, day.avg_focus));
    const barH = (focus / 100) * plotH;
    const y = padT + plotH - barH;
    const colorVar = focus >= good ? "--good" : "--warn";

    const bar = svg("rect", {
      x: cx - barW / 2, y, width: barW, height: barH, rx: 4,
      fill: `var(${colorVar})`, opacity: 0.85,
    });
    bar.appendChild(
      svg("title", {}, `${day.weekday} ${day.date}: focus ${day.avg_focus}` +
        (day.alerts ? ` · ${day.alerts} alert${day.alerts === 1 ? "" : "s"}` : "")),
    );
    root.appendChild(bar);

    // Alert marker dot above the bar.
    if (day.alerts > 0) {
      root.appendChild(
        svg("circle", { cx, cy: Math.max(padT + 4, y - 7), r: 3, fill: "var(--bad)" }),
      );
    }

    // Day label (weekday) along the x-axis.
    root.appendChild(
      svg("text", { x: cx, y: height - 10, "text-anchor": "middle", class: "axis-label" },
        day.weekday.slice(0, 3)),
    );
  });

  return root;
}

/** A compact GitHub-style focus heatmap strip (one cell per day). */
export function heatStrip(
  days: { date: string; avg_focus: number }[],
  opts: { max?: number } = {},
): DocumentFragment {
  const frag = document.createDocumentFragment();
  const recent = days.slice(-opts.max! || -90);
  for (const day of recent) {
    const cell = document.createElement("div");
    cell.className = "heat-cell";
    cell.style.background = focusColor(day.avg_focus);
    cell.title = `${day.date}: focus ${day.avg_focus}`;
    frag.appendChild(cell);
  }
  return frag;
}

function focusColor(focus: number): string {
  if (focus <= 0) return "var(--surface-3)";
  const t = Math.min(1, focus / 100);
  const alpha = 0.2 + t * 0.8;
  return `color-mix(in srgb, var(--accent) ${Math.round(alpha * 100)}%, transparent)`;
}

function label12(hour: number): string {
  const suffix = hour < 12 ? "a" : "p";
  const base = hour % 12 || 12;
  return `${base}${suffix}`;
}
