import { describe, it, expect, beforeEach } from "vitest";
import {
    setBackendWebsocketUrl,
    imageBaseUrl,
    resolveImageUrl,
} from "@/utils/imageUrl";

describe("imageBaseUrl", () => {
    it("maps ws to http and drops /ws", () => {
        setBackendWebsocketUrl("ws://host:5050/ws");
        expect(imageBaseUrl()).toBe("http://host:5050");
    });

    it("maps wss to https", () => {
        setBackendWebsocketUrl("wss://h/ws");
        expect(imageBaseUrl()).toBe("https://h");
    });

    it("keeps a path prefix in front of /ws", () => {
        setBackendWebsocketUrl("wss://proxy.example/talemate/ws");
        expect(imageBaseUrl()).toBe("https://proxy.example/talemate");
        expect(resolveImageUrl("/img/asset/_/x")).toBe(
            "https://proxy.example/talemate/img/asset/_/x",
        );
    });

    it("drops only a trailing /ws", () => {
        setBackendWebsocketUrl("ws://host:5050/ws/");
        expect(imageBaseUrl()).toBe("http://host:5050");
        setBackendWebsocketUrl("ws://host:5050/socket");
        expect(imageBaseUrl()).toBe("http://host:5050/socket");
        setBackendWebsocketUrl("ws://host:5050/");
        expect(imageBaseUrl()).toBe("http://host:5050");
        setBackendWebsocketUrl("ws://host:5050/wsx");
        expect(imageBaseUrl()).toBe("http://host:5050/wsx");
    });

    it("resolves 0.0.0.0 to the page host", () => {
        setBackendWebsocketUrl("ws://0.0.0.0:5050/ws", "phone.tail");
        expect(imageBaseUrl()).toBe("http://phone.tail:5050");
    });
});

describe("resolveImageUrl", () => {
    beforeEach(() => setBackendWebsocketUrl("ws://host:5050/ws"));

    it("prefixes the base and adds w", () => {
        expect(resolveImageUrl("/img/asset/_/x", { w: 512 })).toBe(
            "http://host:5050/img/asset/_/x?w=512",
        );
    });

    it("appends w to an existing query", () => {
        expect(resolveImageUrl("/img/file?path=a.png&v=1", { w: 512 })).toBe(
            "http://host:5050/img/file?path=a.png&v=1&w=512",
        );
    });

    it("leaves the url alone without w", () => {
        expect(resolveImageUrl("/img/asset/_/x")).toBe(
            "http://host:5050/img/asset/_/x",
        );
    });

    it("returns null for null", () => {
        expect(resolveImageUrl(null)).toBeNull();
    });

    it("passes data and absolute urls through", () => {
        expect(resolveImageUrl("data:image/png;base64,AAA", { w: 512 })).toBe(
            "data:image/png;base64,AAA",
        );
        expect(resolveImageUrl("http://x/y.png")).toBe("http://x/y.png");
    });
});
