# Graph Report - .  (2026-06-17)

## Corpus Check
- 19 files · ~42,388 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 1113 nodes · 2935 edges · 46 communities (39 shown, 7 thin omitted)
- Extraction: 80% EXTRACTED · 20% INFERRED · 0% AMBIGUOUS · INFERRED: 589 edges (avg confidence: 0.51)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- [[_COMMUNITY_Analytics Query Builders|Analytics Query Builders]]
- [[_COMMUNITY_Frontend API & Cards (TS)|Frontend API & Cards (TS)]]
- [[_COMMUNITY_Frontend API & Cards (JS)|Frontend API & Cards (JS)]]
- [[_COMMUNITY_Storage DAO & Tests|Storage DAO & Tests]]
- [[_COMMUNITY_Date Range Parsing|Date Range Parsing]]
- [[_COMMUNITY_Database Access Layer|Database Access Layer]]
- [[_COMMUNITY_Vision JSON & Key Ring|Vision JSON & Key Ring]]
- [[_COMMUNITY_Runtime Status Heartbeat|Runtime Status Heartbeat]]
- [[_COMMUNITY_Web Server & Media Paths|Web Server & Media Paths]]
- [[_COMMUNITY_Activity Gate & Screen State|Activity Gate & Screen State]]
- [[_COMMUNITY_Core Architecture Concepts|Core Architecture Concepts]]
- [[_COMMUNITY_Monitor Capture Tests|Monitor Capture Tests]]
- [[_COMMUNITY_Report Rendering|Report Rendering]]
- [[_COMMUNITY_Domain Models|Domain Models]]
- [[_COMMUNITY_Activity Detection Probes|Activity Detection Probes]]
- [[_COMMUNITY_Focus Detector|Focus Detector]]
- [[_COMMUNITY_Vision Analysis Fixtures|Vision Analysis Fixtures]]
- [[_COMMUNITY_Wayland Capture Env|Wayland Capture Env]]
- [[_COMMUNITY_Dashboard JSON API Tests|Dashboard JSON API Tests]]
- [[_COMMUNITY_Tracker Composition Root|Tracker Composition Root]]
- [[_COMMUNITY_Tracker Capture Loop|Tracker Capture Loop]]
- [[_COMMUNITY_TypeScript Config|TypeScript Config]]
- [[_COMMUNITY_Autostart Bootstrap|Autostart Bootstrap]]
- [[_COMMUNITY_Focus Detection Tests|Focus Detection Tests]]
- [[_COMMUNITY_Screenshot Capture|Screenshot Capture]]
- [[_COMMUNITY_Settings & Validation|Settings & Validation]]
- [[_COMMUNITY_systemd Linux Service|systemd Linux Service]]
- [[_COMMUNITY_Analysis API Coercion Tests|Analysis API Coercion Tests]]
- [[_COMMUNITY_Tracker Capture Integration|Tracker Capture Integration]]
- [[_COMMUNITY_Config Env Parsing|Config Env Parsing]]
- [[_COMMUNITY_Capture & Logging Modules|Capture & Logging Modules]]
- [[_COMMUNITY_Screen DPMS State Probes|Screen DPMS State Probes]]
- [[_COMMUNITY_OpenRouter Vision Client|OpenRouter Vision Client]]
- [[_COMMUNITY_CLI Entry Points|CLI Entry Points]]
- [[_COMMUNITY_systemd Service Tests|systemd Service Tests]]
- [[_COMMUNITY_Frontend Package Manifest|Frontend Package Manifest]]
- [[_COMMUNITY_macOS LaunchAgent|macOS LaunchAgent]]
- [[_COMMUNITY_Analysis Coercion|Analysis Coercion]]
- [[_COMMUNITY_Linux Autostart Entry|Linux Autostart Entry]]
- [[_COMMUNITY_Vision Prompt Guardrails|Vision Prompt Guardrails]]
- [[_COMMUNITY_Settings from-env Tests|Settings from-env Tests]]
- [[_COMMUNITY_Fake mss Grab|Fake mss Grab]]
- [[_COMMUNITY_Status Path Helper|Status Path Helper]]
- [[_COMMUNITY_Claude Shell Script|Claude Shell Script]]
- [[_COMMUNITY_Web Dashboard Package|Web Dashboard Package]]

## God Nodes (most connected - your core abstractions)
1. `Settings` - 95 edges
2. `Analysis` - 68 edges
3. `Category` - 61 edges
4. `Dopamine` - 61 edges
5. `Snapshot` - 61 edges
6. `Session` - 53 edges
7. `MonitorCapturer` - 50 edges
8. `Tracker` - 50 edges
9. `Database` - 48 edges
10. `StatusWriter` - 46 edges

## Surprising Connections (you probably didn't know these)
- `Settings` --uses--> `Settings`  [INFERRED]
  tests/test_web_api.py → lifescope/config.py
- `KeyRing` --uses--> `OpenRouterVisionClient`  [INFERRED]
  tests/test_vision.py → lifescope/vision.py
- `OpenRouterVisionClient` --uses--> `OpenRouterVisionClient`  [INFERRED]
  tests/test_vision.py → lifescope/vision.py
- `LifeScope System Specification` --semantically_similar_to--> `LifeScope`  [INFERRED] [semantically similar]
  what_to.md → README.md
- `Tracker Core Loop` --semantically_similar_to--> `Tracker Daemon`  [INFERRED] [semantically similar]
  what_to.md → README.md

## Import Cycles
- 1-file cycle: `lifescope/tracker.py -> lifescope/tracker.py`
- 1-file cycle: `lifescope/storage/database.py -> lifescope/storage/database.py`
- 1-file cycle: `lifescope/capture.py -> lifescope/capture.py`
- 1-file cycle: `tests/test_tracker_capture.py -> tests/test_tracker_capture.py`
- 1-file cycle: `tests/conftest.py -> tests/conftest.py`

## Communities (46 total, 7 thin omitted)

### Community 0 - "Analytics Query Builders"
Cohesion: 0.05
Nodes (93): _build_alerts(), _build_apps(), _build_capture(), build_captures(), _build_daily_focus(), _build_dopamine(), _build_health(), _build_hourly_focus() (+85 more)

### Community 1 - "Frontend API & Cards (TS)"
Cohesion: 0.05
Nodes (79): fetchCaptures(), fetchReport(), fetchStatus(), fetchStreaks(), getJSON(), activitiesCard(), alertsCard(), appsCard() (+71 more)

### Community 2 - "Frontend API & Cards (JS)"
Cohesion: 0.09
Nodes (53): fetchCaptures(), fetchReport(), fetchStatus(), fetchStreaks(), getJSON(), activitiesCard(), alertsCard(), appsCard() (+45 more)

### Community 3 - "Storage DAO & Tests"
Cohesion: 0.07
Nodes (27): BaseException, A fully-analysed monitor frame — the unit stored in the ``snapshots`` table., One continuous run of the tracker daemon., Session, Snapshot, Path, Session, Snapshot (+19 more)

### Community 4 - "Date Range Parsing"
Cohesion: 0.08
Nodes (42): Analytics: turn stored snapshots into productivity reports.  * :mod:`lifescope.a, DateParseError, _fmt_day(), _human_day(), _human_span(), _month_to_number(), _parse_single_date(), Resolve CLI date selectors into a concrete, inclusive ``[start, end]`` span.  Ex (+34 more)

### Community 5 - "Database Access Layer"
Cohesion: 0.11
Nodes (18): datetime, Any, date, datetime, Session, Snapshot, _d(), Database (+10 more)

### Community 6 - "Vision JSON & Key Ring"
Cohesion: 0.09
Nodes (18): _extract_json(), Pull a JSON object out of a model response, tolerating fences/preamble., _client(), _FakeClock, KeyRing, OpenRouterVisionClient, Tests for lifescope.vision: rotation, model fallback, cooldowns, _extract_json., Build a fake requests.Response. (+10 more)

### Community 7 - "Runtime Status Heartbeat"
Cohesion: 0.09
Nodes (29): _is_stale(), _not_running(), Any, Path, A tiny, atomically-written heartbeat the dashboard reads to show liveness.  The, Local contextlib.suppress(OSError) without importing contextlib here., Atomically persist ``snapshot``; never raises (logs on failure)., Read ``status.json`` for the dashboard, tolerating missing/corrupt files.      R (+21 more)

### Community 8 - "Web Server & Media Paths"
Cohesion: 0.11
Nodes (28): BaseHTTPRequestHandler, HTTPStatus, Any, Path, Settings, _make_shot(), Path, Tests for the web server's media-path resolution (no sockets).  ``resolve_media_ (+20 more)

### Community 9 - "Activity Gate & Screen State"
Cohesion: 0.19
Nodes (31): FrameType, ActivityGate, Resolve the current :class:`ScreenState` from available system probes.      Args, What the screen is doing, ordered from "capture" to "skip"., Whether the tracker should take a screenshot in this state., ScreenState, Database, KeyRing (+23 more)

### Community 10 - "Core Architecture Concepts"
Cohesion: 0.08
Nodes (33): ActivityGate (sleep/wake pause-resume), build_report() shared report builder, MonitorCapturer, Web Dashboard, SQLite Database DAO, Interval-Weighted Time Accounting, API-Key Rotation, KeyRing (cooldown-aware round-robin) (+25 more)

### Community 11 - "Monitor Capture Tests"
Cohesion: 0.19
Nodes (23): MonitorCapturer, Captures monitors as :class:`MonitorFrame` objects.      Args:         settings:, MonkeyPatch, _FakeGrab, _FakeSct, _png_bytes(), FocusedMonitor, Path (+15 more)

### Community 12 - "Report Rendering"
Cohesion: 0.20
Nodes (29): _consecutive_runs(), _focus_glyph(), make_bar(), Render and export the report dict produced by :mod:`lifescope.analytics.queries`, Render ``report`` to ``console``.      When ``section`` is ``None`` the full rep, Return ``(current, longest)`` run lengths where ``predicate`` holds.      ``rows, Compute and render focus and discipline streaks across all data.      A *focus s, Build a fixed-width ``█``/``░`` bar for ``value`` relative to ``max_value``. (+21 more)

### Community 13 - "Domain Models"
Cohesion: 0.11
Nodes (14): Enum, Category, Dopamine, Domain models for LifeScope.  These dataclasses are the single source of truth f, How a moment of screen time is classified., Relative dopamine load of the activity., str, Snapshot (+6 more)

### Community 14 - "Activity Detection Probes"
Cohesion: 0.17
Nodes (25): default_runner(), ProbeResult, The outcome of running one detection command., Run ``cmd`` with a short timeout; never raise.      Shared by every module that, ProbeResult, Default runner that patches a live Hyprland signature into the env.      The sys, _signature_aware_runner(), FakeRunner (+17 more)

### Community 15 - "Focus Detector"
Cohesion: 0.13
Nodes (16): CommandRunner, FocusDetector, Path, Settings, Return ``path`` relative to ``root`` for tidy storage, if possible., relative_path(), FocusDetector, FocusedMonitor (+8 more)

### Community 16 - "Vision Analysis Fixtures"
Cohesion: 0.17
Nodes (19): Category, Dopamine, Analysis, Structured result returned by the vision model for a single frame., Sentinel Analysis used when the model output could not be parsed., _analysis(), Database, datetime (+11 more)

### Community 17 - "Wayland Capture Env"
Cohesion: 0.19
Nodes (19): grim_grab(), Capture a Wayland output via ``grim``; PNG bytes or ``None``.      With ``output, capture_environ(), live_hyprland_signature(), Path, Resolve a *working* Wayland/Hyprland environment for capture subprocesses.  The, The user's XDG runtime dir, falling back to ``/run/user/<uid>``., Return the signature of the running Hyprland instance, or ``None``.      Looks f (+11 more)

### Community 18 - "Dashboard JSON API Tests"
Cohesion: 0.17
Nodes (19): Database, Settings, Tests for the dashboard JSON API layer (no sockets involved)., _settings_with_data_dir(), test_bad_date_raises_apierror(), test_bad_preset_raises_apierror(), test_captures_payload_for_activity(), test_captures_payload_for_app() (+11 more)

### Community 19 - "Tracker Composition Root"
Cohesion: 0.18
Nodes (17): `lifescope track` — start the capture daemon., Start the LifeScope tracker daemon (runs until Ctrl-C / shutdown)., track(), build_database(), build_keyring(), build_tracker(), Settings, Composition root: build fully-wired LifeScope components from settings.  Keeping (+9 more)

### Community 20 - "Tracker Capture Loop"
Cohesion: 0.19
Nodes (6): make_bar(), Block until the screen is capturable. Return False if stop requested.          W, A simple unicode progress bar, e.g. ``████████░░░░``., Owns the capture → analyse → store loop for one daemon run., Run the loop until stopped. Blocks the calling thread., Tracker

### Community 21 - "TypeScript Config"
Cohesion: 0.11
Nodes (17): compilerOptions, declaration, forceConsistentCasingInFileNames, lib, module, moduleResolution, noFallthroughCasesInSwitch, noImplicitReturns (+9 more)

### Community 22 - "Autostart Bootstrap"
Cohesion: 0.16
Nodes (17): bootstrap(), install_autostart(), _install_windows(), First-run bootstrap and cross-platform autostart installer for LifeScope.  This, Set the HKCU Run registry value and return the command string., Remove both the systemd user service and any ``.desktop`` entry., Delete the HKCU Run value. Return True if it existed., Install a per-user autostart entry that runs ``python -m <module> track``. (+9 more)

### Community 23 - "Focus Detection Tests"
Cohesion: 0.24
Nodes (15): _detector(), FakeRunner, _hypr(), FocusDetector, ProbeResult, Tests for focused-monitor detection.  ``FocusDetector`` shells out to ``hyprctl, A scriptable command runner keyed by the first arg of each command., test_default_scale_when_absent() (+7 more)

### Community 24 - "Screenshot Capture"
Cohesion: 0.21
Nodes (11): Image, _is_blank(), datetime, MonitorFrame, Capture only the focused monitor — the screen the user is on.          Priority, One grim capture → decoded, blank-screened, encoded frame (or None)., Capture exactly one monitor through ``mss`` (focused match or primary)., Capture each connected monitor. Returns one frame per monitor.          Failures (+3 more)

### Community 25 - "Settings & Validation"
Cohesion: 0.23
Nodes (8): Create the data/screenshot directories if missing (idempotent)., Immutable runtime configuration, hydrated from the environment., Settings, KeyRing, Session, Settings, _base_kwargs(), TestValidate

### Community 26 - "systemd Linux Service"
Cohesion: 0.18
Nodes (16): _environment_lines(), install_service(), systemd **user** service management for the LifeScope tracker (Linux).  Why a *u, ``Environment=`` lines for the graphical vars present at install time., Run ``systemctl --user <args>``; return (ok, combined output)., Write, enable, and (optionally) start the systemd user service.      Returns the, Stop, disable, and remove the systemd user service. True if one existed., # NOTE: HYPRLAND_INSTANCE_SIGNATURE is deliberately NOT pinned here — it changes (+8 more)

### Community 28 - "Tracker Capture Integration"
Cohesion: 0.24
Nodes (12): FakeCapturer, FakeVision, _frame(), datetime, MonitorFrame, Path, Tracker capture integration: one snapshot per tick from the active monitor.  Exe, Records which capture method the tracker invoked and returns N frames. (+4 more)

### Community 29 - "Config Env Parsing"
Cohesion: 0.23
Nodes (7): _env_bool(), _env_int(), _env_str(), Central, typed configuration for LifeScope.  All tunable values live here and ar, Build settings from process env + ``.env`` (env vars win)., Tests for lifescope.config: env parsing helpers, overrides, and validation., TestEnvHelpers

### Community 30 - "Capture & Logging Modules"
Cohesion: 0.20
Nodes (10): Screen-state detection — the gate that pauses capture when nobody is there.  The, _match_focused_index(), FocusedMonitor, Screenshot capture — the focused monitor, or every monitor.  Two capture strateg, Index into ``mss`` ``monitors`` for the focused output (else primary = 0)., Which monitor is the user actually looking at right now?  LifeScope captures onl, get_logger(), Logging configuration for LifeScope.  Uses the stdlib ``logging`` module with a (+2 more)

### Community 31 - "Screen DPMS State Probes"
Cohesion: 0.14
Nodes (9): _as_bool(), _parse_kv(), Return the screen's current state (best-effort, fails open to ACTIVE)., Parse ``LockedHint`` / ``IdleHint`` from ``loginctl show-session``., True only if a probe *positively* reports every display powered off., Per-monitor DPMS via ``hyprctl monitors -j``.          Returns True if every ena, X11 DPMS state via ``xset q``. ``None`` when unavailable., Parse ``key=value`` lines (the ``loginctl -p`` output format). (+1 more)

### Community 32 - "OpenRouter Vision Client"
Cohesion: 0.20
Nodes (8): ApiKey, _Attempt, _Attempt, _classify(), Analysis, OpenRouter vision client with key rotation and model fallback.  :class:`OpenRout, Map a non-200 HTTP status to a failed :class:`_Attempt` with a key penalty., Analyse a single base64 JPEG frame; always returns an Analysis.

### Community 33 - "CLI Entry Points"
Cohesion: 0.18
Nodes (8): dashboard(), ``lifescope dashboard`` — serve the local web dashboard., Serve the LifeScope web dashboard (Ctrl-C to stop)., main(), LifeScope command-line interface.  ``lifescope`` is a small Click group with thr, LifeScope — see how you actually spend your time., LifeScope — AI productivity intelligence system.  LifeScope periodically screens, Enable ``python -m lifescope`` as an alias for the ``lifescope`` CLI.

### Community 34 - "systemd Service Tests"
Cohesion: 0.20
Nodes (4): Path, Tests for the systemd user-service rendering (no real systemctl calls)., test_unit_path_defaults_to_home_config(), test_unit_path_respects_xdg_config_home()

### Community 35 - "Frontend Package Manifest"
Cohesion: 0.20
Nodes (9): description, devDependencies, typescript, name, private, scripts, build, watch (+1 more)

### Community 36 - "macOS LaunchAgent"
Cohesion: 0.22
Nodes (10): _install_macos(), _launch_agent_plist(), _macos_launch_agent_path(), Write the LaunchAgent plist, try ``launchctl load``, return its path., Unload + remove the LaunchAgent plist. Return True if one existed., Best-effort ``launchctl load/unload``; never raise if it is unavailable., Return the LaunchAgent plist path for the current user., Render a macOS LaunchAgent plist for the tracker daemon. (+2 more)

### Community 37 - "Analysis Coercion"
Cohesion: 0.28
Nodes (5): _clamp_score(), Any, Flatten to a dict matching the ``snapshots`` table columns., Best-effort coercion of a model-returned string to a Category., Build a validated Analysis from the model's JSON payload.

### Community 38 - "Linux Autostart Entry"
Cohesion: 0.28
Nodes (9): _desktop_entry(), _install_linux(), _linux_autostart_path(), Path, Install Linux autostart, preferring a supervised systemd user service.      Retu, Remove the autostart ``.desktop`` file. Return True if one existed., Return the XDG autostart ``.desktop`` path for the current user., Render a freedesktop.org Desktop Entry that runs the tracker daemon. (+1 more)

## Knowledge Gaps
- **56 isolated node(s):** `claude_script.sh script`, `Path`, `Path`, `name`, `version` (+51 more)
  These have ≤1 connection - possible missing edges or undocumented components.
- **7 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Settings` connect `Settings & Validation` to `Date Range Parsing`, `Runtime Status Heartbeat`, `Web Server & Media Paths`, `Activity Gate & Screen State`, `Monitor Capture Tests`, `Domain Models`, `Focus Detector`, `Dashboard JSON API Tests`, `Tracker Composition Root`, `Tracker Capture Loop`, `Autostart Bootstrap`, `Screenshot Capture`, `Tracker Capture Integration`, `Config Env Parsing`, `Capture & Logging Modules`, `OpenRouter Vision Client`, `Linux Autostart Entry`, `Settings from-env Tests`, `Fake mss Grab`, `Status Path Helper`?**
  _High betweenness centrality (0.196) - this node is a cross-community bridge._
- **Why does `Database` connect `Database Access Layer` to `Analytics Query Builders`, `Storage DAO & Tests`, `Date Range Parsing`, `Runtime Status Heartbeat`, `Web Server & Media Paths`, `Activity Gate & Screen State`, `Report Rendering`, `Vision Analysis Fixtures`, `Dashboard JSON API Tests`, `Tracker Composition Root`, `Tracker Capture Integration`?**
  _High betweenness centrality (0.104) - this node is a cross-community bridge._
- **Why does `OpenRouterVisionClient` connect `Activity Gate & Screen State` to `OpenRouter Vision Client`, `Vision JSON & Key Ring`, `Vision Analysis Fixtures`, `Tracker Composition Root`, `Tracker Capture Loop`, `Settings & Validation`?**
  _High betweenness centrality (0.064) - this node is a cross-community bridge._
- **Are the 69 inferred relationships involving `Settings` (e.g. with `ApiKey` and `_Attempt`) actually correct?**
  _`Settings` has 69 INFERRED edges - model-reasoned connections that need verification._
- **Are the 55 inferred relationships involving `Analysis` (e.g. with `ApiKey` and `_Attempt`) actually correct?**
  _`Analysis` has 55 INFERRED edges - model-reasoned connections that need verification._
- **Are the 50 inferred relationships involving `Category` (e.g. with `Category` and `Dopamine`) actually correct?**
  _`Category` has 50 INFERRED edges - model-reasoned connections that need verification._
- **Are the 50 inferred relationships involving `Dopamine` (e.g. with `Category` and `Dopamine`) actually correct?**
  _`Dopamine` has 50 INFERRED edges - model-reasoned connections that need verification._