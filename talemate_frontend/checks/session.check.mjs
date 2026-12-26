// Node-only checks for the persistent session's pure helpers
// (src/session.js). Run directly with `node checks/session.check.mjs`
// (tests/dev/test_frontend_checks.py wraps it).

import assert from 'node:assert/strict';

import {
    getClientId,
    helloMessage,
    modeAfterOpen,
    nextStateOnAttached,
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
