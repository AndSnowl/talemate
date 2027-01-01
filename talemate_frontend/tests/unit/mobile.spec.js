import { describe, it, expect } from "vitest";
import {
    PHONE_MAX_WIDTH,
    isTouch,
    drawerWidth,
    bottomNavItems,
    navTarget,
    moreTabs,
    quickToggleCount,
} from "@/mobile";

describe("mobile helpers", () => {
    it("exposes the phone breakpoint", () => {
        expect(PHONE_MAX_WIDTH).toBe(960);
    });

    it("drawerWidth caps to 90% of a phone viewport", () => {
        expect(drawerWidth(400, 412)).toBe(371);
        expect(drawerWidth(400, 1400)).toBe(400);
        expect(drawerWidth(300, 390)).toBe(300);
    });

    it("bottomNavItems disables scene tabs without a scene", () => {
        const items = bottomNavItems({ sceneActive: false });
        expect(items.map((i) => i.key)).toEqual(["story", "world-editor", "director", "settings", "more"]);
        expect(items.map((i) => i.disabled)).toEqual([true, true, true, false, false]);
        expect(items.map((i) => i.icon)).toEqual(["mdi-script", "mdi-earth-box", "mdi-bullhorn", "mdi-cog", "mdi-dots-horizontal"]);
        expect(items.map((i) => i.label)).toEqual(["Story", "World Editor", "Director", "Settings", "More"]);
        expect(bottomNavItems({ sceneActive: true }).some((i) => i.disabled)).toBe(false);
    });

    it("bottomNavItems disables only Director during a playthrough", () => {
        const items = bottomNavItems({ sceneActive: true, playthroughActive: true });
        expect(items.map((i) => i.disabled)).toEqual([false, false, true, false, false]);
    });

    it("navTarget maps keys", () => {
        expect(navTarget("settings")).toEqual({ tab: "settings" });
        expect(navTarget("story")).toEqual({ tab: "main" });
        expect(navTarget("world-editor")).toEqual({ tab: "world" });
        expect(navTarget("director")).toEqual({ drawer: "directorConsole" });
        expect(navTarget("more")).toEqual({ sheet: true });
    });

    it("moreTabs drops the tabs the bar already has", () => {
        expect(moreTabs(["main", "world", "package_manager", "templates", "prompts", "settings", "home"]))
            .toEqual(["package_manager", "templates", "prompts", "home"]);
    });

    it("isTouch reads the coarse pointer media query", () => {
        expect(isTouch({ matchMedia: () => ({ matches: true }) })).toBe(true);
        expect(isTouch({ matchMedia: () => ({ matches: false }) })).toBe(false);
        expect(isTouch({})).toBe(false);
        expect(isTouch(undefined)).toBe(false);
    });

    it("quickToggleCount counts toggles that are on, not actions or warnings", () => {
        const opt = (status, action = false) => ({ status: () => status, action });
        expect(quickToggleCount([])).toBe(0);
        expect(quickToggleCount([opt(true), opt(false), opt(true)])).toBe(2);
        // a warning string is not "on"
        expect(quickToggleCount([opt("Manually save scene first"), opt(true)])).toBe(1);
        // Replay is an action: a running replay does not count as a setting that is on
        expect(quickToggleCount([opt(true, true), opt(false)])).toBe(0);
    });
});
