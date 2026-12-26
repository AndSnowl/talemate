// The persistent session's pure helpers: which tab this is, the hello it
// sends when its socket opens, and what to do when the backend attaches it.
// No Vue here; TalemateApp.vue hooks these in.

// crypto.randomUUID only exists in secure contexts (https or localhost);
// over plain http (e.g. a phone on the tailnet) build a v4 UUID from
// getRandomValues, which is available everywhere.
export function newClientId() {
    if (typeof globalThis.crypto?.randomUUID === 'function') {
        return globalThis.crypto.randomUUID();
    }
    const bytes = globalThis.crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
    return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

// The page's id, kept in page memory for the page's life. Not in
// sessionStorage: a duplicated tab copies that, and two tabs with one id
// would each resume the session and push the other out. A reload gets a
// new id, which is fine: a page load says hello with `take` anyway.
let clientId = null;

export function getClientId() {
    if (!clientId) {
        clientId = newClientId();
    }
    return clientId;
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

// The backend pings every second. A socket that still says OPEN but has
// been silent this long while the page is visible is dead (a phone that
// slept, a network that changed): close it and connect again.
export const SOCKET_SILENCE_TIMEOUT_MS = 5000;

export function socketLooksDead({ visible, socket, lastMessageAt, now, timeoutMs = SOCKET_SILENCE_TIMEOUT_MS }) {
    if (!visible || !socket || socket.readyState !== OPEN) {
        return false;
    }
    return now - lastMessageAt > timeoutMs;
}

// Agent statuses that mean the agent is working.
export function isBusyAgentStatus(status) {
    return status === 'busy' || status === 'busy_bg';
}

// A world-editor generation spinner after a resync: it waits for the
// visual agent's next idle status. Idle means the generation it showed
// finished (or failed) while the page was away, and its image was saved
// by the backend; `settled` says to clear the spinner.
export function resyncGenerationWatch(awaiting, message) {
    if (message.type === 'system' && message.id === 'scene.loaded' && message.data?.resync) {
        return { awaiting: true, settled: false };
    }
    if (awaiting && message.type === 'agent_status' && message.name === 'visual' && !isBusyAgentStatus(message.status)) {
        return { awaiting: false, settled: true };
    }
    return { awaiting: Boolean(awaiting), settled: false };
}

// The director chat's history after a reload of it (a resync refetches
// it): the backend's messages, plus, while the chat still runs, the
// confirmation requests awaiting a decision (they live only in the page,
// and a replayed one may arrive before the history) or else the thinking
// placeholder.
export function mergeChatHistory(current, history, processing) {
    const messages = [...(history || [])];
    const pending = (current || []).filter(
        (m) => processing && m && m.type === 'confirm_request' && !m.decision
            && !messages.some((h) => h && h.type === 'confirm_request' && h.id === m.id),
    );
    messages.push(...pending);
    const waitingOnConfirm = messages.some((m) => m && m.type === 'confirm_request' && !m.decision);
    if (processing && !waitingOnConfirm) {
        messages.push({ source: 'director', message: '', loading: true, loading_label: null });
    }
    return messages;
}

// Typed drafts, kept per device in localStorage so text written over
// time survives the tab being killed and backend restarts.
//
// The scene part of a key: the scene's file within its project, or for a
// scene that has no file yet its name (or `unsaved`).
function sceneDraftPart(scene) {
    const data = scene?.data || {};
    if (data.filename) {
        return `file:${data.project_name || ''}/${data.filename}`;
    }
    const name = scene?.name || data.name;
    return name ? `unsaved:${name}` : 'unsaved';
}

// kind 'scene': the scene input; kind 'director': a director chat's input
// (needs chatId). `scene` is the app's scene object ({ name, data }).
export function draftKey(kind, scene, chatId = null) {
    if (kind === 'director') {
        return `talemate.draft.director.${sceneDraftPart(scene)}.${chatId}`;
    }
    return `talemate.draft.scene.${sceneDraftPart(scene)}`;
}

function isUnsavedDraftKey(key) {
    return /^talemate\.draft\.(scene|director)\.unsaved/.test(key || '');
}

export function loadDraft(storage, key) {
    try {
        return storage.getItem(key) || '';
    } catch (err) {
        return '';
    }
}

// Empty text removes the draft.
export function saveDraft(storage, key, text) {
    try {
        if (text) {
            storage.setItem(key, text);
        } else {
            storage.removeItem(key);
        }
    } catch (err) {
        // storage full or disabled: drafts are best effort
    }
}

// The input's text when its draft key changes from prevKey to nextKey
// (a scene or chat shown, a page load, a first save of the scene).
// Switching to another scene or chat shows that one's draft: the text
// typed so far was saved under prevKey. Otherwise text being typed is
// never replaced by a restore; an empty input gets the stored draft. A
// scene's first save moves its key off `unsaved`, and the text stays.
export function draftAfterKeyChange(prevKey, nextKey, current, stored) {
    if (!nextKey) {
        return current;
    }
    if (prevKey && prevKey !== nextKey && !isUnsavedDraftKey(prevKey)) {
        return stored;
    }
    return current || stored;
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
