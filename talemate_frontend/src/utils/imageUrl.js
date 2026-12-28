// URLs for images served over HTTP by the backend (same host and port as the
// websocket). The base is derived from the resolved websocket URL.

let base = "";

export function setBackendWebsocketUrl(wsUrl, pageHost) {
    const url = new URL(wsUrl);
    if (url.hostname === "0.0.0.0") {
        url.hostname = pageHost || window.location.hostname;
    }
    const protocol = url.protocol === "wss:" ? "https:" : "http:";
    base = `${protocol}//${url.host}`;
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
