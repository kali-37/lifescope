/** Typed fetch wrappers over the `/api/*` endpoints. */

import type { Captures, Report, Status, Streaks } from "./types.js";

async function getJSON<T>(url: string): Promise<T> {
  const resp = await fetch(url, { headers: { Accept: "application/json" } });
  if (!resp.ok) {
    // The API returns {error} with non-2xx for bad ranges; surface it.
    let detail = `${resp.status} ${resp.statusText}`;
    try {
      const body = (await resp.json()) as { error?: string };
      if (body.error) detail = body.error;
    } catch {
      /* ignore parse error, keep status text */
    }
    throw new Error(detail);
  }
  return (await resp.json()) as T;
}

export function fetchReport(preset: string): Promise<Report> {
  return getJSON<Report>(`/api/report?preset=${encodeURIComponent(preset)}`);
}

export function fetchStatus(): Promise<Status> {
  return getJSON<Status>("/api/status");
}

export function fetchStreaks(): Promise<Streaks> {
  return getJSON<Streaks>("/api/streaks");
}

/** Drill-down: the individual captures behind one activity or app row. */
export function fetchCaptures(
  preset: string,
  selector: { activity: string } | { app: string },
): Promise<Captures> {
  const key = "activity" in selector ? "activity" : "app";
  const value = "activity" in selector ? selector.activity : selector.app;
  const qs =
    `preset=${encodeURIComponent(preset)}` +
    `&${key}=${encodeURIComponent(value)}`;
  return getJSON<Captures>(`/api/captures?${qs}`);
}
