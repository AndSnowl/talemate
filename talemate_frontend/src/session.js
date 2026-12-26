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

// On session.attached: drop the frontend's scene if the backend has none.
export function nextStateOnAttached(state, data) {
    return { clearScene: Boolean(state.sceneActive) && !data.scene_active };
}
