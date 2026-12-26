# Mobile UI pass

## Why

The user plays Talemate from a phone over Tailscale. With the persistent
session in place (branch `phone`: upstream 0.40.1 + persistent session +
`@`/`~` input change), the remaining problem is the UI: on a 390–412 px screen
key parts of the app are unreachable or unreadable. The user named the
director's recommended actions being cut off ("…") as the one irredeemable
issue.

History: a first survey ran on the user's experimental fork (0.39.0 base).
The user then moved the phone work onto clean upstream 0.40.1, so two surveys
re-ran on branch `phone` at 390x844, 412x915 and 844x390, measuring each
problem and reading the code behind it: 50 findings in `mobile-ui-findings/`
(`play.md`: app shell and play, `P*`; `edit.md`: settings, dialogs, editor,
`Q*`; `carryover.md`: two items from the port's final review).

## Goals

- Everything the user does on desktop is reachable and usable one-handed on
  a 412 px phone in portrait: play a scene (incl. 0.40's playthrough mode),
  read and pick suggestions, use director chat, configure clients and agents,
  edit the world, add character images.
- Desktop layout stays as it is (changes apply below Vuetify's `md`
  breakpoint, or on coarse pointers where the issue is touch, not width).

## Non-goals

- A separate mobile app or a redesign of the desktop UI.
- Landscape-specific layouts beyond "nothing breaks".
- Refactors of components we don't otherwise touch.

## Anti-goals

- Hiding features on mobile to make things fit.
- Changes that make later upstream merges painful: prefer shared helpers,
  Vuetify defaults and small per-component edits over rewrites.

## Blockers found (fixed first)

| ID | Problem |
|---|---|
| P1/Q1 | App-bar tab strip is 0 px wide with a scene open: no tab can be tapped (Story, World Editor, Mods, Templates, Prompts, Settings, Home) |
| P2 | Right icon group overflows: Clients/Agents half off-screen |
| P6 | Director suggestions cut off with "…"; Regenerate/Settings buttons off-screen |
| P19 | Playthrough toolbar: scrubber collapses to 0 px, Fork/Restart/Exit off-screen |
| Q2 | Settings › Clients: list/editor split crushes every field (69 px wide) |
| Q4 | Character/scene images can only be added by drag-and-drop or paste |
| P14/P20 | Scene input and director chat input not pinned |

## Decisions (made by the user, 2026-12-25)

- **Bottom navigation bar** on phones (chosen over a hamburger menu and over
  scrollable tabs + overflow menu). Main screens in a thumb-reachable bar;
  "More" opens a sheet with everything else; the top bar keeps only the
  essentials.
- **Enter inserts a newline on touch devices**; the send button sends.

## Builder's calls (stated so they can be corrected)

- Bottom bar items: **Story, World Editor, Director, Settings, More**. The
  user's approved list was Scene, World Editor, Worlds, Director, More;
  Worlds was a fantasymate tab that upstream doesn't have, so its slot goes to
  Settings, which in 0.40 holds client and agent configuration. "More": Home,
  Mods, Templates, Prompts, Clients/Agents drawer, Visual Library, Voice
  Library, Help, Debug, theme switcher.
- One shared helper module for phone/touch rules (Vuetify `smAndDown` for
  width, `(pointer: coarse)` for touch).
- Global Vuetify defaults: `VTabs` show arrows, tooltips disabled on touch.
- One `ResponsiveDialog` wrapper (fullscreen on phones) and one list/editor
  pattern for Settings pages (list becomes a select above the editor).
- Drawers on phones: closed by default, one at a time, a close (X) in each,
  closed after picking an item, widths capped to the viewport, the
  not-configured Clients drawer opens once per session, not on every status
  update.
- Tap targets ≥ 40 px on coarse pointers.
- Hover/double-click/Tab-key affordances get tap equivalents.
- From the port's review: a typed draft is kept until the backend
  acknowledges the message; the input's placeholder mentions both `@` and `~`.

## Phases

1. **Shell** – helpers and defaults, bottom navigation, More sheet, app bar
   and status bar, drawers.
2. **Scene play** – suggestions and UX choices wrap; pinned input; compact
   tools and header; input on touch (Enter, act-as, drafts, placeholder);
   message actions on tap; playthrough toolbar.
3. **Director console** – pinned chat input, toolbar, bigger controls,
   labelled tabs.
4. **Settings and dialogs** – list/editor pages, tables, fullscreen dialogs.
5. **World editor and the rest** – image upload by tap, character page,
   visuals tabs, pins, Mods, Templates, landing.

Order is by user impact. Each phase gets e2e checks at a 412x915 touch
viewport and a check that desktop is unchanged.

## Testing

- Playwright e2e (the branch's harness) at 412x915 touch per fixed flow;
  desktop 1400x1000 checks that nothing changed there.
- A final sweep for horizontal overflow at 390x844, 412x915, 844x390.
- Not automatable: the soft keyboard over the inputs — a manual check on the
  phone after deploy.

## Not surveyed (left to the builder to check while there)

Create-new-scene flow (needs a model), Prompts with real data, the World
tab's entry list and Suggestions panel in depth, soft-keyboard overlap;
landscape and 412x915 were spot-checked on the edit side.
