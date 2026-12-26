# Mobile UI pass

## Why

The user plays from a phone over Tailscale. With the persistent session in
place, the remaining problem is the UI: on a 390–412 px screen key parts of
the app are unreachable or unreadable. The user named the director's
recommended actions being cut off ("…") as the one irredeemable issue.

Three surveys (scene view, director/side panels, world editor/worlds) drove a
headless phone browser at 390x844, 412x915 and 844x390 and read the code
behind each problem. 50 findings, in `mobile-ui-findings/` (scene `S*`,
director/panels `D*`, world editor `W*`; their screenshot paths pointed into a
scratch folder and are gone). This document turns them into one plan.

## Goals

- Everything the user does on desktop is reachable and usable one-handed on
  a 412 px phone in portrait: play a scene, read and pick suggestions, use
  director chat, open settings/clients/agents, edit the world, add character
  images.
- Desktop layout stays as it is (changes apply below Vuetify's `md`
  breakpoint, or on coarse pointers where the issue is touch, not width).

## Non-goals

- A separate mobile app or a redesign of the desktop UI.
- Landscape-specific layouts beyond "nothing breaks".
- Upstream-style refactors of components we don't otherwise touch.

## Anti-goals

- Hiding features on mobile to make things fit.
- Changes that make upstream merges painful: prefer shared helpers, Vuetify
  defaults and small per-component edits over rewrites.

## Blockers found (must be fixed first)

| ID | Problem |
|---|---|
| S1/W3 | App-bar tab strip has ~0–190 px: Home, Worlds, World Editor, Mods, Templates, Prompts unreachable with a scene open |
| S2/D1 | App-bar icons run off-screen: Settings, Clients/Agents unreachable (Debug clipped) |
| S3 | Director suggestions cut off with "…"; their Regenerate/Settings buttons pushed out of view |
| W1 | Character/scene images can only be added by drag-and-drop – impossible on a phone |
| W2 | fantasymate World tab: fixed 260 px tree leaves ~90 px for the page |
| D3/S13 | Inputs not pinned: scene input and director chat input scroll away with the content |

## Approach

### Decisions (made by the user, 2026-12-25)

Chosen: **A. bottom navigation bar** and **Enter inserts a newline on touch devices** (send button sends).


1. **Mobile navigation** (S1, S2, W3, D1). Options:
   - **A. Bottom navigation bar (recommended):** on phones, the main screens
     move to a thumb-reachable bar at the bottom – Scene, World Editor,
     Worlds, Director, More – and "More" opens a sheet with Mods, Templates,
     Prompts, Settings, Clients/Agents, Debug, Help. The top bar keeps only
     the wordmark and scene status. Familiar on phones; costs ~56 px of
     height, and the scene input sits just above it.
   - **B. Hamburger menu:** a menu button at the top opens a drawer listing
     every tab and tool. Keeps the full height for the story; everything is
     two taps away and at the top of the screen.
   - **C. Scrollable tab strip + overflow menu:** smallest change: tabs
     scroll sideways, icons collapse into a "⋮" menu. Least work; tabs stay
     hard to hit and hidden off the edge.
2. **Enter key on a phone** (S8). Options: **on touch devices Enter inserts
   a newline and the send button sends (recommended)**, or keep Enter = send
   everywhere (then multi-line messages are impossible on a phone).

### Builder's calls (stated so they can be corrected)

- One shared `useMobile()` helper (Vuetify `useDisplay().smAndDown` +
  `(pointer: coarse)` for touch) used everywhere instead of ad-hoc checks.
- Global Vuetify defaults in the plugin: `VTabs: { showArrows: true }`,
  tooltips disabled on touch, list/card titles allowed to wrap where content
  is prose.
- One `ResponsiveDialog` wrapper (fullscreen + scrollable on `xs`,
  horizontal tabs instead of vertical, `cols="12" md="N"`), adopted by the
  dialogs the surveys flagged.
- Drawers on mobile: closed by default (incl. the left WORLD drawer and the
  Clients drawer when unconfigured), mutually exclusive, a close (X) in each
  header, closed after picking an item, width `min(Npx, 90vw)`.
- Tap targets ≥ 40 px on coarse pointers (chips used as buttons go from
  x-small to small with a min height).
- Hover/double-click/Tab-key affordances get explicit tap equivalents.

## Phases

Each phase is shippable on its own and gets e2e checks at a 412x915 viewport.

1. **Shell** – navigation (decision 1), drawers rules, status bar condensed
   (S6), global defaults, `useMobile`, `ResponsiveDialog`, Reconnecting chip
   and "Open on another device" overlay readable (S15, S16), onboarding
   title (D13), unconfigured-drawer behaviour (W17).
   Covers S1, S2, S5, S6, S14, S15, S16, D1, D2, D6, D7, D10, D13, W3, W4,
   W16, W17.
2. **Scene play** – suggestions and UX choices wrap, buttons out of the card
   title (S3, S4); scene as a 100dvh flex column with the input pinned
   (S13) and `interactive-widget=resizes-content`; tool rows compacted (S12);
   act-as menu (S7); Enter behaviour (S8); message actions on tap, bigger
   targets, edit without double-click, narrower gutters (S9, S10, S11, S18,
   S19); error dialog via `ResponsiveDialog` (S17).
3. **Director console** – chat as a flex column with pinned input (D3);
   toolbar wraps / collapses into a menu (D4); Confirm/Reject and message
   controls ≥ 40 px (D5); text labels on tabs (D6).
4. **Dialogs and settings** – `ResponsiveDialog` adopted by client, agent,
   app settings pages, visual library, scene asset dialogs (D8, D9, D11,
   D12, W12).
5. **World editor and Worlds** – upload button + file input next to
   drag-and-drop (W1); World tab tree becomes a drawer/stack with Back below
   `md` (W2); character page header and visuals tabs (W5, W6); header and row
   overflow, tap targets (W7–W11); toolbar and templates (W13, W15); landing
   (W14).

Order is by user impact: phase 1 unblocks reaching anything; phase 2 is
where the user spends their time (and holds the named issue); 3–5 follow.

## Testing

- e2e (Playwright, existing harness) at 412x915 with `is_mobile`/touch: per
  phase, the flows it fixes (switch screens, open settings, read a wrapped
  suggestion, send from a pinned input, open director chat and send, add a
  character image via file picker, navigate the World tree).
- A screenshot pass per phase at 390x844, 412x915, 844x390 and desktop
  1400x1000 to confirm desktop is unchanged.
- Not covered by automation: the soft keyboard overlapping inputs (headless
  Chromium can't show it) – check on the phone after each deploy.

## Not surveyed (left to the builder to check while there)

Landscape at depth, Visual Library/Generate dialogs opened from the editor,
History add-entry, Pins, Context DB, Suggestions panels, and the fm World's
languages/names/connections/draft pages at depth (blocked by W2 during the
survey).
