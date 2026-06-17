/**
 * TypeScript mirror of the JSON contracts served by `lifescope/web/api.py`.
 *
 * These interfaces are the single source of truth for the shapes the frontend
 * consumes. They must stay in lock-step with `build_report()` (queries.py) and
 * the `*_payload` functions in api.py.
 */

export interface ReportMeta {
  label: string;
  start: string;
  end: string;
  kind: string;
}

export interface Overview {
  total_minutes: number;
  hours_str: string;
  screenshots: number;
  monitors: number;
  avg_focus: number;
  sessions: number;
}

export interface TimeBreakdownRow {
  category: string;
  minutes: number;
  hours_str: string;
  pct: number;
  cnt: number;
}

export interface DopamineRow {
  level: string;
  cnt: number;
  minutes: number;
  pct: number;
}

export interface DailyFocusRow {
  date: string;
  weekday: string;
  avg_focus: number;
  alerts: number;
  cnt: number;
}

export interface HourlyFocusRow {
  hour: number;
  avg_focus: number;
  minutes: number;
}

export interface ActivityRow {
  activity: string;
  minutes: number;
  hours_str: string;
  avg_focus: number;
  cnt: number;
}

export interface AppRow {
  app_name: string;
  minutes: number;
  hours_str: string;
  avg_focus: number;
  cnt: number;
}

export interface AlertOffender {
  app: string;
  count: number;
  pct: number;
}

export interface Alerts {
  total: number;
  offenders: AlertOffender[];
  peak_window: string | null;
}

export interface FocusWindow {
  window: string;
  avg_focus: number;
  hours: number[];
}

export interface Insights {
  peak_focus_hours: FocusWindow | null;
  worst_hours: FocusWindow | null;
  morning_vs_afternoon: {
    morning_avg: number;
    afternoon_avg: number;
    delta_pct: number;
    more_focused: string;
  } | null;
}

export interface Health {
  sessions_per_day: number | null;
  avg_session_len: number | null;
  avg_session_len_str: string | null;
  late_night_count: number;
  longest_stretch: number | null;
  longest_stretch_str: string | null;
}

export interface TimelineEntry {
  timestamp: string;
  clock: string;
  activity: string;
  category: string;
  dopamine_level: string;
  focus_score: number;
  app_name: string;
  details: string;
  alert: boolean;
  minutes: number;
}

/** One individual capture in a drill-down (the evidence behind an aggregate). */
export interface CaptureDetail {
  timestamp: string;
  clock: string;
  day: string;
  activity: string;
  category: string;
  dopamine_level: string;
  focus_score: number;
  app_name: string;
  details: string;
  alert: boolean;
  minutes: number;
  monitor_index: number;
  tags: string[];
  image_url: string | null;
}

/** The /api/captures response: captures behind one activity or app, + summary. */
export interface Captures {
  label: string;
  kind: string;
  count: number;
  total_minutes: number;
  hours_str: string;
  estimation: string;
  captures: CaptureDetail[];
  error?: string;
}

export interface Report {
  meta: ReportMeta;
  overview: Overview;
  time_breakdown: TimeBreakdownRow[];
  dopamine: DopamineRow[];
  daily_focus: DailyFocusRow[];
  hourly_focus: HourlyFocusRow[];
  top_activities: ActivityRow[];
  apps: AppRow[];
  alerts: Alerts;
  health: Health;
  insights: Insights;
  timeline: TimelineEntry[];
  dropped_frames: number;
  discipline_score: number;
  presets: string[];
  error?: string;
}

export interface KeyStat {
  key: string;
  label: string;
  successes: number;
  failures: number;
  cooling_down_for: number;
}

export interface Status {
  state: string;
  running: boolean;
  paused: boolean;
  stale: boolean;
  pid: number | null;
  session_id: string | null;
  started_at: string | null;
  updated_at: string | null;
  last_capture_at: string | null;
  next_capture_eta: string | null;
  interval_minutes: number;
  snapshots_this_session: number;
  monitors: number;
  keys_total: number;
  keys_available: number;
  key_stats: KeyStat[];
}

export interface StreaksDay {
  date: string;
  avg_focus: number;
  alerts: number;
}

export interface Streaks {
  days: StreaksDay[];
  current_streak: number;
  longest_streak: number;
}
