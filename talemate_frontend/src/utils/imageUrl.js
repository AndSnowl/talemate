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

// Width of the previews grids, thumbnails and pickers show.
export const PREVIEW_WIDTH = 512;

// The image at `url` as a data URL, for the places that still hand the server
// an image's bytes (Iterate). The endpoint allows any origin, so this works
// with the page and the backend on different ports.
export async function fetchImageDataUrl(url) {
    const response = await fetch(url);
    if (!response.ok) {
        throw new Error(`${response.status} ${url}`);
    }
    const blob = await response.blob();
    return await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result);
        reader.onerror = () => reject(reader.error);
        reader.readAsDataURL(blob);
    });
}

// A CSS url() of `url`, quoted so any character in it is safe.
export function cssUrl(url) {
    return `url("${String(url).replace(/["\\\n]/g, (c) => (c === '\n' ? '\\a ' : `\\${c}`))}")`;
}
