import { beforeEach, describe, expect, it, vi } from 'vitest';
import Recent from '@/components/IntroRecentScenes.vue';
import Browser from '@/components/SceneBrowser.vue';
import Card from '@/components/CharacterCardImport.vue';
import Landing from '@/components/SceneLanding.vue';
import { setBackendWebsocketUrl } from '@/utils/imageUrl';

function model(component, overrides = {}) {
    const vm = { ...component.data(), $refs: {}, $emit: vi.fn(), ...overrides };
    for (const [key, fn] of Object.entries(component.methods)) vm[key] ??= fn.bind(vm);
    for (const [key, getter] of Object.entries(component.computed || {})) {
        if (typeof getter === 'function') Object.defineProperty(vm, key, { get: () => getter.call(vm) });
    }
    return vm;
}

beforeEach(() => setBackendWebsocketUrl('ws://host:5050/ws'));

describe('recent scenes cover images', () => {
    it('uses the 512 preview of the asset url', () => {
        const vm = model(Recent);
        vm.handleMessage({ type: 'assets', assets: { abc: { url: '/img/asset/proj/abc', media_type: 'image/png' } } });
        expect(vm.getCoverImageSrc('abc')).toBe('http://host:5050/img/asset/proj/abc?w=512');
        expect(vm.getCoverImageSrc('other')).toBeNull();
    });
});

describe('scene library images', () => {
    const url = '/img/file?path=characters/a.png&v=7';
    const browser = () => model(Browser, { isConnected: () => true });

    it('shows cover cards and card avatars as 512 previews', () => {
        const vm = browser();
        vm.requestedFileImages.push('/s/p/cover.png', '/s/characters/a.png');
        vm.handleMessage({ type: 'file_image_data', file_path: '/s/p/cover.png', url, media_type: 'image/png' });
        vm.handleMessage({ type: 'file_image_data', file_path: '/s/characters/a.png', url, media_type: 'image/png' });
        const expected = 'http://host:5050/img/file?path=characters/a.png&v=7&w=512';
        expect(vm.coverImageSrc({ path: '/s/p/cover.png' })).toBe(expected);
        expect(vm.imageSrc(vm.fileImages['/s/characters/a.png'])).toBe(expected);
        expect(vm.coverImageSrc({ path: '/s/none.png' })).toBeNull();
    });

    it('ignores responses it did not ask for', () => {
        const vm = browser();
        vm.handleMessage({ type: 'file_image_data', file_path: '/x.png', url });
        expect(vm.fileImages).toEqual({});
    });
});

describe('character card import preview', () => {
    it('previews an image path from its url and an upload from its data url', () => {
        const vm = model(Card, { filePath: '/s/characters/a.png' });
        vm.handleMessage({ type: 'file_image_data', file_path: '/s/characters/a.png', url: '/img/file?path=characters/a.png&v=7', media_type: 'image/png' });
        expect(vm.previewSrc).toBe('http://host:5050/img/file?path=characters/a.png&v=7&w=1024');
        expect(vm.isImageFile).toBe(true);
        expect(vm.fileData).toBeNull();

        const upload = model(Card, { fileData: 'data:image/png;base64,AAAA' });
        expect(upload.previewSrc).toBe('data:image/png;base64,AAAA');
    });
});

describe('scene landing JSON by path', () => {
    it('still reads the JSON inline and processes it', async () => {
        const processJsonFile = vi.fn();
        const vm = model(Landing, { pendingJsonPath: 'c.json', pendingJsonRequestId: 'r1', processJsonFile });
        const json = JSON.stringify({ spec: 'x' });
        const image_data = `data:application/json;base64,${btoa(json)}`;
        await vm.handleMessage({ type: 'file_image_data', request_id: 'r1', file_path: 'c.json', image_data, media_type: 'application/json' });
        expect(processJsonFile).toHaveBeenCalledWith({ spec: 'x' }, 'c.json', image_data, null);
    });
});
