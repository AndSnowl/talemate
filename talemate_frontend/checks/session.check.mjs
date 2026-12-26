// Node-only checks for the persistent session's pure helpers
// (src/session.js). Run directly with `node checks/session.check.mjs`
// (tests/dev/test_frontend_checks.py wraps it).

import assert from 'node:assert/strict';

import {
    getClientId,
    guardSocket,
    helloMessage,
    isNewImage,
    modeAfterOpen,
    nextStateOnAttached,
    resyncShowsScene,
    sendIfOpen,
    shouldConnectNow,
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
        items,
    };
}

check('client_id_is_created_once_and_reused', () => {
    const storage = fakeStorage();
    const first = getClientId(storage);
    assert.equal(typeof first, 'string');
    assert.ok(first.length > 0);
    assert.equal(storage.items.get('talemate.clientId'), first);
    assert.equal(getClientId(storage), first);
});

check('client_id_reads_an_existing_one', () => {
    const storage = fakeStorage();
    storage.setItem('talemate.clientId', 'abc');
    assert.equal(getClientId(storage), 'abc');
});

check('client_id_without_random_uuid_is_still_a_v4_uuid', () => {
    // Plain-http pages (not a secure context) have no crypto.randomUUID.
    const realCrypto = globalThis.crypto;
    Object.defineProperty(globalThis, 'crypto', {
        value: { getRandomValues: (a) => realCrypto.getRandomValues(a) },
        configurable: true,
    });
    try {
        const id = getClientId(fakeStorage());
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
    const msg = (id, base64) => ({ data: { base64, request: id ? { id } : {} } });
    const images = [{ requestId: 'r1', base64: 'AAA' }, { requestId: null, base64: 'BBB' }];
    assert.equal(isNewImage(images, msg('r1', 'AAA')), false);
    assert.equal(isNewImage(images, msg('r2', 'CCC')), true);
    // a different id wins over a matching payload
    assert.equal(isNewImage(images, msg('r2', 'AAA')), true);
    // no id: fall back to the base64
    assert.equal(isNewImage(images, msg(null, 'BBB')), false);
    assert.equal(isNewImage(images, msg(null, 'DDD')), true);
    assert.equal(isNewImage(images, { data: { base64: 'DDD' } }), true);
    assert.equal(isNewImage([], msg('r1', 'AAA')), true);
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
