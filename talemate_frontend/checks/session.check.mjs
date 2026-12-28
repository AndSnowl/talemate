// Node-only checks for the persistent session's pure helpers
// (src/session.js). Run directly with `node checks/session.check.mjs`
// (tests/dev/test_frontend_checks.py wraps it).

import assert from 'node:assert/strict';

import {
    draftAfterKeyChange,
    draftKey,
    clearPlaythrough,
    getClientId,
    guardSocket,
    loadPlaythrough,
    savePlaythrough,
    helloMessage,
    isBusyAgentStatus,
    isNewImage,
    loadDraft,
    mergeChatHistory,
    modeAfterOpen,
    newClientId,
    nextStateOnAttached,
    resyncGenerationWatch,
    resyncShowsScene,
    saveDraft,
    sendIfOpen,
    shouldConnectNow,
    socketLooksDead,
    SOCKET_SILENCE_PERIODIC_TIMEOUT_MS,
    SOCKET_SILENCE_TIMEOUT_MS,
} from '../src/session.js';

let passed = 0;
const failures = [];

function check(name, fn) {
    try {
        fn();
        passed += 1;
    } catch (err) {
        failures.push({ name, err });
    }
}

function fakeStorage() {
    const items = new Map();
    return {
        getItem: (key) => (items.has(key) ? items.get(key) : null),
        setItem: (key, value) => items.set(key, String(value)),
        removeItem: (key) => items.delete(key),
        items,
    };
}

check('client_id_is_created_once_per_page_and_kept_in_memory', () => {
    const first = getClientId();
    assert.equal(typeof first, 'string');
    assert.ok(first.length > 0);
    assert.equal(getClientId(), first);
});

check('client_id_is_not_kept_in_session_storage', () => {
    // a duplicated tab copies sessionStorage: the id must not live there
    const realSessionStorage = globalThis.sessionStorage;
    const storage = fakeStorage();
    globalThis.sessionStorage = storage;
    try {
        getClientId();
        assert.equal(storage.items.size, 0);
    } finally {
        globalThis.sessionStorage = realSessionStorage;
    }
});

check('client_id_without_random_uuid_is_still_a_v4_uuid', () => {
    // Plain-http pages (not a secure context) have no crypto.randomUUID.
    const realCrypto = globalThis.crypto;
    Object.defineProperty(globalThis, 'crypto', {
        value: { getRandomValues: (a) => realCrypto.getRandomValues(a) },
        configurable: true,
    });
    try {
        const id = newClientId();
        assert.match(id, /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
    } finally {
        Object.defineProperty(globalThis, 'crypto', { value: realCrypto, configurable: true });
    }
});

check('hello_message_shape', () => {
    assert.deepEqual(helloMessage('x', 'take'), {
        type: 'session.hello',
        client_id: 'x',
        mode: 'take',
    });
    assert.deepEqual(helloMessage('x', 'resume'), {
        type: 'session.hello',
        client_id: 'x',
        mode: 'resume',
    });
});

check('every_reconnect_resumes', () => {
    assert.equal(modeAfterOpen('take'), 'resume');
    assert.equal(modeAfterOpen('resume'), 'resume');
});

check('attached_clears_the_scene_only_when_the_backend_has_none', () => {
    assert.equal(nextStateOnAttached({ sceneActive: true }, { scene_active: false }).clearScene, true);
    assert.equal(nextStateOnAttached({ sceneActive: true }, { scene_active: true }).clearScene, false);
    assert.equal(nextStateOnAttached({ sceneActive: false }, { scene_active: false }).clearScene, false);
    assert.equal(nextStateOnAttached({ sceneActive: false }, { scene_active: true }).clearScene, false);
});

check('attached_stops_a_load_only_when_the_backend_has_no_scene', () => {
    assert.equal(nextStateOnAttached({ sceneActive: false }, { scene_active: false }).stopLoading, true);
    assert.equal(nextStateOnAttached({ sceneActive: true }, { scene_active: false }).stopLoading, true);
    assert.equal(nextStateOnAttached({ sceneActive: false }, { scene_active: true }).stopLoading, false);
    assert.equal(nextStateOnAttached({ sceneActive: true }, { scene_active: true }).stopLoading, false);
});

check('resync_opens_the_scene_only_after_a_page_load', () => {
    assert.equal(resyncShowsScene('take'), true);
    assert.equal(resyncShowsScene('resume'), false);
});

function fakeSocket(readyState) {
    const sent = [];
    return { readyState, sent, send: (data) => sent.push(data) };
}

check('send_goes_out_only_on_an_open_socket', () => {
    const open = fakeSocket(1);
    assert.equal(sendIfOpen(open, 'a'), true);
    assert.deepEqual(open.sent, ['a']);
    for (const state of [0, 2, 3]) {
        const socket = fakeSocket(state);
        // a real CONNECTING socket throws on send: never call it
        socket.send = () => { throw new Error('InvalidStateError'); };
        assert.equal(sendIfOpen(socket, 'a'), false);
    }
    assert.equal(sendIfOpen(null, 'a'), false);
});

check('guarded_socket_sends_only_while_open_and_reads_through', () => {
    const socket = fakeSocket(0);
    const guarded = guardSocket(socket);
    assert.equal(guarded.readyState, 0);
    // a CONNECTING socket throws on send: the guard must not call it
    socket.send = () => { throw new Error('InvalidStateError'); };
    assert.equal(guarded.send('a'), false);
    socket.readyState = 1;
    socket.send = (data) => socket.sent.push(data);
    assert.equal(guarded.readyState, 1);
    assert.equal(guarded.send('b'), true);
    assert.deepEqual(socket.sent, ['b']);
    // one guard per socket: a component can still tell a reconnect apart
    assert.notEqual(guardSocket(socket), guarded);
});

check('page_coming_back_connects_now_only_when_no_socket_is_open_or_opening', () => {
    assert.equal(shouldConnectNow(true, null), true);
    assert.equal(shouldConnectNow(true, fakeSocket(3)), true);
    assert.equal(shouldConnectNow(true, fakeSocket(2)), true);
    assert.equal(shouldConnectNow(true, fakeSocket(1)), false);
    assert.equal(shouldConnectNow(true, fakeSocket(0)), false);
    assert.equal(shouldConnectNow(false, null), false);
    assert.equal(shouldConnectNow(false, fakeSocket(3)), false);
});

check('replayed_image_is_new_only_when_its_request_id_is_unseen', () => {
    const msg = (id, unsaved_id) => ({ data: { unsaved_id, request: id ? { id } : {} } });
    const images = [{ requestId: 'r1', unsaved_id: 'AAA' }, { requestId: null, unsaved_id: 'BBB' }];
    assert.equal(isNewImage(images, msg('r1', 'AAA')), false);
    assert.equal(isNewImage(images, msg('r2', 'CCC')), true);
    // a different id wins over a matching image
    assert.equal(isNewImage(images, msg('r2', 'AAA')), true);
    // no request id: fall back to the image's id
    assert.equal(isNewImage(images, msg(null, 'BBB')), false);
    assert.equal(isNewImage(images, msg(null, 'DDD')), true);
    assert.equal(isNewImage(images, { data: { unsaved_id: 'DDD' } }), true);
    assert.equal(isNewImage([], msg('r1', 'AAA')), true);
});

check('a_silent_open_socket_looks_dead_only_while_visible', () => {
    const open = fakeSocket(1);
    const base = { visible: true, socket: open, lastMessageAt: 1000 };
    assert.equal(socketLooksDead({ ...base, now: 1000 + 4999 }), false);
    assert.equal(socketLooksDead({ ...base, now: 1000 + 5001 }), true);
    assert.equal(socketLooksDead({ ...base, visible: false, now: 1000 + 60000 }), false);
    // not open: onclose / the retry handle those
    for (const state of [0, 2, 3]) {
        assert.equal(socketLooksDead({ ...base, socket: fakeSocket(state), now: 99999 }), false);
    }
    assert.equal(socketLooksDead({ ...base, socket: null, now: 99999 }), false);
    assert.equal(socketLooksDead({ ...base, now: 1000 + 1500, timeoutMs: 1000 }), true);
    // the periodic check allows for a large frame on a slow link
    assert.equal(socketLooksDead({ ...base, now: 1000 + 15000, timeoutMs: SOCKET_SILENCE_PERIODIC_TIMEOUT_MS }), false);
    assert.equal(socketLooksDead({ ...base, now: 1000 + 20001, timeoutMs: SOCKET_SILENCE_PERIODIC_TIMEOUT_MS }), true);
    assert.equal(SOCKET_SILENCE_TIMEOUT_MS, 5000);
});

check('busy_agent_statuses', () => {
    assert.equal(isBusyAgentStatus('busy'), true);
    assert.equal(isBusyAgentStatus('busy_bg'), true);
    assert.equal(isBusyAgentStatus('idle'), false);
    assert.equal(isBusyAgentStatus(undefined), false);
});

check('generation_spinner_after_resync_waits_for_idle_visual_agent', () => {
    const resyncLoaded = { type: 'system', id: 'scene.loaded', data: { resync: true } };
    const loaded = { type: 'system', id: 'scene.loaded', data: {} };
    const visual = (status) => ({ type: 'agent_status', name: 'visual', status });
    const other = { type: 'agent_status', name: 'narrator', status: 'idle' };

    assert.deepEqual(resyncGenerationWatch(false, resyncLoaded), { awaiting: true, settled: false });
    assert.deepEqual(resyncGenerationWatch(false, loaded), { awaiting: false, settled: false });
    // still generating: keep waiting
    assert.deepEqual(resyncGenerationWatch(true, visual('busy')), { awaiting: true, settled: false });
    assert.deepEqual(resyncGenerationWatch(true, visual('busy_bg')), { awaiting: true, settled: false });
    assert.deepEqual(resyncGenerationWatch(true, other), { awaiting: true, settled: false });
    assert.deepEqual(resyncGenerationWatch(true, visual('idle')), { awaiting: false, settled: true });
    // no resync: idle statuses never clear a spinner
    assert.deepEqual(resyncGenerationWatch(false, visual('idle')), { awaiting: false, settled: false });
});

check('chat_history_keeps_pending_confirmations_and_the_placeholder', () => {
    const confirm = { source: 'director', type: 'confirm_request', id: 'x1', decision: null };
    const decided = { source: 'director', type: 'confirm_request', id: 'x0', decision: 'confirm' };
    const history = [{ source: 'user', message: 'hi' }];
    const placeholder = { source: 'director', message: '', loading: true, loading_label: null };

    // processing, no confirmation: the thinking placeholder
    assert.deepEqual(mergeChatHistory([], history, true), [...history, placeholder]);
    // done: no placeholder
    assert.deepEqual(mergeChatHistory([placeholder], history, false), history);
    // a pending confirmation survives the history reload, without a placeholder
    assert.deepEqual(mergeChatHistory([decided, confirm, placeholder], history, true), [...history, confirm]);
    // already in the history: not doubled
    assert.deepEqual(mergeChatHistory([confirm], [...history, confirm], true), [...history, confirm]);
    assert.deepEqual(mergeChatHistory(null, null, false), []);
    // the chat is done: nothing can still wait on a confirmation
    assert.deepEqual(mergeChatHistory([confirm], history, false), history);
});

check('draft_keys_per_scene_file_or_name', () => {
    const saved = { name: 'Tale', data: { project_name: 'proj', filename: 'tale.json' } };
    const unsaved = { name: 'Simulation Suite', data: { project_name: 'proj', filename: null } };
    assert.equal(draftKey('scene', saved), 'talemate.draft.scene.file:proj/tale.json');
    assert.equal(draftKey('scene', unsaved), 'talemate.draft.scene.unsaved:Simulation Suite');
    assert.equal(draftKey('scene', {}), 'talemate.draft.scene.unsaved');
    assert.equal(draftKey('scene', null), 'talemate.draft.scene.unsaved');
    assert.equal(draftKey('director', saved, 'c1'), 'talemate.draft.director.file:proj/tale.json.c1');
    assert.equal(draftKey('director', unsaved, 'c1'), 'talemate.draft.director.unsaved:Simulation Suite.c1');
});

check('drafts_save_load_and_empty_text_removes', () => {
    const storage = fakeStorage();
    assert.equal(loadDraft(storage, 'k'), '');
    saveDraft(storage, 'k', 'once upon');
    assert.equal(loadDraft(storage, 'k'), 'once upon');
    saveDraft(storage, 'k', '');
    assert.equal(storage.items.has('k'), false);
    assert.equal(loadDraft(storage, 'k'), '');
});

check('drafts_never_throw_on_broken_storage', () => {
    const broken = {
        getItem: () => { throw new Error('SecurityError'); },
        setItem: () => { throw new Error('QuotaExceededError'); },
        removeItem: () => { throw new Error('SecurityError'); },
    };
    assert.equal(loadDraft(broken, 'k'), '');
    saveDraft(broken, 'k', 'x');
    saveDraft(broken, 'k', '');
});

check('draft_restore_never_replaces_text_being_typed_except_on_a_chat_switch', () => {
    const a = 'talemate.draft.scene.file:p/a.json';
    const renamed = 'talemate.draft.scene.file:p/a-copy.json';
    const unsaved = 'talemate.draft.scene.unsaved:Sim';
    // page load or a new scene (no previous key): restore into an empty input only
    assert.equal(draftAfterKeyChange(null, a, '', 'stored'), 'stored');
    assert.equal(draftAfterKeyChange(null, a, 'typing', 'stored'), 'typing');
    // same key again (a resync): keep what is typed
    assert.equal(draftAfterKeyChange(a, a, 'typing', 'stored'), 'typing');
    assert.equal(draftAfterKeyChange(a, a, '', 'stored'), 'stored');
    // the same scene under a new file (first save, Save as): the text stays
    assert.equal(draftAfterKeyChange(unsaved, a, 'typing', ''), 'typing');
    assert.equal(draftAfterKeyChange(a, renamed, 'typing', ''), 'typing');
    assert.equal(draftAfterKeyChange(a, renamed, '', 'stored'), 'stored');
    // no key (no scene): untouched
    assert.equal(draftAfterKeyChange(a, null, 'typing', 'x'), 'typing');
});

check('director_drafts_switch_with_the_chat_and_move_with_the_scene', () => {
    const unsavedC1 = 'talemate.draft.director.unsaved:Sim.c1';
    const unsavedC2 = 'talemate.draft.director.unsaved:Sim.c2';
    const savedC1 = 'talemate.draft.director.file:p/sim.json.c1';
    const savedC2 = 'talemate.draft.director.file:p/sim.json.c2';
    // another chat, saved scene or not: its own draft
    assert.equal(draftAfterKeyChange(unsavedC1, unsavedC2, 'for c1', 'c2 draft'), 'c2 draft');
    assert.equal(draftAfterKeyChange(unsavedC1, unsavedC2, 'for c1', ''), '');
    assert.equal(draftAfterKeyChange(savedC1, savedC2, 'for c1', ''), '');
    // the same chat after the scene's first save: the text stays
    assert.equal(draftAfterKeyChange(unsavedC1, savedC1, 'for c1', ''), 'for c1');
});

check('playthrough_is_restored_only_for_the_scene_it_walks', () => {
    const storage = fakeStorage();
    assert.equal(loadPlaythrough(storage, 'scene-a'), null);
    savePlaythrough(storage, 'scene-a', 7);
    assert.deepEqual(loadPlaythrough(storage, 'scene-a'), { anchor: 7 });
    assert.equal(loadPlaythrough(storage, 'scene-b'), null);
    savePlaythrough(storage, 'scene-a', null);
    assert.deepEqual(loadPlaythrough(storage, 'scene-a'), { anchor: null });
    clearPlaythrough(storage);
    assert.equal(loadPlaythrough(storage, 'scene-a'), null);
    storage.setItem('talemate.playthrough', '{not json');
    assert.equal(loadPlaythrough(storage, 'scene-a'), null);
});

if (failures.length > 0) {
    for (const { name, err } of failures) {
        console.error(`FAIL ${name}`);
        console.error(err && err.stack ? err.stack : err);
    }
    process.exit(1);
} else {
    console.log(`ok ${passed} checks`);
    process.exit(0);
}
