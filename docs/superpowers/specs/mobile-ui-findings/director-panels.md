# Mobile findings, area D (right drawers, panels, dialogs)

Method: isolated app, Playwright 390x844 and 412x915 (mobile+touch, dpr 2), landscape 844x390, with a seeded scene. No AI client, so panels are in their "not configured" state; director chat messages/plan/confirm were injected into the component state to see their layout. Screenshots in /tmp/claude-1000/s/180454753134/scratchpad/mobile/director-work/ (S = that folder). Files are in talemate_frontend/src/components/.

Note on drawers: Vuetify already turns every v-navigation-drawer temporary on mobile (<1280 px) and clamps its width to the viewport (a 400 px drawer is 390 px on a 390 phone), so width itself is not the problem. The problems are listed below.

## Findings

### D1 Settings and Clients/Agents buttons are off-screen in the app bar (scene loaded)
- Where: top app bar, any phone portrait width with a scene open.
- What: the right-hand icon group (director bullhorn, visual library, help, bug, **cog = App Settings, application-cog = Clients/Agents**) overflows the bar. At 412 px the cog starts at x=404 and application-cog at x=452; at 390 both are beyond the edge. The bar does not scroll, the page has no horizontal scroll, so there is no way to open App Settings or the Clients/Agents drawer (and so no way to add a client or configure agents) on a phone while a scene is open. Reachable only in landscape (844 px: last icon ends at 840) or with no scene loaded. Also the tab strip (WORLDS/E2E-PLAIN...) is clipped in the same bar and the system bar above it (agent status, sound queue, "Configuration required") overlaps/wraps ("queued", "required" spill onto the bar).
- Severity: **blocker** (for my panels).
- Shots: S/02-scene.png, S/05-scene-clean.png, S/04-director.png (icons end at bug).
- Cause: TalemateApp.vue:35-100 (v-app-bar holds the wordmark, nav icons, v-tabs, then 6 icon buttons with no responsive collapse). Probably owned by the app-bar surveyor; listed because it gates all my panels.
- Fix: below `$vuetify.display.mdAndDown` collapse help/debug/settings/clients(/voice/visual) into one `v-menu` ("more" mdi-dots-vertical) or move them to the left drawer / a bottom bar; hide the wordmark and make the tab strip scrollable (`show-arrows`) or replace it by a select. Hide the system-bar text on xs.

### D2 Several drawers open at once and stack on top of each other
- Where: right drawers (Clients/Agents, Director Console, Help, Debug) plus the left World drawer.
- What: each drawer has its own boolean, none closes the others. On a fresh load with an unconfigured app the left World drawer (300 px) and the right Clients/Agents drawer (350 px) are both open over a 390 px screen. Tapping the Director icon while Clients is open opens Director *underneath* it, so nothing seems to happen (S/04-director.png shows Clients on top). Each drawer needs its own scrim tap / toggle button to close; the toggle buttons for Director/Help are hidden under the overlay. The user must hunt for the earlier drawer to close it. Scrim tap only reaches an uncovered strip (x<40 px).
- Severity: **major**.
- Shots: S/04-director.png, S/03-scene-nodrawer.png (drawers() printout: left active + right active simultaneously).
- Cause: TalemateApp.vue:692-693 (`drawer`, `sceneDrawer: true`, ...), toggleNavigation 1836-1847 sets only the one flag; drawers at 126, 186, 206, 211, 216.
- Fix: on `$vuetify.display.mobile` make the drawers mutually exclusive in toggleNavigation (set all other drawer flags false), start with `sceneDrawer` false on mobile, and do not auto-open the settings drawer. Add an explicit close (X) button in each right drawer header (they have none; only scrim tap closes them).

### D3 Director Console: chat input is not pinned, drawer scrolls instead
- Where: Director Console > Chats tab.
- What: header (title + persona chip), tab row, chat selector row and mode/confirm/tokens row take ~250 px of a phone viewport; the message list has no height cap (`min-height:200px` only) so once messages grow the whole drawer scrolls and the text input + Send scroll away with it (drawer content 1246 px in 844 viewport with 5 messages). In landscape (390 high) only ~320 px of the drawer is visible and the input sits at y=1214, i.e. you must scroll down a screenful every time to type. With the on-screen keyboard open this gets worse.
- Severity: **major** (portrait), **blocker-ish** (landscape).
- Shots: S/21-chat-bottom.png, S/22-chat-landscape.png (a rerun gave the numbers: msgH 825, drawerScroll 1246/772; landscape inputY 1214 vs vh 390).
- Cause: DirectorConsoleChats.vue:595-604 (`.chats-root`/`.chat-card` height:100% but the parent drawer content is not a flex column with fixed height), DirectorConsoleChatMessages.vue:148-152 (`.message-container` flex:1 overflow:auto but never constrained), DirectorConsole.vue:1-75 (tabs window not given a height).
- Fix: make the drawer content `d-flex flex-column` with `height:100%` (use `100dvh`), give the tab window `flex:1; min-height:0`, chats-root and card the same, message-container `min-height:0; overflow-y:auto`, input row `flex:0 0 auto` (sticky at bottom, `padding-bottom: env(safe-area-inset-bottom)`). Use `dvh` so the keyboard does not hide it.

### D4 Director chat toolbar is squeezed; "Actions" chip clipped, tiny hit targets
- Where: Director Console > Chats, second toolbar row.
- What: Mode chip, Confirm chip, Actions chip and token counter + info icon are all in one `v-toolbar-title` row. At 390 px the Actions chip shows only "...⚙" (label clipped), the info icon sits at the very edge, chips are 26 px high (below the ~40 px touch guideline). The "i" info and the token counter rely on hover tooltips (cheat sheet text is only available on hover, unreachable by touch; a tap leaves a sticky tooltip, see D7). Chat selector title is truncated (acceptable for a select).
- Severity: **major** (clipped Actions chip), minor (rest).
- Shots: S/10-director-390.png, S/11-director-tab1-390.png, S/20-chat-injected-a.png.
- Cause: DirectorConsoleChatsToolbar.vue:50-135 (everything inside `v-toolbar-title`, which is `overflow:hidden; white-space:nowrap`, with inline `style="overflow: visible;"` only on the title root), DirectorActionsMenu.vue:11-23 (chip `size="small"`).
- Fix: on xs let the second toolbar wrap (`v-toolbar` with `height="auto"` and a `d-flex flex-wrap ga-1` div instead of `v-toolbar-title`), use `size="default"` chips (or icon-only chips) on mobile, put the token counter and info text inside a tap-to-open `v-menu`/dialog instead of tooltips.

### D5 Director chat: Confirm/Reject, per-message delete/regenerate and plan controls are tiny
- Where: Director Console > Chats, confirm-action prompts and message rows.
- What: Confirm and Reject buttons are `size="x-small"` = 20 px high (S/21-chat-bottom.png); these approve write actions on the scene, so mis-taps matter. Per-message delete (x) and regenerate buttons are 20x20 px; the plan banner collapse chevron is 12x12 px. In the plan banner each task description is cut with "..." ("Rewrite the opening ...", "Add the character ta...") instead of wrapping. Messages themselves (tables, long code, long words) wrap/scroll correctly: no horizontal overflow found (scrollWidth == clientWidth).
- Severity: **major** (confirm buttons, destructive action), minor (plan truncation).
- Shots: S/21-chat-bottom.png, S/20-chat-injected-a.png.
- Cause: DirectorConsoleChatMessageConfirm.vue:16-17 (`size="x-small"`), DirectorConsoleChatMessages.vue:55-70 (`ConfirmActionInline size="x-small" density="comfortable"`) and the regenerate btn, DirectorConsoleChatPlanBanner.vue:21-27 (chevron), 168-178 (`.task-description` text-overflow:ellipsis; white-space:nowrap), 59-70 task row.
- Fix: `size="small"`/default with `min-height:40px` on mobile for confirm/reject (stack full-width), move message delete/regenerate into a "..." menu per message or a swipe/long-press, remove `white-space:nowrap`/ellipsis in `.task-description` (let it wrap, `flex:1 1 0; min-width:0`).

### D6 Director Console header: icon-only tabs, "Scene D..." title truncated
- Where: Director Console, Scene Direction tab.
- What: the sub-header shows "Scene D..." because the Actions chip and Manage button take the room; main title "Director Console" is truncated by the persona chip (hidden behind the sticky tooltip in S/11-director-tab0-390.png). Tabs are four icon-only buttons whose labels exist only in hover tooltips (no text anywhere on touch).
- Severity: minor.
- Shots: S/11-director-tab0-390.png, S/10-director-390.png.
- Cause: DirectorConsole.vue:2-5, 45-75 (v-tooltip around every v-tab), DirectorConsoleSceneDirection.vue:2-15.
- Fix: show short text under/next to the icons at xs (`stacked` tabs), make the persona chip a compact icon on xs, move "Manage" into the Actions menu or wrap the toolbar.

### D7 Tooltips are used as the only labels and stay stuck after a tap
- Where: everywhere in my area (director tabs, app bar icons, chips, buttons with `v-tooltip activator="parent"`).
- What: on touch a tap triggers the tooltip and it stays until another tap, covering the drawer header (visible in S/11-director-tab1-390.png "Chat with the director" overlay over the title and persona chip; S/11-director-tab2-390.png, tab3). Information that exists only in tooltips (chat usage cheat sheet, token budget meaning, "Configure disabled actions") cannot be read on touch deliberately.
- Severity: minor to major (hides the title, information unreachable).
- Cause: pattern `<v-tooltip ... activator="parent">` throughout, e.g. DirectorConsole.vue:45-75, DirectorConsoleChatsToolbar.vue:22-32, 125-130.
- Fix: global: wrap/replace the v-tooltip with a helper that is disabled when `$vuetify.display.mobile` (or `open-on-hover` only, `:disabled="touch"`), and surface the text another way (inline caption, long-press menu, or `v-bottom-sheet`).

### D8 Add/Edit Client dialog: vertical tab column eats the width, fields crushed
- Where: Clients drawer > Add Client (and edit client).
- What: the dialog is 342 px wide; `v-col cols=3` holds vertical tabs whose labels are cut ("GE", "AD", "RE", "SY", "VI", "CC"), leaving a 9-col content area of ~230 px; fields are in 6/6 and 7/5 columns, so "Client Type" shows "lla...", "Client Name" "llama.cp|", "API Key" is a 95 px stub with placeholder "API ...". The header puts a two-line "Simple View" switch next to the title. Simple View mode (single column, S/33-client-simple.png) is usable, so it is the workable path, but the dialog opens in advanced view. Save/Cancel are at the very bottom after a very tall form (card not scrollable, 744 px tall, taller than the viewport minus bar).
- Severity: **major** (blocker if you must use advanced settings).
- Shots: S/31-add-client.png, S/33-client-simple.png.
- Cause: ClientModal.vue:2-4 (`max-width="1080px"`, no `fullscreen`), 32-38 (`<v-col cols="3">` with `direction="vertical"` tabs), 42-131 (fixed `cols="6"`, `cols="4"/"8"` etc. with no `sm`/`md` variants; the one `md="6"` at 222-232 shows it can be done), header at 12-30.
- Fix: `:fullscreen="$vuetify.display.xs"` (or `mobile`) on the dialog; on mobile render the tabs as horizontal `v-tabs` (`:direction="$vuetify.display.mobile ? 'horizontal' : 'vertical'"` with `show-arrows`) above the content, all `v-col`s `cols="12" md="6"`, default `simpleView` to true on mobile, make actions row sticky (`v-card-actions` outside the scrolling `v-card-text`, `scrollable` dialog).

### D9 Agent settings dialog: broken header, vertical tabs clipped, controls cut off
- Where: Clients/Agents drawer > tap an agent (e.g. Director, Long term memory tab).
- What: header uses three `cols=4` columns; the right column holds Help, an "Enabled" checkbox with its label and Close. At 342 px width the label wraps one letter per line ("E n a b l e d" over ~300 px of height, S/32b-agent-director.png), the Global/Scene toggle is in a 1/3 column, the header is ~250 px tall. Body is cols=4 vertical tabs (labels cut: "GENE", "LONG", "DYNA", "GUIDE", "CHAR", "DIREC", "SCEN", "ARC G") + cols=8 content: selects show "Auto (use clien...", sliders are cut at the right edge (slider thumb and value bubble clipped, S/32b), the "Number of Messages" slider is cropped to a stub (S/32c). Content column has `max-height:80vh` with its own scroll inside a dialog that is itself taller than the screen (two nested scrollers; dialog 750 px high in a 844 px screen with the status bar).
- Severity: **major / blocker** (cannot sanely edit agent settings).
- Shots: S/32-agent-modal.png (simple agent), S/32b-agent-director.png, S/32c-agent-director-tab1.png.
- Cause: AgentModal.vue:5 (`max-width="1200px"`), 13-56 (header `v-row` of three `cols="4"`), 60-75 (tabs col 4 / content col 8 vertical layout), 664-668 (`.scrollable-content max-height:80vh`).
- Fix: same shared dialog pattern as D8: fullscreen on xs, horizontal scrollable tabs (or a `v-select` of sections) on mobile, header as a flex-wrap row (title / actions), `.scrollable-content` `max-height:none` on mobile and let the dialog (`scrollable`) do the scrolling.

### D10 Left settings menu (App Settings) stays open after choosing a section
- Where: App Settings (cog) -> left drawer menu with Game / Appearance / Connections / Presets / Storytelling sections.
- What: on phone the menu is the temporary left drawer (300 px). Tapping an entry loads the page behind it but the drawer stays open (drawers() shows it still active), so after each section pick the user has to find the collapse button in the app bar and tap it, to see the page. The drawer also always shows the "outstanding configuration issues" warning (4 lines) at its top, taking ~270 px of the menu. The search field also lives only there.
- Severity: **major** (extra tap on every navigation) .
- Shots: S/41-settings-menu.png, S/42-after-pick.png.
- Cause: TalemateApp.vue:126-180 (left drawer; menu `@navigate` handlers such as onAppSettingsNavigate do not close it), 127-133 alerts.
- Fix: in the navigate handlers set `this.sceneDrawer = false` when `$vuetify.display.mobile`; collapse the alerts into a one-line chip on xs.

### D11 App Settings pages: tables/two-pane layouts crushed
- Where: App Settings > Appearance > Visuals; Presets > Inference; Appearance > Messages/Theme (col splits 4/8, 8/4).
- What: Visuals: a 4-column table (Visual Type / Render Cadence / Display Size / Auto-Backdrop) is cut at the right edge ("Aut Bac", checkboxes clipped) and the selects are blank 90 px boxes (S/43-settings-4.png). Inference presets: preset list in a narrow column with names truncated "Ana.", "Con.", "Cre..." next to an empty editor pane (S/43-settings-7.png). Env Variables: Name/Value/+ in 5/6/1 columns are tolerable but the add button is 24 px (S/43-settings-6.png). The "Max backscroll" number input is a half-width box with label "Max ba..." (cols=6).
- Severity: **major** (Visuals, Inference presets), minor (others).
- Shots: S/43-settings-4.png, S/43-settings-7.png, S/43-settings-6.png, S/40-app-settings.png.
- Cause: AppConfigAppearanceAssets.vue:41-145 (`style="max-width: 200px"` selects in a real table), AppConfigPresetsInference.vue:15-34 (fixed `cols="4"`/`"8"`), AppConfigAppearanceScene.vue:81-137 (`cols="8"/"4"`), AppSettingsGameplay.vue:13 (`cols="6"`), AppSettingsEnvVariables.vue:8-32.
- Fix: change fixed `cols="N"` to `cols="12" md="N"`, wrap the visuals table in `overflow-x:auto` or switch to stacked cards on xs, show the preset list as a `v-select` on mobile.

### D12 Visual Library dialog: toolbar has no room for the title, 3-pane "Scene Assets" crushed
- Where: app bar > Visual Library (image-multiple icon).
- What: the dialog toolbar's title "Visual Library" is squeezed to zero width by the three status chips (Text to Image / Image Edit / Image Analysis), which overflow to the right and are cut ("Image..."). There is no close button (closes only by tapping outside). Tabs row "Review Queue / Pending Queue / Scene Assets" scrolls horizontally but the active tab slides under the left edge ("ENDING QUEUE"). "Scene Assets" is a `cols=3` + `cols=9` split: the asset list is a ~55 px sliver (upload drop-zone 30 px wide, filter field "A...") next to an empty "Select an asset to view" pane (S/53-vl-tab2.png). Review/Pending queue (`VisualLibraryQueue`, `VisualLibraryPendingQueue`) were empty so not checked in depth.
- Severity: **major**.
- Shots: S/52-visual-lib.png, S/53-vl-tab2.png.
- Cause: VisualLibrary.vue:16-97 (`v-toolbar-title` + `<span>` of 3 chips with `ml-2`, no wrap), 12 (`max-width="1920" min-height="600"`, no fullscreen), VisualLibraryScene.vue:3, 34 (`cols="3"` / `cols="9"`).
- Fix: fullscreen on mobile with a toolbar close button; move the three status chips below the toolbar (flex-wrap) or into a collapsed "status" popover; `cols="12" md="3"` / `cols="12" md="9"` so the asset list stacks above the viewer (or becomes a bottom sheet).

### D13 Onboarding wizard: title cut off
- Where: first-run "Welcome to fantasymate" dialog.
- What: title is truncated to "Welcome to fantasym..." with the close X overlapping, at 412 px; the rest (two choice cards, buttons) fits and is usable. Hero icon and spacing waste a lot of vertical space (cards start at y=280 of 915).
- Severity: minor.
- Shots: S/00-initial.png.
- Cause: OnboardingWizard.vue:2 (`max-width="960"`) and :13 (title in a nowrap `v-card-title`); the dialog has no `fullscreen`.
- Fix: `:fullscreen="$vuetify.display.xs"`, allow the title to wrap (`class="text-wrap"`), shrink icon/padding on xs.

### D14 Debug tools drawer and prompt log (checked, mostly fine)
- Where: bug icon.
- What: drawer layout fits (S/50-debug.png), buttons are >= 36 px. Not able to populate the prompt log (no model), but code shows `DebugToolPromptView.vue:2` uses `max-width="2048px" max-height="90vh"` and Memory request view `max-width="800"`: both become near-full-width dialogs on a phone, which is fine, but untested with real content. The Debug drawer is hard-set `width="400"` (TalemateApp.vue:216) vs the `rightToolsDrawerWidth` computed used for the others (986-996): harmless on mobile because of the clamp.
- Severity: minor / untested.
- Shots: S/50-debug.png, S/51-debug-tab*.png.

## Patterns (shared causes)

1. **Dialogs are desktop dialogs**: ClientModal, AgentModal, VisualLibrary, OnboardingWizard (and others) use big `max-width` + side-by-side `v-col cols="N"` with no breakpoint props and vertical tabs. One shared approach (a `fullscreen`/`scrollable` dialog on `$vuetify.display.xs`, horizontal scrollable tabs, `cols="12" md="N"`) would fix D8, D9, D12, D13 and the settings pages in D11. A tiny wrapper component (e.g. `ResponsiveDialog`) used by all of them would keep it consistent.
2. **Drawers are independent and have no close button**: nothing coordinates them, nothing closes them except a scrim strip. A mobile rule in toggleNavigation (mutually exclusive, close left drawer on navigation) plus an X in each drawer header fixes D2 and D10.
3. **Layouts built on `height:100%`/natural flow inside a scrolling drawer** instead of a flex column with a pinned input: D3 (and the reason keyboard-open typing is poor).
4. **Hover tooltips as the only label/help** (D6, D7, D4): needs a global "no tooltip on touch" rule and visible text for icon-only tabs.
5. **x-small/small controls (20-26 px)** in the director chat (D4, D5): raise to >=40 px on mobile (Vuetify `density`/`size` bound to `$vuetify.display.mobile`).
6. **App bar overflow** (D1) hides the entry points to Settings and Clients/Agents entirely, so it should be fixed first.
7. `text-overflow: ellipsis; white-space: nowrap` on content text (plan task descriptions, D5) where wrapping is wanted: same family as the known suggestions-list issue.
