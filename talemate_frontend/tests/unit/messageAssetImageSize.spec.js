// @vitest-environment jsdom
// An image in the scene feed loads a preview; only the large view (AssetView)
// loads the original.
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { createApp, defineComponent, h, nextTick } from 'vue';
import MessageAssetImage from '@/components/MessageAssetImage.vue';
import { setBackendWebsocketUrl } from '@/utils/imageUrl';

const mounted = [];
beforeEach(() => setBackendWebsocketUrl('ws://host:5050/ws'));
afterEach(() => {
    for (const [app, host] of mounted.splice(0)) { app.unmount(); host.remove(); }
});

const passthrough = (tag) => defineComponent({ setup: (_, { slots }) => () => h(tag, slots.default?.()) });

function mount(assetType = 'scene_illustration') {
    let instance = null;
    const app = createApp({
        render: () => h(MessageAssetImage, {
            asset_id: 'pic', asset_type: assetType, message_id: 4,
            ref: (el) => { instance = el; },
        }),
    });
    app.provide('requestSceneAssets', () => {});
    app.provide('getAssetFromCache', () => ({ url: '/img/asset/p/a', mediaType: 'image/png' }));
    app.provide('getWebsocket', () => ({ send() {} }));
    app.provide('showAssetMenu', () => {});
    app.provide('isAssetProcessing', () => false);
    app.provide('markAssetProcessing', () => {});
    app.provide('getAssetMeta', () => ({ vis_type: 'SCENE_ILLUSTRATION', reference: [] }));
    app.provide('getReferenceProgress', () => null);
    app.provide('getReferenceTargets', () => []);
    app.provide('markAsReference', () => {});
    app.provide('isFeedLocked', () => false);
    app.component('VImg', defineComponent({ props: ['src'], setup: (imgProps, { attrs }) => () => h('img', { ...attrs, src: imgProps.src }) }));
    // the dialog shows its content only while open
    app.component('VDialog', defineComponent({ props: ['modelValue'],
        setup: (dialogProps, { slots }) => () => (dialogProps.modelValue ? h('div', { class: 'v-dialog' }, slots.default?.()) : null) }));
    for (const name of ['VCard', 'VCardTitle', 'VCardText', 'VDivider', 'VBtn', 'VIcon', 'VOverlay', 'VTooltip', 'VProgressCircular']) {
        app.component(name, passthrough('div'));
    }
    const host = document.createElement('div');
    document.body.appendChild(host);
    app.mount(host);
    mounted.push([app, host]);
    return { host, instance: () => instance };
}

describe('MessageAssetImage sizes', () => {
    it.each(['scene_illustration', 'card', 'avatar'])('the %s in the feed is a 1024 preview', (assetType) => {
        const { host } = mount(assetType);
        const [img] = host.querySelectorAll('img');
        expect(img.getAttribute('src')).toBe('http://host:5050/img/asset/p/a?w=1024');
    });

    it('the large view loads the original', async () => {
        const { host, instance } = mount();
        instance().openAssetView();
        await nextTick();
        const big = host.querySelector('.v-dialog img');
        expect(big.getAttribute('src')).toBe('http://host:5050/img/asset/p/a');
    });
});
