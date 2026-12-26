# Mobile survey: scene play view (prefix S)

Method: isolated app, Playwright, 412x915 / 390x844 / 844x390, is_mobile + touch, dpr 2. Scene seeded with narrator/character messages; director/time/context/choice/UX messages injected through the socket; "ready" state faked in the page (my run had no model, so the app thought it was unconfigured and kept re-opening the Clients drawer; that is a test artefact and not reported).
Screens: all in `/tmp/claude-1000/s/180454753134/scratchpad/mobile/scene-work/` (abbrev. `W/`). Real-run shots: `/tmp/claude-1000/s/180454753134/scratchpad/realtest/shots/`.
Component root: /home/skeleton/Projects/fantasymate/talemate/talemate_frontend/src/components (abbrev. `C/`).

Note on drawers: Vuetify already makes `v-navigation-drawer` temporary (scrim, `--mobile`) below 1280 px, and clamps width to the viewport. So the drawer problem is "opens by default and is too wide", not "permanent".

---

## S1 — App-bar tabs are invisible on a phone (cannot switch Home / Worlds / World Editor / Mods / Templates / Prompts / Settings)
- Where: app bar, any scene/tab view, 390 and 412 wide.
- What: the `v-tabs` slide-group gets width 0 (measured: `header .v-slide-group` width 0; tabs sit at x 151..1189 inside it). The nav icons take all the room, so the only way to change tab is gone. Landscape (844) shows ~340 px of tabs (scrollable) so it works there only.
- Severity: **blocker**
- Shots: `W/h-412x915-top.png`, `W/e1-scene.png`; landscape `W/m-844x390-bottom.png`
- Cause: C/TalemateApp.vue:54-119 (one `v-app-bar` with wordmark 104 px + 2-3 nav icons + 6 more 48 px icons; `v-tabs` is flex-shrunk to 0, `v-spacer` also 0).
- Fix: on `$vuetify.display.smAndDown` hide `v-tabs` and the secondary icons from the bar and put the tab list in a navigation menu/bottom sheet behind one hamburger (v-menu or `v-bottom-navigation` with the 3-4 main tabs: Home, Worlds, Scene, World editor; rest under "More"). Shared fix with S2.

## S2 — App-bar icons run off-screen: Settings (cog) and Clients/Agents are unreachable, Debug half clipped
- Where: app bar, 390 and 412 wide.
- What: 6 right-hand icons at 48 px + wordmark + nav icons = ~500 px. At 412 the cog is at x 404-452 (8 px visible) and Clients/Agents at 452-500 (off-screen); at 390 debug is also clipped (356-404). No overflow scroll. Result: App Settings and the Clients/Agents drawer cannot be opened from the phone (the Clients drawer only auto-opens when not ready).
- Severity: **blocker**
- Shots: `W/h-412x915-top.png`, measurements in `W/ex14.py` output (icons `404+48`, `452+48`)
- Cause: C/TalemateApp.vue:80-118 (Director console widget, VoiceLibrary, VisualLibrary, Help, Debug, Settings, Clients/Agents all always inline); wordmark `ml-3 mr-2` at :55.
- Fix: below `sm`/`md` keep at most 3 icons (Sidebar toggle, Director console, overflow "⋮"); move Help, Debug, Settings, Clients/Agents, Visual/Voice library into a `v-menu` (or the same nav sheet as S1). Hide the wordmark text (`FmWordmark` size xs / icon only) on `xs`. Use `density="compact"` + `size="small"` on icons (40 px).

## S3 — Director suggestions ("recommended actions") are cut off with "…" and cannot be read
- Where: PlayerChoiceMessage under the last message.
- What: each choice is one nowrap line with ellipsis (choice 1 is 674 px of text in a 260 px box). Same for the card title "The Director suggests some a…" which also pushes the **Regenerate** and **Settings** buttons out of the card (title scrollWidth 615 vs 292): they are invisible and untappable on a phone.
- Severity: **blocker** (the user's "irredeemable" issue)
- Shots: `W/k-412x915-choices.png`, real run `realtest/shots/04-reopened.png`
- Cause: Vuetify's `v-list-item-title` is `white-space: nowrap; text-overflow: ellipsis` (computed: nowrap/ellipsis); C/PlayerChoiceMessage.vue:19-22. `v-card-title` is also nowrap (:9-15, buttons inside the title).
- Fix: PlayerChoiceMessage.vue: `<v-list-item-title class="text-wrap">` (or `style="white-space:normal"`), and give the `v-list-item` `min-height` auto / `lines="three"`; move Regenerate/Settings out of `v-card-title` into a wrapping `d-flex flex-wrap ga-2` row (or `v-card-actions`) and give the title `class="text-wrap"`. Item padding `py-2`. Same fix for S4. A global safety net: `.v-list-item-title{white-space:normal}` inside `.scene-container` (SceneMessages scope).

## S4 — UX "choice" prompts (UxElementChoice) truncate the same way
- Where: scene `ux` messages of kind choice/multi-select.
- What: long option labels end in "…"; checkbox variant is `v-checkbox label` (wraps, ok) but single choice is `v-list-item-title` (cut).
- Severity: **major**
- Shot: `W/k-412x915-ux.png`
- Cause: C/UxElementChoice.vue:3-14.
- Fix: same as S3 (`class="text-wrap"` on `v-list-item-title`). One shared fix with S3.

## S5 — Left WORLD drawer opens on every scene load and covers the story; it is 300 px of a 412 px screen
- Where: left drawer (scene image + characters/places list).
- What: `sceneDrawer` defaults to true, so after loading a scene on a phone the user first sees the drawer over the text (and the cover-image placeholder is ~800 px tall when no image, pushing WORLD below the fold). Closing needs scrim tap or the small arrow icon. It re-opens when the scene reloads (`setNavigation('game')`).
- Severity: **major**
- Shots: `W/e0-leftdrawer.png`, `W/d0.png`, real: `realtest/shots/04-reopened.png`
- Cause: C/TalemateApp.vue:693 (`sceneDrawer: true`), :126 (`:model-value="sceneDrawer && sceneDrawerTab"`), :937-940 (width 300/400 fixed); `setNavigation` :1830.
- Fix: initialise `sceneDrawer` from `!this.$vuetify.display.mdAndDown` (and don't force-open it on scene load on mobile); width `min(300, 85vw)` and make the cover image `max-height: 30vh` / aspect-ratio box on mobile so characters list is visible. Prompts tab width 400 (:939) must also clamp.

## S6 — Status bar (clients/agents chips, connected, sound queue, version) overflows and clips
- Where: top `v-system-bar`.
- What: with a few busy clients/agents, the chips push the bar wider than the screen: the left items (clients icon, "connected") scroll off-left and are clipped (`…ator`), "0 sound(s) queued" wraps and "queued" spills onto the app bar. When not ready the "Configuration required" text also wraps outside the 24 px bar. The activity is the only visible feedback while generating, and it's unreadable.
- Severity: **major**
- Shots: `W/n-systembar-busy.png`; real run `realtest/shots/04-reopened.png` (client/agent chips crammed)
- Cause: C/TalemateApp.vue:5-51 (fixed 24 px `v-system-bar`, no wrap/overflow, `AudioQueue` text not hidden), C/AudioQueue.vue:2.
- Fix: below `sm`: show only icon + count ("2 busy") or only busy chips; `overflow-x:auto; flex-wrap:nowrap`, hide `sound(s) queued` text when queue is 0, hide version, put "Configuration required" as an icon only. Optionally make the bar `height: auto; min-height:24px`.

## S7 — Act-as can't be reached on a touch device (Tab key only)
- Where: scene message input.
- What: switching who you speak as (player / other character / narrator) is `@keydown.tab="cycleActAs"`; there is no button. Soft keyboards have no Tab.
- Severity: **major**
- Cause: C/SceneMessageInput.vue:15 and :445-481; hint text only.
- Fix: add a small `v-btn`/`v-menu` ("Acting as: Mira") in the prepend slot (next to the auto-fix button, :19-23) listing player, active characters, Narrator, emitting `update:actAs`. Keep Tab as shortcut.

## S8 — Enter always sends; no way to insert a newline on a phone
- Where: message input.
- What: `@keydown.enter.prevent="onEnter"` and only Shift+Enter makes newline (:384). A soft-keyboard Enter key sends the half-written message — conflicts with the user's wish for long multi-line prompts and draft keeping.
- Severity: **major** (data-loss-ish: accidental send)
- Cause: C/SceneMessageInput.vue:10, :379-395.
- Fix: on `display.smAndDown`/coarse pointer (`matchMedia('(pointer: coarse)')`) let Enter insert a newline and use only the send button; set `enterkeyhint="enter"` on the textarea. (Draft persistence: store `inputValue` in localStorage per scene in the same component.)

## S9 — Message action toolbar is hover-driven; chips are 20 px tall; "Double-click to edit"
- Where: Character/Narrator/Context/Time messages (Create Pin, Fork, Continue, Time Passage, Visualize, TTS, Revise, Illustration).
- What: toolbar only appears while `hovered` (mouseover). On touch it appears after a tap (emulated mouseover) and stays until another tap; chips are `size="x-small"` = 20 px high, spaced `ml-2`, so mis-taps are likely. Editing is documented as "Double-click to edit" - double-tap is awkward and zooms/selects on mobile; there is no explicit Edit button.
- Severity: **major**
- Shots: `W/j-412x915-tapped-msg.png`; measured chip heights 20-26 px
- Cause: C/CharacterMessage.vue:2,64 (`@mouseover="hovered=true"`, `v-if="hovered"`), NarratorMessage.vue:2,56, ContextInvestigationMessage.vue:2,57, TimePassageMessage.vue:3,12; C/MessageToolbar.vue:2-60 (x-small chips + hint text).
- Fix: on coarse pointer show an always-visible "⋮" button per message opening a `v-menu` (or bottom sheet) with the same actions incl. an explicit "Edit"; use `size="small"` chips (≥32 px) with `ga-2` in the toolbar; replace `@dblclick` edit with long-press/menu on touch.

## S10 — Per-message close (delete) "x" is a 40 px target on the right edge, always rendered
- Where: every message.
- What: the faint "x" deletes the message; on a phone it's next to where you scroll/tap, with no confirm visible (not tested to avoid destroying data).
- Severity: **minor**
- Shot: `W/e1-scene.png`
- Cause: C/CharacterMessage.vue:3-6 / :483-490 (`.close-button` opacity 0.4; hover raises to 1, no hover on touch), same in NarratorMessage.vue:418, TimePassageMessage.vue:87.
- Fix: hide on coarse pointers and move "Delete" into the S9 message menu (with confirm).

## S11 — Quick-setting chips (Auto Save / Auto Progress / Settings / instructions / Experimental) are tiny and tooltips stick
- Where: row above the tool bars.
- What: `size="x-small"` chips are 20-26 px high (toggles for Auto Save / Auto Progress are the main play toggles). The tooltip "AI automatically progresses after player turn." was left floating over the content in several shots (it is hover-tooltip on `v-chip`; on touch, tap then leaves it open until tapping elsewhere), covering the Director suggestions area. "Instructions" and "Experimental" chips only show text in a tooltip, unreadable on touch.
- Severity: **minor/major**
- Shots: `W/f0-bottom.png`, `W/k-412x915-choices.png`
- Cause: C/SceneTools.vue:6-29 (v-tooltip + x-small chip), :31-47 (instructions/Experimental are tooltip-only), C/SceneToolsSettings.vue:5.
- Fix: `size="small"` on mobile, `open-on-hover` off / `open-on-click` and `open-delay` for tooltips on touch (global: set `VTooltip` default `openOnHover: false`/`openOnClick: true` when `display.mobile`), make Instructions chip open a dialog.

## S12 — Tool rows take ~330 px of the screen; tools are two stacked cards with icon-only buttons
- Where: scene controls above the input (keyboard/regen/nuke row; actor, narrator, director, time, world, creative, visualize, save row).
- What: 8 icon-only buttons (48 px, ok targets) in a card wrapping to 2 lines + a second card + chip row + input = about half of the screen height is controls; in landscape (390 high) the story shows ~100 px. All icons rely on hover tooltips for meaning (no labels). Menus themselves (Save incl. "Close scene", Time, World, Visualize, Creative, Director, Narrator) open as anchored `v-menu`s that fit in 412 and 844x390 and are usable. Submenus ("Minutes >", "Mira >") fly out sideways and were not checked beyond the first level.
- Severity: **minor** (works) / major in landscape
- Shots: `W/i-montage.png` (all 8 menus), `W/m-844x390-bottom.png`, `W/m-844x390-savemenu.png`
- Cause: C/SceneTools.vue:75-200 (`hotbuttons-section-1/2`, `v-card-text pa-2`, `d-flex flex-wrap`), `.scene-controls` in C/TalemateApp.vue:316-340 (document flow, not sticky).
- Fix: on mobile collapse the two cards into one horizontally scrollable row (`flex-nowrap overflow-x-auto`) or a single "Tools" FAB/bottom sheet; keep message input pinned (see S13); hide the quick chips behind the sheet.

## S13 — The page itself scrolls; the input and tools are only reachable at the document bottom (no pinned input)
- Where: scene view.
- What: `<html>` is 1661 px tall at 915 viewport: messages + controls are in normal flow, `v-main` is `height:100%` but the document scrolls. After sending, the user must scroll to the end to see the input again; the fixed 48 px app bar + 24 px system bar overlap the first 72 px of content (text scrolls under it, cut mid-line: see top of every shot). The on-screen keyboard (visual viewport) will cover the input unless the browser scrolls it; not verifiable in headless.
- Severity: **major**
- Shots: `W/e1-scene.png`, `W/f0-bottom.png`, `W/m-844x390-bottom.png`
- Cause: C/TalemateApp.vue:122 (v-main `height:100%`), :233-245 (`v-container fluid style="height:100%"`, `scene-view` not a scroll container), CSS `.scene-container` :2298-2305 (`overflow-x:auto`, `flex-shrink:0`).
- Fix: make `.scene-column` a flex column with `height: calc(100dvh - 72px)`; `.scene-view` `flex:1; overflow-y:auto`; controls `flex:none` (input stays at the bottom even with keyboard when `interactive-widget=resizes-content` is added to the viewport meta in index.html:6).

## S14 — Right drawers (Director console 400, Help 400, Debug 400, Clients/Agents 350) fixed widths
- Where: Director console / Help chat / Debug / Clients+Agents drawers.
- What: widths are fixed in px; at 412 they leave a 12-62 px sliver of scrim; at 390 Vuetify clamps to full width (fine). Because the Clients drawer is 350 and Director is 400 they don't line up (different left edge). Director console header toolbar controls are cramped (Normal / Confirm On / counters in one row) but usable. Contents were readable.
- Severity: **minor**
- Shots: `W/l-montage.png`
- Cause: C/TalemateApp.vue:181 (`width="350"`), :206/:211 (`rightToolsDrawerWidth`), :218 (`width="400"`), :986-996.
- Fix: `:width="$vuetify.display.xs ? $vuetify.display.width : N"` for all right drawers (a shared computed), and add a visible close (X) button in each drawer header on mobile (only scrim tap closes them today).

## S15 — "Reconnecting…" chip is crushed to an icon
- Where: app bar, when the socket drops.
- What: chip sits between tabs and icons; with no space it shrinks to a ~20 px spinner shape wedged between icons, text not visible (status bar does say "disconnected"). On a phone that sleeps often (Tailscale) this is the commonest state change.
- Severity: **minor**
- Shot: `W/l-412x915-reconnecting.png`
- Cause: C/TalemateApp.vue:85.
- Fix: show it as a full-width `v-banner`/snackbar-style strip under the app bar on `xs` (`position: fixed; top: 72px`), or put the state in the status bar (it is already there: "disconnected").

## S16 — "Open on another device" overlay is a tiny card, no explanation
- Where: `takenOver` overlay.
- What: 290 px-wide card with just a title + "Use here"; works, the overlay scrim lets scene text show through and appears to float left-ish at 412 (card at x 61-351). No body text explaining why.
- Severity: **minor**
- Shot: `W/l-412x915-takenover.png`
- Cause: C/TalemateApp.vue:445-455 (`v-overlay` + `v-card max-width=420`, no text, no `width`).
- Fix: `<v-card width="min(420px, 92vw)">`, add one line of body text, larger "Use here" button (`block`, `size="large"`).

## S17 — Generation Error dialog: fits, but big
- Where: GenerationErrorDialog.
- What: fits 412 (width 500 clamps), ok. 3 text-only buttons spread across; "1 more error pending" is readable. Appears repeatedly and stacks when the world-state agent fails; each needs a tap. Buttons ~48 px tall - fine.
- Severity: **minor**
- Shot: `W/d0.png` (also `W/ex1`)
- Cause: C/GenerationErrorDialog.vue:2 (`width="500"`).
- Fix: none required; optionally `max-width="95vw"` and an "Ignore all" button when several are pending.

## S18 — Message text column wastes width: ~40 px left gutter + ~45 px right (close button) on a 412 px screen
- Where: scene messages.
- What: text starts at x≈40 (container 16 + col `pl-2` + alert padding) and wraps ~40-45 px before the right edge (close-button gutter), so about 330 of 412 px is used. Not broken, but uncomfortable for a reading app.
- Severity: **minor**
- Shot: `W/e1-scene.png`
- Cause: C/TalemateApp.vue:233 (`v-container fluid`, `v-col ... pl-2`), v-alert default padding in message components (`CharacterMessage.vue:2`, `NarratorMessage.vue:2`).
- Fix: on `xs`: `v-container class="pa-1"`, drop `pl-2`, `v-alert` `class="px-2"`, and (with S10) remove the close column.

## S19 — Director/time/context messages: minor layout
- Director action chips ("Kethrun x", "Mira x"), time message and context message render fine at 412; the director chips wrap one per line. No truncation observed. Info only.
- Shot: `W/g-412x915-choices.png`

---
## Patterns
1. **The app bar was designed for desktop** (everything inline, always visible): tabs and half of the icons vanish (S1, S2); a single "compact app bar on `smAndDown`" fix covers both. Shared helper: a `$vuetify.display.smAndDown` computed in TalemateApp.vue.
2. **Vuetify default `nowrap` on `v-list-item-title`/`v-card-title`** causes every truncated list (S3, S4; probably in other areas too). One global CSS rule `.v-list-item-title{white-space:normal}` (scoped to scene) plus `text-wrap` on titles.
3. **Hover-only affordances**: message toolbars (S9), tooltips for meaning (S11, S12), `@dblclick` edit, Tab key for act-as (S7), Shift+Enter newline (S8). Introduce a `isTouch` (`matchMedia('(pointer:coarse)')`) flag and give each an explicit button/menu.
4. **Hard-coded drawer widths and defaults** (S5, S14): compute widths from `display.width`, default-closed on mobile.
5. **Page-level scrolling instead of a pinned input** (S13) + stacked tool cards (S12): needs a 100dvh flex column layout for the scene on mobile, plus `interactive-widget=resizes-content`.
6. **x-small chips (20 px)** used as buttons across the scene UI (S9, S11): use `size="small"` and `min-height:32px` on coarse pointers.
