// @vitest-environment jsdom
// Scene assets reach the page as URLs to the backend's image endpoint: grids
// show the 512px preview, the image view the full image, and an image that
// fails to load (the scene was renamed after the URL was handed out) is asked
// for once more.

import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { createApp, h, nextTick, reactive } from 'vue';
import { createVuetify } from 'vuetify';
import * as components from 'vuetify/components';
import * as directives from 'vuetify/directives';
import SceneVisualsAssets from '@/components/WorldStateManagerSceneVisualsAssets.vue';
import SceneHeaderCharacters from '@/components/SceneHeaderCharacters.vue';
import VisualLibraryScene from '@/components/VisualLibraryScene.vue';
import SceneMessages from '@/components/SceneMessages.vue';
import { cssUrl, setBackendWebsocketUrl } from '@/utils/imageUrl.js';
import { installFakeCanvas } from './helpers/fakeCanvas.js';

const ID = 'a'.repeat(64);
const PATH = `/img/asset/p/${ID}`;
const FULL = `http://host:5050${PATH}`;
const PREVIEW = `${FULL}?w=512`;
const ASSET_MESSAGE = { type: 'scene_asset', asset_id: ID, url: PATH, media_type: 'image/png' };

beforeAll(() => {
    globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} };
    globalThis.visualViewport ??= { width: 1024, height: 768, addEventListener() {}, removeEventListener() {} };
    setBackendWebsocketUrl('ws://host:5050/ws');
    installFakeCanvas();
});

const mounted = [];
afterEach(() => {
    for (const [app, host] of mounted.splice(0)) { app.unmount(); host.remove(); }
    vi.useRealTimers();
});

function mount(component, props) {
    const handlers = [];
    const requested = [];
    const host = document.createElement('div');
    document.body.appendChild(host);
    const app = createApp({ render: () => h(component, props) });
    app.use(createVuetify({ components, directives }));
    const provided = {
        getWebsocket: () => ({ send: vi.fn() }),
        registerMessageHandler: (fn) => handlers.push(fn),
        unregisterMessageHandler: (fn) => handlers.splice(handlers.indexOf(fn), 1),
        requestSceneAssets: (ids) => requested.push(...ids),
        openWorldStateManager: vi.fn(),
        setWaitingForInput: vi.fn(),
    };
    for (const [key, value] of Object.entries(provided)) app.provide(key, value);
    app.mount(host);
    mounted.push([app, host]);
    const deliver = async (frame) => {
        handlers.forEach((handler) => handler(frame));
        await nextTick();
        await nextTick();
    };
    return { host, requested, deliver };
}

const scene = () => reactive({
    name: 'p',
    data: {
        characters: [{ name: 'Nora', color: '#283593', avatar: ID }],
        assets: { assets: { [ID]: { media_type: 'image/png', meta: { name: 'Dawn', vis_type: 'SCENE_BACKGROUND' } } } },
    },
});

const fail = async (img) => {
    img.dispatchEvent(new Event('error'));
    await nextTick();
    await nextTick();
};

describe('a grid of scene assets', () => {
    it('shows the preview of the URL the scene_asset message carries', async () => {
        const { host, requested, deliver } = mount(SceneVisualsAssets, { visType: 'SCENE_BACKGROUND', scene: scene() });
        expect(requested).toEqual([ID]);
        await deliver(ASSET_MESSAGE);
        const img = host.querySelector('.asset-card img');
        expect(img.getAttribute('src')).toBe(PREVIEW);
    });

    it('asks for an asset whose image fails to load once more, not again after that', async () => {
        const { host, requested, deliver } = mount(SceneVisualsAssets, { visType: 'SCENE_BACKGROUND', scene: scene() });
        await deliver(ASSET_MESSAGE);
        requested.length = 0;

        await fail(host.querySelector('.asset-card img'));
        expect(requested).toEqual([ID]);

        await deliver(ASSET_MESSAGE);
        await fail(host.querySelector('.asset-card img'));
        expect(requested).toEqual([ID]);
    });
});

describe('the header portraits', () => {
    it('load the preview lazily, and ask once more when it fails', async () => {
        const { host, requested, deliver } = mount(SceneHeaderCharacters, { characters: scene().data.characters, hidden: [], scene: scene() });
        await deliver(ASSET_MESSAGE);
        const img = host.querySelector('img.scene-header-characters__portrait');
        expect(img.getAttribute('src')).toBe(PREVIEW);
        expect(img.getAttribute('loading')).toBe('lazy');
        expect(img.getAttribute('decoding')).toBe('async');

        requested.length = 0;
        await fail(img);
        expect(requested).toEqual([ID]);
    });
});

describe('the image view', () => {
    it('shows the full image, not the preview', async () => {
        const { host, deliver } = mount(VisualLibraryScene, { scene: scene(), selectedId: ID });
        await deliver(ASSET_MESSAGE);
        const srcs = [...host.querySelectorAll('img')].map((img) => img.getAttribute('src'));
        expect(srcs).toContain(FULL);
        expect(srcs).not.toContain(PREVIEW);
    });
});

describe('Iterate from the scene library', () => {
    it('hands the generator the asset id and its preview, no bytes', async () => {
        const fetched = [];
        vi.stubGlobal('fetch', async (url) => { fetched.push(url); });
        const iterated = [];
        const { host, deliver } = mount(VisualLibraryScene, { scene: scene(), selectedId: ID, onOpenIterate: (payload) => iterated.push(payload) });
        await deliver(ASSET_MESSAGE);
        [...host.querySelectorAll('button')].find((b) => b.textContent.includes('Iterate')).click();
        await nextTick();
        vi.unstubAllGlobals();
        expect(fetched).toEqual([]);
        expect(iterated).toHaveLength(1);
        expect(iterated[0].reference).toEqual({ asset_id: ID, src: PREVIEW });
        expect(iterated[0]).not.toHaveProperty('base64');
        expect(iterated[0].initialRequest.vis_type).toBe('SCENE_BACKGROUND');
    });
});

describe('the scene feed', () => {
    it('drops the cached URL of a message image that fails and asks for it once more', () => {
        const requested = [];
        const cached = () => ({ [ID]: { url: PATH, mediaType: 'image/png' } });
        const vm = {
            assetCache: cached(),
            avatarSelectDialog: { urlById: { [ID]: PATH } },
            illustrationSelectDialog: { urlById: {} },
            cardSelectDialog: { urlById: {} },
            requestSceneAssets: (ids) => requested.push(...ids),
        };
        const failed = SceneMessages.methods.onAssetImageError.bind(vm);

        failed(ID);
        expect(requested).toEqual([ID]);
        expect(vm.assetCache).toEqual({});
        expect(vm.avatarSelectDialog.urlById).toEqual({});

        vm.assetCache = cached();
        failed(ID);
        expect(requested).toEqual([ID]);
        expect(vm.assetCache).toEqual(cached());
    });

    it('paints the backdrop from a quoted CSS url', () => {
        expect(cssUrl(FULL)).toBe(`url("${FULL}")`);
        expect(cssUrl('/img/a"b\\c')).toBe('url("/img/a\\"b\\\\c")');
    });
});
