// An image whose asset URL fails to load (say the scene was renamed after the
// URL was handed out) asks the server for that asset once more: the answer
// carries the current URL. Once per id, so an image that is really gone is
// not requested forever.
export function createAssetRetry(request) {
    const retried = new Set();
    return (assetId) => {
        if (!assetId || retried.has(assetId)) return false;
        retried.add(assetId);
        request([assetId]);
        return true;
    };
}

// Whether the image at `url` is really gone: the image endpoint answers 404
// for an image it no longer holds, while an <img> error alone may just be an
// interrupted transfer (a phone backgrounding the page, a network change).
// Only a 404 counts; a failed request or any other status is not proof.
// Bypasses the HTTP cache, which may still hold an image deleted since.
export async function confirmGone(url, fetchFn = globalThis.fetch) {
    if (!url) return false;
    try {
        const response = await fetchFn(url, { cache: 'no-store' });
        return response?.status === 404;
    } catch {
        return false;
    }
}

// The map without `key`; a retried image drops its URL so the one the server
// sends back renders anew, even when it is the same.
export function without(map, key) {
    const rest = { ...map };
    delete rest[key];
    return rest;
}
