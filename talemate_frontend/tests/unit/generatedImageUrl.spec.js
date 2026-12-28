// @vitest-environment jsdom
// Generated images reach the page as a URL and an id (`image_generated`
// carries no base64): the review queue shows the preview, Save and Iterate
// name the image by id, Discard deletes the unsaved file, and an image that
// is gone (pruned, discarded elsewhere) shows as no longer available.

import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { createApp, h, nextTick, reactive } from 'vue';
import { createVuetify } from 'vuetify';
import * as components from 'vuetify/components';
import * as directives from 'vuetify/directives';
import VisualLibrary from '@/components/VisualLibrary.vue';
import VisualLibraryQueue from '@/components/VisualLibraryQueue.vue';
import VisualLibraryGenerate from '@/components/VisualLibraryGenerate.vue';
import VisualAssetsMixin from '@/components/VisualAssetsMixin.js';
import { isNewImage } from '@/session.js';
import { setBackendWebsocketUrl } from '@/utils/imageUrl.js';

const ID = 'b'.repeat(64);
const OTHER = 'c'.repeat(64);
const PATH = `/img/unsaved/p/${ID}`;
const FULL = `http://host:5050${PATH}`;
const PREVIEW = `${FULL}?w=512`;
const REQUEST = { id: 'r1', prompt: 'dawn', vis_type: 'UNSPECIFIED', gen_type: 'TEXT_TO_IMAGE', format: 'LANDSCAPE' };

const generated = (data = {}) => ({
    type: 'image_generated',
    data: { url: PATH, unsaved_id: ID, asset_id: null, saved: false, backend_name: 'comfy', request: REQUEST, ...data },
});

const queueItem = (extra = {}) => ({
    url: PATH, unsaved_id: ID, asset_id: null, request: REQUEST, requestId: 'r1', saved: false, missing: false, ...extra,
});

beforeAll(() => {
    globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} };
    globalThis.visualViewport ??= { width: 1024, height: 768, addEventListener() {}, removeEventListener() {} };
    setBackendWebsocketUrl('ws://host:5050/ws');
});

const mounted = [];
afterEach(() => {
    for (const [app, host] of mounted.splice(0)) { app.unmount(); host.remove(); }
});

function mount(component, props) {
    const sent = [];
    const host = document.createElement('div');
    document.body.appendChild(host);
    let instance = null;
    const app = createApp({ render: () => h(component, { ...props, ref: (r) => { instance = r; } }) });
    app.use(createVuetify({ components, directives }));
    app.provide('getWebsocket', () => ({ send: (raw) => sent.push(JSON.parse(raw)) }));
    app.provide('registerMessageHandler', () => {});
    app.provide('unregisterMessageHandler', () => {});
    app.mount(host);
    mounted.push([app, host]);
    return { host, sent, vm: () => instance };
}

const settle = async () => { await nextTick(); await nextTick(); };

describe('isNewImage', () => {
    it('dedupes a replayed image by its unsaved id when it has no request id', () => {
        const images = [{ unsaved_id: ID, requestId: null }];
        expect(isNewImage(images, { data: { unsaved_id: ID } })).toBe(false);
        expect(isNewImage(images, { data: { unsaved_id: OTHER } })).toBe(true);
    });

    it('dedupes a saved image by its asset id', () => {
        const images = [{ asset_id: ID, requestId: null }];
        expect(isNewImage(images, { data: { asset_id: ID } })).toBe(false);
    });

    it('still prefers the request id', () => {
        const images = [{ unsaved_id: ID, requestId: 'r1' }];
        expect(isNewImage(images, { data: { request: { id: 'r2' }, unsaved_id: ID } })).toBe(true);
    });
});

describe('the Visual Library', () => {
    it('keeps the URL and ids of a generated image, never base64', () => {
        const vm = { items: [], dialog: true, newImages: false, selectedIndex: null, onPendingGenerationCompleted: vi.fn() };
        VisualLibrary.methods.handleMessage.call(vm, generated({ base64: 'should-not-be-read' }));
        expect(vm.items).toHaveLength(1);
        expect(vm.items[0]).toMatchObject({ url: PATH, unsaved_id: ID, asset_id: null, requestId: 'r1', saved: false });
        expect(vm.items[0]).not.toHaveProperty('base64');
    });

    it('deletes the unsaved file of a discarded image, not of a saved one', () => {
        const sent = [];
        const vm = {
            items: [queueItem(), queueItem({ unsaved_id: OTHER, saved: true })],
            selectedIndex: 0,
            newImages: false,
            getWebsocket: () => ({ send: (raw) => sent.push(JSON.parse(raw)) }),
        };
        vm.discardUnsaved = VisualLibrary.methods.discardUnsaved.bind(vm);
        VisualLibrary.methods.onDiscard.call(vm, 1);
        VisualLibrary.methods.onDiscard.call(vm, 0);
        expect(sent).toEqual([{ type: 'visual', action: 'discard_unsaved', unsaved_id: ID }]);
        expect(vm.items).toEqual([]);
    });

    it('Discard All deletes every unsaved file', () => {
        const sent = [];
        const vm = {
            items: [queueItem(), queueItem({ unsaved_id: OTHER })],
            getWebsocket: () => ({ send: (raw) => sent.push(JSON.parse(raw)) }),
        };
        vm.discardUnsaved = VisualLibrary.methods.discardUnsaved.bind(vm);
        VisualLibrary.methods.onDiscardAll.call(vm);
        expect(sent.map((m) => m.unsaved_id)).toEqual([ID, OTHER]);
        expect(vm.items).toEqual([]);
    });
});

describe('the review queue', () => {
    it('shows the preview URL in the strip and the full image when selected', async () => {
        const { host } = mount(VisualLibraryQueue, { items: [queueItem()], selectedIndex: 0 });
        await settle();
        const srcs = [...host.querySelectorAll('img')].map((img) => img.getAttribute('src'));
        expect(srcs).toContain(PREVIEW);
        expect(srcs).toContain(FULL);
        expect(srcs.some((src) => src.startsWith('data:'))).toBe(false);
    });

    it('Save sends the unsaved id and no base64', async () => {
        const { sent, vm } = mount(VisualLibraryQueue, { items: [queueItem()], selectedIndex: 0 });
        await settle();
        vm().onSaveNameEntered('Dawn');
        expect(sent).toEqual([{ type: 'visual', action: 'save_image', unsaved_id: ID, generation_request: REQUEST, name: 'Dawn' }]);
    });

    it('Iterate hands the generator the unsaved id, not bytes', async () => {
        const { vm } = mount(VisualLibraryQueue, { items: [queueItem()], selectedIndex: 0 });
        await settle();
        vm().onOpenGenerateIterate();
        expect(vm().inlineReference).toEqual({ unsaved_id: ID, asset_id: null, src: PREVIEW });
    });

    const failFull = async (host) => {
        const img = [...host.querySelectorAll('img')].find((i) => i.getAttribute('src') === FULL);
        img.dispatchEvent(new Event('error'));
        await settle();
        await new Promise((resolve) => setTimeout(resolve, 0));
        await settle();
    };

    const mountWithItems = () => {
        const items = reactive([queueItem()]);
        const missing = [];
        const mountedQueue = mount(VisualLibraryQueue, {
            items,
            selectedIndex: 0,
            onMissing: (index) => { missing.push(index); items[index].missing = true; },
        });
        return { ...mountedQueue, items, missing };
    };

    const saveButton = (host) => [...host.querySelectorAll('button')].find((b) => b.textContent.includes('Save'));

    it('a replayed image whose file is gone (a confirmed 404) shows no longer available, with Save disabled', async () => {
        const fetched = [];
        vi.stubGlobal('fetch', async (url, options) => { fetched.push([url, options]); return { status: 404 }; });
        const { host, missing } = mountWithItems();
        await settle();
        await failFull(host);
        vi.unstubAllGlobals();
        expect(fetched).toEqual([[`${FULL}?w=256`, { cache: 'no-store' }]]);
        expect(missing).toEqual([0]);
        expect(host.textContent).toContain('no longer available');
        expect(saveButton(host).disabled).toBe(true);
    });

    for (const [label, answer] of [
        ['the check fails (network)', async () => { throw new TypeError('Failed to fetch'); }],
        ['the server answers something else', async () => ({ status: 503 })],
        ['the image is there after all', async () => ({ status: 200 })],
    ]) {
        it(`an image that fails to load while ${label} stays, Save enabled, and loads once more`, async () => {
            vi.stubGlobal('fetch', answer);
            const { host, missing, vm } = mountWithItems();
            await settle();
            await failFull(host);
            vi.unstubAllGlobals();
            expect(missing).toEqual([]);
            expect(host.textContent).not.toContain('no longer available');
            expect(saveButton(host).disabled).toBe(false);
            expect(vm().imageKey(queueItem())).toBe(`${ID}-1`);
            // the preview in the strip is still shown
            const srcs = [...host.querySelectorAll('img')].map((img) => img.getAttribute('src'));
            expect(srcs).toContain(PREVIEW);
        });
    }

    it('reloads a failing image only once', async () => {
        vi.stubGlobal('fetch', async () => ({ status: 503 }));
        const { host, vm } = mountWithItems();
        await settle();
        await failFull(host);
        await failFull(host);
        vi.unstubAllGlobals();
        expect(vm().imageKey(queueItem())).toBe(`${ID}-1`);
    });

    it('Iterate on an image saved since names the asset', async () => {
        const items = reactive([queueItem()]);
        const library = { items };
        VisualLibrary.methods.onSaved.call(library, 0);
        expect(items[0]).toMatchObject({ saved: true, unsaved_id: ID, asset_id: ID });
        const { vm } = mount(VisualLibraryQueue, { items, selectedIndex: 0 });
        await settle();
        vm().onOpenGenerateIterate();
        expect(vm().inlineReference).toEqual({ unsaved_id: null, asset_id: ID, src: PREVIEW });
    });
});

describe('the generate dialog', () => {
    it('sends an inline reference by id', () => {
        const sent = [];
        const vm = {
            canSubmit: true,
            mode: 'prompt',
            prompt: 'brighter',
            negativePrompt: '',
            visType: 'UNSPECIFIED',
            format: 'LANDSCAPE',
            isCharacterVisType: false,
            referenceAssets: [],
            inlineReference: { unsaved_id: ID, asset_id: null, src: PREVIEW },
            getWebsocket: () => ({ send: (raw) => sent.push(JSON.parse(raw)) }),
            close: vi.fn(),
        };
        VisualLibraryGenerate.methods.onSubmit.call(vm);
        const request = sent[0].generation_request;
        expect(request.gen_type).toBe('IMAGE_EDIT');
        expect(request.inline_reference_unsaved_id).toBe(ID);
        expect(request.inline_reference_asset_id).toBe(null);
        expect(request).not.toHaveProperty('inline_reference');
    });
});

describe('saveGeneratedImage', () => {
    it('sends the unsaved id when the image has one', () => {
        const sent = [];
        const vm = { getWebsocket: () => ({ send: (raw) => sent.push(JSON.parse(raw)) }), character: { name: 'Nora' } };
        VisualAssetsMixin.methods.saveGeneratedImage.call(vm, { unsaved_id: ID, url: PATH }, REQUEST, 'avatar', ['CHARACTER_PORTRAIT']);
        expect(sent[0]).toMatchObject({ action: 'save_image', unsaved_id: ID, reference: ['CHARACTER_PORTRAIT'] });
        expect(sent[0]).not.toHaveProperty('base64');
    });

    it('still uploads base64 it is handed', () => {
        const sent = [];
        const vm = { getWebsocket: () => ({ send: (raw) => sent.push(JSON.parse(raw)) }), character: { name: 'Nora' } };
        VisualAssetsMixin.methods.saveGeneratedImage.call(vm, 'QUJD', REQUEST, 'cover');
        expect(sent[0].base64).toBe('data:image/png;base64,QUJD');
        expect(sent[0]).not.toHaveProperty('unsaved_id');
    });
});
