# Mobile re-survey, area P: app shell and play (upstream 0.40.1, branch `phone`)

(Screenshots referenced below lived in a git-ignored folder and are not kept.)

Method: isolated app (ROOT `.superpowers/mobile-survey/play`), Playwright/Chromium at 390x844, 412x915 (is_mobile, touch, dpr 2) and landscape 844x390; scene `play1` seeded with narrator/character messages, then `request_input`, `player_choice`, `ux`, `time`, `director`, `context_investigation` and `generation_error` frames injected on the page's backend socket. "Ready" state faked (`vm.ready/busy/inputDisabled`); the unconfigured-app artefacts (clients drawer and onboarding wizard re-opening, "Configuration required") are not reported. Playwright taps do not synthesize the mouse-compat `mouseover` that real Chrome on Android sends, so hover-driven UI was checked with `.hover()` and tooltip stickiness could not be reproduced (see P24).
Screenshots: `play-work/` (abbrev. `W/`), prefixes `p390-`, `p412-`, `land-`. Components under `talemate_frontend/src/components` (abbrev. `C/`).
No app code was changed. App stopped at the end.

Measured facts used below: viewport 390, v-app-bar content scrollWidth 432 vs 390; system bar is 24 px high.

---

## P1 (old S1) App-bar tabs are invisible and unusable on a phone
- Where: app bar, any tab, portrait 390 and 412; landscape 844 partly.
- What: 7 tabs (Story 92..182, World Editor 182..314, Mods, Templates 404.., Prompts 525.., Settings 633.., Home 740..) are laid out starting at x=92, i.e. directly under the right-hand icon group (which also starts at x=92). `elementFromPoint` at every tab centre returns something else (all 7 `False` at 390 and 412). Nothing in the bar scrolls. Only way to leave the Story tab is the scene "x" or hidden paths. Landscape 844: Story/World Editor/Mods reachable, Templates is overlapped by the Director chip, Prompts/Settings/Home sit under the icons (unreachable).
- Severity: blocker.
- Shot: `W/03-scene-calm.png`, `W/land-21-bottom.png`.
- Cause: `C/TalemateApp.vue:73-82` (`v-tabs` with icon+title tabs, all `availableTabs`), `:84-120` (8 icon buttons, no responsive collapse), `v-app-bar density="compact"` at :57.
- Fix: on `$vuetify.display.smAndDown` hide tab titles (icons only, `show-arrows`) or replace the strip by a bottom navigation bar / a "Menu" button in the left drawer; collapse help/debug/theme/settings/clients into one overflow `v-menu`.

## P2 (old S2, D1) Right icon group overflows: Clients/Agents icon half off-screen
- Where: app bar, 390 and 412 portrait.
- What: right icons at x=92 (director), 140 (visual lib), 188 (help), 236 (bug), 284 (theme, new in 0.40), 332 (cog), 380 (application-cog, 48 wide). At 390 the Clients/Agents button shows a 10 px sliver, at 412 32 px; the cog is reachable (improvement vs 0.39 where it was off-screen) but the new theme switcher took the room. Since 0.40 client/agent config is also reachable from Settings pages, so impact is lower than before; the red "not ready" indicator on that button is hidden though.
- Severity: major (was blocker).
- Shot: `W/03-scene-calm.png`.
- Cause: `C/TalemateApp.vue:84-120` (ThemeSwitcher added at :104, application-cog at :113-118).
- Fix: as P1 (overflow menu below `md`); keep only help/Director + "more" visible.

## P3 (old S5, D2) Left scene drawer opens on every scene load and covers 300 of 390 px
- Where: scene view, first load, 390/412.
- What: `sceneDrawer` starts `true`; Vuetify makes the drawer temporary on mobile so it opens over the story with a scrim, 300 px wide (`W/02-scene.png`). Closing needs a scrim tap; reopening via the app-bar icon works. Stays the same on tab changes.
- Severity: major.
- Shot: `W/02-scene.png`, `W/10-left-drawer.png`.
- Cause: `C/TalemateApp.vue:729` (`sceneDrawer: true`), `:128` (`:model-value="sceneDrawer && tab !== 'home'"`), `:1018-1021` (`leftDrawerWidth` 300/400).
- Fix: default to `!$vuetify.display.mobile`; on mobile close it after navigation actions; width `min(300px, 85vw)`.

## P4 (old D2) Several drawers stack; right drawers cover the whole screen and have no close button
- Where: left, Clients/Agents (350), Director console (400), Help (400), Debug (450).
- What: each has its own flag; none closes the others. Measured with `settings`+`directorConsole`+`game` toggled: three active drawers at once (left 300 w, right 350 w at x=40, right 390 w at x=0), and the left one is painted on top of the Director console (`W/12-stacked.png`). Right drawers clamp to 390 (full screen), so there is no scrim area to tap; they close only via the same app-bar icon (still visible because drawers start below the bar). No in-drawer X. Debug is `width="450"` while the others use `rightToolsDrawerWidth` (inconsistent, harmless on mobile).
- Severity: major.
- Shot: `W/12-stacked.png`, `W/11-drawer-*.png`.
- Cause: `C/TalemateApp.vue:2108-2121` (`toggleNavigation` sets only its own flag), drawers at :128, :183, :210, :215, :220, :225 (`width="450"`).
- Fix: on mobile make drawers mutually exclusive in `toggleNavigation`/`setNavigation`; add an X in each right drawer header; `width` = `min(400px,100vw)`.

## P5 (old S6) Status bar overflows and clips
- Where: system bar (`v-system-bar`, 24 px).
- What: the audio queue block is a 195 px wide, 48 px high element in a 24 px bar ("0 sound(s) queued" wraps onto two lines and spills into the app bar, `W/03-scene-calm.png`); at 390 the "connected" chip is cut to "connecte" while any client/agent chip is shown (`W/12-stacked.png`); the first icon starts at x=-12 (scrolled/clipped). Version string squeezed at the right.
- Severity: minor.
- Shot: `W/03-scene-calm.png`, `W/12-stacked.png`.
- Cause: `C/TalemateApp.vue:8-52`, `C/AudioQueue.vue` (own text + slider + two buttons).
- Fix: hide client/agent chips, version and queue text under `sm`; keep the connection dot only; show the audio queue only while something is queued.

## P6 (old S3) Director suggestions ("recommended actions") are truncated and their Regenerate/Settings buttons are off-screen
- Where: `player_choice` message (the main user complaint).
- What: with three ~120 char suggestions at 390: each `v-list-item-title` has `scrollWidth` 975 / 811 / 677 vs `clientWidth` 246, `white-space: nowrap; text-overflow: ellipsis`, so only "Ask Ilsa quietly whether she tr…" is readable and there is no way to read the rest (no expand, no tooltip on touch). The title "The Director suggests som…" is cut too, and the Regenerate (x=406..511) and Settings (511..599) buttons sit past the 390 px edge, i.e. unreachable. Rows are 40 px high, the list is inset (x=32..310 of 390) wasting 80 px.
- Severity: blocker (the feature is unusable on a phone).
- Shot: `W/05-player-choice.png`.
- Cause: `C/PlayerChoiceMessage.vue:6-13` (`v-card-title` single-line with the two buttons inline), `:20-24` (`v-list-item-title` inherits Vuetify's nowrap/ellipsis), `v-alert` inset.
- Fix: `.v-list-item-title { white-space: normal }` with `min-height: 48px; padding-block: 12px` for these items; put Regenerate/Settings in a wrapping action row below the heading (`d-flex flex-wrap ga-1`); drop the left inset on xs. Same fix pattern for P7.

## P7 (old S4) UX choice prompts truncate the same way
- Where: `ux` element `kind: "choice"` (UxElementChoice, scene prompts, character creation etc.).
- What: choice labels `scrollWidth` 975 / 811 vs `clientWidth` 246, nowrap + ellipsis; multi-select (checkbox) variant not checked. Cancel/Continue buttons are default size and fit.
- Severity: major.
- Shot: `W/06-injected-msgs.png`.
- Cause: `C/UxElementChoice.vue:3-13` (`v-list-item-title`).
- Fix: as P6 (shared CSS class for list-choice titles).

## P8 (old S8) Enter always sends; no way to insert a newline on a phone
- Where: scene message input.
- What: `@keydown.enter.prevent="onEnter"`; only Shift+Enter inserts a newline, which a soft keyboard cannot do. Verified: typing "a" and pressing Enter sent it (input cleared, `inputDisabled` true). The input hint under the field is shown only while focused/typing (the `@`/`~` hint text is fine: "Write out the action Bob takes..." wraps to 2 lines at 390; there are no separate hint chips).
- Severity: major.
- Shot: `W/p390-20-at-hint.png`.
- Cause: `C/SceneMessageInput.vue:11` (`@keydown.enter.prevent`), `:319-336` (`onEnter`).
- Fix: on touch (`$vuetify.display.mobile` or `matchMedia('(pointer: coarse)')`) let Enter insert a newline (set `enterkeyhint="enter"`), send only through the (already 48 px) send button.

## P9 (old S7) Act-as can't be reached on touch
- Where: scene input.
- What: act-as cycles only on Tab (`@keydown.tab.prevent="cycleActAs"`, null -> `$narrator` -> characters). No button anywhere in SceneTools or the input (grep: no `actAs` in SceneTools*/SceneToolsActor). Also affects `@`/`~` which depend on "who acts".
- Severity: major.
- Cause: `C/SceneMessageInput.vue:18`, `:385-410` (`cycleActAs`).
- Fix: tap target on the `prepend-inner-icon`/label ("Bob acts") that cycles or opens a small menu of characters.

## P10 (old S9) Message toolbar is hover-driven with 20 px chips and "Double-click to edit"
- Where: Character and Narrator messages, other message types (Time Passage etc. share `MessageToolbar`).
- What: toolbar only renders while `hovered` (`@mouseover`), which a tap triggers only incidentally and never clears (no `mouseleave` on touch). Chips (`size="x-small"`) are 20 px high: "Editing locked/Double-click to edit." (91x20), "Create Pin" (79x20), "Fork" (52x20), "Time Passage". Editing needs `dblclick` on the text, and the hint itself says so. No pin/fork/TTS/visualize/continue reachable by an intentional touch.
- Severity: major.
- Shot: `W/09-msg-hover.png`.
- Cause: `C/CharacterMessage.vue:2,58,63`, `C/NarratorMessage.vue:2,52,55`, `C/MessageToolbar.vue:8-80` (x-small chips), `:92`.
- Fix: on touch show the toolbar on tap of the message (toggle `selected`), collapse the actions into a "..." menu with 40 px rows, replace the double-click hint with "Tap Edit".

## P11 (old S10) Per-message delete "x" is a small target on the right edge
- Where: every message row.
- What: `MessageCloseButton` is 32x32 (was 40), opacity 0.4, always rendered at x=338..370 beside the text, no confirmation; adjacent to scroll gestures.
- Severity: minor.
- Cause: `C/MessageCloseButton.vue:2-12` (`size="x-small"`, `.message-close-button`), used from every message component.
- Fix: put delete in the P10 toolbar/menu on touch; or keep but 40 px and with confirm.

## P12 (old S11) Quick-setting chips are 20 px high
- Where: `SceneTools` top row (Auto Save, Auto Progress, Settings) and the experimental/help chips.
- What: measured 20 px high (x-small), 3 chips; tap targets far under 40 px; `v-tooltip`s hold their explanations.
- Severity: minor.
- Cause: `C/SceneTools.vue:3-35,54-70` (`size="x-small"`).
- Fix: `size="default"` + min-height 40 px under `sm`.

## P13 (old S12) Tool rows take ~345 px of the screen and are icon-only
- Where: area above the input.
- What: `.scene-controls` is 345 px high at 390/412 (two stacked cards: hotbuttons-section-1 with busy/stop/regenerate/narrate 36 px buttons, and the tools card with 8 icon buttons wrapped over two rows in 48 px buttons, no labels; `aria-label`/title empty on all 12 buttons) = 41 % of the 844 px screen. In landscape 228 px of 318 px visible height. The tools are tooltip-only.
- Severity: major.
- Shot: `W/03-scene-calm.png`, `W/land-21-bottom.png`.
- Cause: `C/SceneTools.vue:104-` (`hotbuttons-section-1/2` as two `v-card`s), `C/TalemateApp.vue:350-371`.
- Fix: one horizontally scrollable icon row (or a bottom sheet "Tools" button) at 48 px; add `aria-label`s.

## P14 (old S13) Input and tools are not pinned; whole story scrolls to reach them
- Where: story tab.
- What: scrolling is now done by `.scene-scroller` (fixed, inner), so the document itself no longer scrolls (improvement). But `.scene-controls` is `position: static` outside playthrough: portrait scrollHeight 1024 vs 772 (input at y=766..884, below the fold after load), landscape scrollHeight 804 vs 318, so every turn needs a scroll to the bottom and the input sits below a 228 px tools block. The same `.scene-controls` is already `position: sticky; bottom: 0` in playthrough mode, so the pattern exists.
- Severity: major (landscape: blocker-ish).
- Shot: `W/p390-21-bottom.png`, `W/land-21-bottom.png`.
- Cause: `C/TalemateApp.vue:2688-2694` (sticky only under `.playthrough-active`), `:2619-2625` (`.scene-container`).
- Fix: make `.scene-controls` sticky bottom for all modes on mobile, collapsing tools behind a toggle (P13), `padding-bottom: env(safe-area-inset-bottom)`, `100dvh`.

## P15 (old S15) "Reconnecting…" chip is crushed
- Where: app bar when `!connected && reconnect`.
- What: chip width 20 px (icon only) at 390 (x=92), 64 px in landscape; it sits in a bar that already overflows.
- Severity: minor.
- Shot: `W/p390-16-reconnecting.png`.
- Cause: `C/TalemateApp.vue:86` (chip in the overflowing app bar).
- Fix: move to the system bar or a full-width banner under the app bar on mobile.

## P16 (old S16) "Open on another device" overlay
- Where: `takenOver` overlay (new persistent-session feature).
- What: card is 309 px wide, title and a "Use here" button (new vs old); fits at 390. It carries no explanation ("this session is open elsewhere; using it here disconnects the other device") and the button is a plain text button (36 px).
- Severity: minor.
- Shot: `W/p390-17-takeover.png` (the wizard behind it is a test artefact).
- Cause: `C/TalemateApp.vue:489-499`.
- Fix: add one sentence of body text and a `variant="flat"` button.

## P17 (old S17) Generation error dialog
- Where: `generation_error`.
- What: 342x273 at 390, buttons 36 px, nothing overflows; long error messages wrap. The "Ignore" explanation exists only as a tooltip (consequence "may cause consistency issues" is hidden on touch).
- Severity: minor (mostly gone).
- Shot: `W/p390-15-error-dialog.png`.
- Cause: `C/GenerationErrorDialog.vue:22-28`.
- Fix: show the Ignore warning as text.

## P18 (old S18) Message text column wastes width
- What: text is x=32..310 (278 px of 390, 71 %); 16 px scroller padding + 16 px alert gutter left, close button 32 px + gutter right (412: 300 px of 412).
- Severity: minor.
- Cause: `C/TalemateApp.vue:2615-2617` (16 px padding), `v-alert` close slot per message.
- Fix: reduce padding to 8 on xs, overlay the close button on touch.

## P19 (new) Playthrough toolbar overflows; scrubber collapses to 0 and Fork/Restart/Exit are off-screen
- Where: playthrough mode (new in 0.40), portrait 390 and 412.
- What: `.playthrough-tools` is a single non-wrapping `d-flex` row: Advance/Cancel (90x28), narration, auto-advance, chapter list (40x40 each), the scrubber (`width: 0`), progress readout, "Fork from here" (x=296..419), "Restart" (419..501) and "Exit" (501..564). `.scene-controls` scrollWidth 548 vs clientWidth 358; "Exit" starts at x=501 on a 390 screen, so leaving playthrough on a phone means sideways-swiping a row nobody knows scrolls (`.scene-container { overflow-x: auto }`). The scrubber, the main control of the mode, is unusable (0 px). Buttons are `size="small"` (28 px high). In landscape 844 it fits (scrubber 254 px). The app bar also drops the Director and node-editor buttons in this mode (by design).
- Severity: blocker for playthrough on a phone.
- Shot: `W/p390-18-playthrough.png`, `W/p390-19-playthrough-adv.png`; landscape fits `W/land-18-playthrough.png`.
- Cause: `C/PlaythroughTools.vue:2-3` (`d-flex align-center`, no wrap), `:247-261` (`.scrubber flex: 1 1 auto; min-width: 0`, readout `min-width: 72px`), buttons `size="small"`.
- Fix: two rows under `sm`: row 1 scrubber + readout (full width), row 2 Advance/narration/auto/chapters/overflow menu holding Fork, Restart, Exit; make Exit always visible; 40 px buttons.

## P20 (old D3) Director console chat input is not pinned
- Where: Director Console > Chats (drawer at 390).
- What: `.message-container` is `flex: 1; overflow: auto; min-height: 200px` but its ancestors have no fixed height; with 20 extra rows it grew to 1712 px (its own scrollHeight 1712), the drawer content scrollHeight 2007 vs 772 and the textarea moved to y=2033 (portrait) / y=2033 in landscape where the drawer's visible height is 318. With 0-1 messages it looks fine (input at y~503 of 844 with dead space below), so it only breaks once the chat grows, i.e. in real use.
- Severity: major (blocker in landscape).
- Shot: `W/14-chat-filled.png`, `W/11-drawer-directorConsole.png`.
- Cause: `C/DirectorConsoleChatMessages.vue:149-153`, `C/DirectorConsoleChats.vue` (root/card height), `C/DirectorConsole.vue` (tab window not height-bound).
- Fix: drawer content `d-flex flex-column; height: 100%` (dvh), tab window `flex: 1; min-height: 0`, `.message-container { min-height: 0; flex: 1 1 0; overflow-y: auto }`, input row `flex: 0 0 auto`. Same for HelpChat (it already pins its input correctly at 390; use it as a model).

## P21 (old D4) Director chat toolbar: Actions chip clipped, info icon at the edge
- Where: Director Console > Chats, mode row.
- What: Mode (91x26), Confirm On (97x26), Actions (92x26, shows only "...⚙" because the chip label is clipped), token counter (81x26) and the info icon at the right edge (x=370..390). Chips 26 px high.
- Severity: minor.
- Shot: `W/11-drawer-directorConsole.png`.
- Cause: `C/DirectorConsoleChatsToolbar.vue:50-135` (all in a `v-toolbar-title`), `C/DirectorActionsMenu.vue` chip `size="small"`.
- Fix: allow wrap (`flex-wrap ga-1`), `size="default"`, put cheat sheet/token info in a tap-open menu.

## P22 (old D5) Director chat controls are tiny
- Where: Chats tab, confirm prompts and message rows.
- What: per-message delete and regenerate buttons measured 20x20 (x=348, y=282/304 at 390). Confirm / Reject and abort / Reject with instructions are `size="x-small"` (code, cannot render a confirm without a model). Plan banner task text is `nowrap` + ellipsis.
- Severity: major (Confirm approves scene writes), minor (rest).
- Cause: `C/DirectorConsoleChatMessageConfirm.vue:18-21`, `C/DirectorConsoleChatMessages.vue:53,59`, `C/DirectorConsoleChatPlanBanner.vue:175-176`.
- Fix: `size="default"`, stack full width; delete/regenerate into a message menu; allow wrapping.

## P23 (old D6) Director console header and tabs
- What: four tabs are icon-only (labels exist only as tooltips), 90x36; Scene Direction sub-header shows "Scene Di..." because the Actions chip and Manage button take the room; "Scene Type" label overlaps the "Roleplay" value in the select (labels drawn on top of each other, `W/13-director-tab0.png`, probably the floating-label of a `density` select in a v-toolbar context). Persona chip fits (113x26).
- Severity: minor.
- Cause: `C/DirectorConsole.vue` tabs with tooltips, `C/DirectorConsoleSceneDirection.vue` header.
- Fix: stacked tabs with text under 600 px; allow the sub-header to wrap.

## P24 (old D7) Tooltips as the only labels
- What: pattern still pervasive (`v-tooltip activator="parent"` on every app-bar icon, tool button, tab, chip; 12/12 scene tool buttons have no `aria-label`). Information only in tooltips: chat cheat sheet, token budget meaning, "Ignore" consequence, Fork availability reason, Double-click hint. Whether the tooltip sticks after a tap could not be reproduced with Playwright (no mouse-compat events on `tap`), so stickiness is unverified; labels being unreachable on touch is certain.
- Severity: minor to major.
- Fix: global helper that disables tooltips when `display.mobile` and surfaces the text inline or in a bottom sheet; add aria-labels.

## P25 (old D14) Debug tools drawer
- What: clamps to 390, buttons >= 36 px, layout fits (`W/11-drawer-debug.png`). Width is a hard `450` (vs shared computed). Prompt log dialogs (`max-width 2048 / max-height 90vh`) not populated, untested.
- Severity: minor / gone.
- Cause: `C/TalemateApp.vue:225`.

## P26 (new) Transient "Scene Action"/character chip paints over the app-bar nav icons
- Where: `DirectorConsoleWidget`, shown for a few seconds after each director message (also in normal play).
- What: the chip is `position: absolute; right: 100%` from the bullhorn icon (x=92), so it spans x=-22..84 and covers the sidebar toggle and node-editor buttons with unreadable overlapped text ("Scene Action" over the arrow icon), `z-index: 1000`. Same in landscape over the Templates tab.
- Severity: minor.
- Shot: `W/03-scene-calm.png`, `W/land-21-bottom.png`.
- Cause: `C/DirectorConsoleWidget.vue:137-144`.
- Fix: hide the chip below `md` or render it under the bar.

## P27 (new) Sticky scene header eats 95 px (12 %) in portrait
- What: `.scene-header-anchor` is `position: sticky; top: 0` (72..167 at 390), three rows (title, counts + chips I/B, summarizer/writing-style row); message text scrolls underneath and is clipped mid-line at its lower edge (`W/p390-20-at-hint.png`). Landscape 44 px.
- Severity: minor.
- Cause: `C/SceneHeader.vue:179-200`, `C/TalemateApp.vue:278-288` (`sceneHeaderVisible`).
- Fix: on xs show only the title row; push the rest into the left drawer or a collapse.

---

## Old findings status
- S1 -> present (P1; now also the cause is the 7 tabs without collapse, text-only tabs)
- S2 -> changed (P2; cog reachable at 390, Clients/Agents icon 10-32 px sliver, theme switcher added)
- S3 -> present and worse (P6; Regenerate/Settings buttons are off-screen too)
- S4 -> present (P7)
- S5 -> present (P3)
- S6 -> present (P5; audio queue now wraps outside the 24 px bar)
- S7 -> present (P9)
- S8 -> present (P8)
- S9 -> present (P10)
- S10 -> changed (P11; 32 px instead of 40)
- S11 -> present (P12; 20 px)
- S12 -> present (P13; 345 px)
- S13 -> changed (P14; document no longer scrolls, inner scroller does, controls still unpinned; playthrough has a sticky variant)
- S14 -> changed (P4; right drawers clamp to the viewport (390) instead of overflowing, still no close button/scrim and still stack)
- S15 -> present (P15)
- S16 -> changed (P16; "Use here" button added, still no explanation)
- S17 -> mostly gone (P17)
- S18 -> present (P18; 278 of 390 px)
- S19 -> not re-checked in detail; director "thinks"/user-direction/time rows render fine at 390 (collapsed row component `CollapsedMessageRow`), no overflow (`W/06-injected-msgs.png`, `W/08-tap-msg.png`)
- D1 -> changed (P2)
- D2 -> present (P4)
- D3 -> present (P20)
- D4 -> present (P21)
- D5 -> present (P22)
- D6 -> present (P23)
- D7 -> present as pattern, stickiness unverified (P24)
- D14 -> present/minor (P25; debug width 450 now at TalemateApp.vue:225)

## Patterns
1. App bar has no responsive layer at all: tabs, 8 icon buttons, transient chips all share one 390 px row (P1, P2, P15, P26). One mobile layout (bottom nav or overflow menu) fixes four findings.
2. Vuetify list items/titles inside scene messages inherit `nowrap + ellipsis` (P6, P7); one shared CSS class `.choice-title { white-space: normal }` fixes the user's main complaint, and the action rows next to them need `flex-wrap`.
3. Hover/tooltip/double-click interaction model (P10, P11, P24, P9 Tab key, P8 Enter): every feature that needs hover, a keyboard key or a double click is missing on touch. A "touch affordance" pass (tap to select message, buttons instead of keys) is needed more than layout tweaks.
4. Fixed rows of `d-flex` without `flex-wrap` (PlaythroughTools P19, chat toolbar P21, director sub-header P23, player-choice title P6).
5. `x-small`/`size="small"` controls (20-28 px) on all inline actions (P10, P12, P19, P22).
6. Nothing owns vertical layout: the story scroller, drawers and chat panels each grow with content, so the input is reachable only at the bottom of a scroll (P14, P20). `HelpChat` and playthrough tools already pin correctly; copy those.
7. Drawers are independent booleans on a root component with no mobile policy (P3, P4).
