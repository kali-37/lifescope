/** Typed fetch wrappers over the `/api/*` endpoints. */
async function getJSON(url) {
    const resp = await fetch(url, { headers: { Accept: "application/json" } });
    if (!resp.ok) {
        // The API returns {error} with non-2xx for bad ranges; surface it.
        let detail = `${resp.status} ${resp.statusText}`;
        try {
            const body = (await resp.json());
            if (body.error)
                detail = body.error;
        }
        catch {
            /* ignore parse error, keep status text */
        }
        throw new Error(detail);
    }
    return (await resp.json());
}
export function fetchReport(preset) {
    return getJSON(`/api/report?preset=${encodeURIComponent(preset)}`);
}
export function fetchStatus() {
    return getJSON("/api/status");
}
export function fetchStreaks() {
    return getJSON("/api/streaks");
}
/** Drill-down: the individual captures behind one activity or app row. */
export function fetchCaptures(preset, selector) {
    const key = "activity" in selector ? "activity" : "app";
    const value = "activity" in selector ? selector.activity : selector.app;
    const qs = `preset=${encodeURIComponent(preset)}` +
        `&${key}=${encodeURIComponent(value)}`;
    return getJSON(`/api/captures?${qs}`);
}
