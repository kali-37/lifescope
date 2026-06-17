/**
 * Tiny, dependency-free DOM helpers.
 *
 * A hyperscript-style `h()` and an `svg()` variant keep the rest of the code
 * declarative without pulling in a framework. Both escape text content by
 * construction (we only ever set `textContent`, never `innerHTML`, for data).
 */
const SVG_NS = "http://www.w3.org/2000/svg";
/** Create an HTML element with attributes and children. */
export function h(tag, attrs = {}, ...children) {
    const el = document.createElement(tag);
    applyAttrs(el, attrs);
    appendChildren(el, children);
    return el;
}
/** Create an SVG element with attributes and children. */
export function svg(tag, attrs = {}, ...children) {
    const el = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs)) {
        if (v === undefined || v === null || v === false)
            continue;
        el.setAttribute(k, String(v));
    }
    appendChildren(el, children);
    return el;
}
function applyAttrs(el, attrs) {
    for (const [k, v] of Object.entries(attrs)) {
        if (v === undefined || v === null || v === false)
            continue;
        if (k === "class")
            el.className = String(v);
        else if (k === "text")
            el.textContent = String(v);
        else if (k.startsWith("data-"))
            el.setAttribute(k, String(v));
        else
            el.setAttribute(k, String(v));
    }
}
function appendChildren(el, children) {
    for (const child of children) {
        if (child === null || child === undefined || child === false)
            continue;
        el.appendChild(typeof child === "string" ? document.createTextNode(child) : child);
    }
}
/** Replace all children of `parent` with `nodes`. */
export function mount(parent, ...nodes) {
    parent.replaceChildren();
    appendChildren(parent, nodes);
}
/** `document.querySelector` that throws if the element is missing (fail fast). */
export function must(selector) {
    const el = document.querySelector(selector);
    if (!el)
        throw new Error(`Required element not found: ${selector}`);
    return el;
}
/** Format an ISO timestamp as a short local time, or "—" when absent. */
export function shortTime(iso) {
    if (!iso)
        return "—";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime()))
        return "—";
    return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}
/** "3m ago" / "just now" relative time from an ISO timestamp. */
export function relativeTime(iso) {
    if (!iso)
        return "never";
    const then = new Date(iso).getTime();
    if (Number.isNaN(then))
        return "never";
    const secs = Math.max(0, Math.round((Date.now() - then) / 1000));
    if (secs < 10)
        return "just now";
    if (secs < 60)
        return `${secs}s ago`;
    const mins = Math.round(secs / 60);
    if (mins < 60)
        return `${mins}m ago`;
    const hrs = Math.round(mins / 60);
    return `${hrs}h ago`;
}
