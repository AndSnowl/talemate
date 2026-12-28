// URLs for images served over HTTP by the backend (same host and port as the
// websocket). The base is derived from the resolved websocket URL: ws→http,
// wss→https, a trailing `/ws` dropped and any other path prefix (a reverse
// proxy's) kept.

let base = "";

export function setBackendWebsocketUrl(wsUrl, pageHost) {
    const url = new URL(wsUrl);
    if (url.hostname === "0.0.0.0") {
        url.hostname = pageHost || window.location.hostname;
    }
    const protocol = url.protocol === "wss:" ? "https:" : "http:";
    const prefix = url.pathname.replace(/\/+$/, "").replace(/\/ws$/, "");
    base = `${protocol}//${url.host}${prefix}`;
}

export function imageBaseUrl() {
    return base;
}

// Turns a backend image path (`/img/...`) into a full URL; `w` asks for a
// preview of at most that width. Anything that is not a backend path (data:
// URIs, absolute URLs) passes through unchanged.
export function resolveImageUrl(path, { w } = {}) {
    if (path == null) return null;
    if (!path.startsWith("/")) return path;
    let url = base + path;
    if (w) {
        url += (url.includes("?") ? "&" : "?") + `w=${w}`;
    }
    return url;
}

// Width of the previews grids, thumbnails and pickers show.
export const PREVIEW_WIDTH = 512;

// Width of the preview an image shown inline at up to full column width (the
// scene feed) loads; only an image opened large loads the original.
export const INLINE_PREVIEW_WIDTH = 1024;

// A CSS url() of `url`, quoted so any character in it is safe.
export function cssUrl(url) {
    return `url("${String(url).replace(/["\\\n]/g, (c) => (c === '\n' ? '\\a ' : `\\${c}`))}")`;
}
