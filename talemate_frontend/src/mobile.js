// Phone and touch helpers. Pure functions, no Vue, so they are cheap to test
// and cheap for a fork to carry.

// Matches Vuetify's `smAndDown` (width < 960 px).
export const PHONE_MAX_WIDTH = 960;

export function isTouch(win = globalThis.window) {
  if (!win || typeof win.matchMedia !== 'function') {
    return false;
  }
  return !!win.matchMedia('(pointer: coarse)').matches;
}

// A drawer of `px` on desktop; on a phone never wider than 90% of the screen.
export function drawerWidth(px, viewportWidth) {
  if (viewportWidth >= PHONE_MAX_WIDTH) {
    return px;
  }
  return Math.min(px, Math.round(viewportWidth * 0.9));
}

// `playthroughActive`: a replay refuses to open the director, so that item is
// a dead tap while it runs.
export function bottomNavItems({ sceneActive, playthroughActive = false }) {
  const needsScene = !sceneActive;
  return [
    { key: 'story', label: 'Story', icon: 'mdi-script', disabled: needsScene },
    { key: 'world-editor', label: 'World Editor', icon: 'mdi-earth-box', disabled: needsScene },
    { key: 'director', label: 'Director', icon: 'mdi-bullhorn', disabled: needsScene || !!playthroughActive },
    { key: 'settings', label: 'Settings', icon: 'mdi-cog', disabled: false },
    { key: 'more', label: 'More', icon: 'mdi-dots-horizontal', disabled: false },
  ];
}

export function navTarget(key) {
  switch (key) {
    case 'story':
      return { tab: 'main' };
    case 'world-editor':
      return { tab: 'world' };
    case 'director':
      return { drawer: 'directorConsole' };
    case 'settings':
      return { tab: 'settings' };
    case 'more':
      return { sheet: true };
    default:
      return {};
  }
}

// Tabs the bottom bar has no button for.
const BAR_TABS = ['main', 'world', 'settings'];

export function moreTabs(availableTabValues) {
  return availableTabValues.filter((value) => !BAR_TABS.includes(value));
}

// The phone's scene menu chip says how many of its toggles are on. An option
// marked `action` (Replay) is not a setting, and a status that is a warning
// string (auto-save before the first manual save) is not "on".
export function quickToggleCount(options) {
  return options.filter((option) => !option.action && option.status() === true).length;
}
