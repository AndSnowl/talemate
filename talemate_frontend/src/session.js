// The persistent session's pure helpers: which tab this is, the hello it
// sends when its socket opens, and what to do when the backend attaches it.
// No Vue here; TalemateApp.vue hooks these in.

const CLIENT_ID_KEY = 'talemate.clientId';

// crypto.randomUUID only exists in secure contexts (https or localhost);
// over plain http (e.g. a phone on the tailnet) build a v4 UUID from
// getRandomValues, which is available everywhere.
function newClientId() {
    if (typeof globalThis.crypto?.randomUUID === 'function') {
        return globalThis.crypto.randomUUID();
    }
    const bytes = globalThis.crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
    return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

// The tab's id, kept for the tab's life in sessionStorage.
export function getClientId(storage = globalThis.sessionStorage) {
    let id = storage.getItem(CLIENT_ID_KEY);
    if (!id) {
        id = newClientId();
        storage.setItem(CLIENT_ID_KEY, id);
    }
    return id;
}

// The first message a socket sends. mode is 'resume' or 'take'.
export function helloMessage(clientId, mode) {
    return { type: 'session.hello', client_id: clientId, mode };
}

// The mode for the next connect: every automatic reconnect resumes.
export function modeAfterOpen(mode) {
    return 'resume';
}

// On session.attached: drop the frontend's scene if the backend has none,
// and stop showing a load the backend isn't doing (a load still running
// is announced by the `scene.loading` that follows).
export function nextStateOnAttached(state, data) {
    return {
        clearScene: Boolean(state.sceneActive) && !data.scene_active,
        stopLoading: !data.scene_active,
    };
}

// On a resync `scene.loaded`: open the scene's tab after a page load (or
// Use here); a tab that just reconnected stays on whatever it shows.
export function resyncShowsScene(helloMode) {
    return helloMode === 'take';
}

// WebSocket.OPEN / CONNECTING, without needing the browser global.
const OPEN = 1;
const CONNECTING = 0;

// Send `data` (a string) only on an open socket; anything else drops it.
// Returns whether it went out.
export function sendIfOpen(socket, data) {
    if (!socket || socket.readyState !== OPEN) {
        return false;
    }
    socket.send(data);
    return true;
}

// What components get as "the websocket" (`getWebsocket`): reads through to
// `socket`, but a send while it isn't open is dropped (and logged) instead
// of throwing. Make one per socket, so a component that remembers the socket
// it sent a request on can still tell a reconnect apart.
export function guardSocket(socket) {
    return {
        get readyState() {
            return socket.readyState;
        },
        send(data) {
            const sent = sendIfOpen(socket, data);
            if (!sent) {
                console.log('WebSocket not open, message dropped', data);
            }
            return sent;
        },
        close(...args) {
            return socket.close(...args);
        },
        addEventListener(...args) {
            return socket.addEventListener(...args);
        },
        removeEventListener(...args) {
            return socket.removeEventListener(...args);
        },
    };
}

// On the page coming back (visible, or restored from the back/forward
// cache): connect at once instead of waiting for the retry timer, unless
// the session was taken over or a socket is already open or opening.
export function shouldConnectNow(reconnect, socket) {
    if (!reconnect) {
        return false;
    }
    return !socket || (socket.readyState !== OPEN && socket.readyState !== CONNECTING);
}

// Whether an image_generated message carries an image the visual queue
// doesn't hold yet. A reconnect replays the recent images, so the queue
// must skip the ones it already has. `images` entries keep the request id
// they came from as `requestId`; without an id, compare the picture itself.
export function isNewImage(images, message) {
    const data = message.data || {};
    const requestId = data.request?.id;
    if (requestId) {
        return !images.some((image) => image.requestId === requestId);
    }
    return !images.some((image) => image.base64 === data.base64);
}
