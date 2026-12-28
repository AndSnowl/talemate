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

// The map without `key`; a retried image drops its URL so the one the server
// sends back renders anew, even when it is the same.
export function without(map, key) {
    const rest = { ...map };
    delete rest[key];
    return rest;
}
