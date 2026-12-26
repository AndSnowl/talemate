# Mobile findings: World Editor, fantasymate Worlds, landing, Mods/Templates/Prompts (prefix W)

Viewport mostly 412x915 (is_mobile, touch, dsf 2). Frontend root: /home/skeleton/Projects/fantasymate/talemate/talemate_frontend/src/components (abbrev C/). Shots: /tmp/claude-1000/s/180454753134/scratchpad/mobile/world-work/shots/ (abbrev S/). Landscape 844x390 not run (time); everything below is portrait only.
Seeded data: Worlds "Dunmere" (fm world), scene "shared-scene" (shared world, chars Elara/Bran/Zed).
Note: with no LLM client configured the right "Clients/Agents" drawer opens on load and re-opens (S/01-home.png); real use has a client so it is only noted (W17).

## Findings

### W1 BLOCKER - cannot add a character (or scene) image on a phone: upload is drag-and-drop only
- Where: World Editor > Characters > (character) cover image panel; Visuals > Cover Image / Portrait "Add Cover"/"Add Portrait" tile.
- Wrong: the empty image card says "Drag and drop an image to update Elara's main image." There is no tap target, no file input, no "browse" button. The Visuals grid dropzone tile says "Drop image" and has no @click. A phone cannot drag a file in, so the flow the user does most (adding a character image) is impossible from the phone UI. Also the same for the scene cover image (SceneTools/world editor scene cover, same CoverImage component).
- Shots: S/73-elara.png, S/74-visuals.png, S/75-vis-Cover.png
- Cause: C/CoverImage.vue:3-17 (only v-on:drop, uploadCharacterImage at :106 fed by e.dataTransfer.files at :91-104); C/VisualAssetGrid.vue:11-27 (dropzone-card, no click handler, text "Drop image"); Avatar/Cover use VisualAssetsMixin.onDrop (VisualAssetsMixin.js:165) / handleFileUpload (:173) which already exists and could be reused. VisualLibraryUpload.vue:8-9 shows the existing pattern (hidden `<input type=file accept="image/*">` + "browse" button).
- Fix: add a hidden `<input type="file" accept="image/*">` to CoverImage (click on empty card or on the image opens it; add a visible "Upload image" v-btn with mdi-upload, always shown, not just empty state) and to the VisualAssetGrid dropzone tile (@click -> input.click(), @change -> emit('drop'-equivalent file event; call mixin handleFileUpload(file))). Change copy to "Tap to upload or drop an image" (use `$vuetify.display.mobile` to drop the "drag" wording). Feed the existing FileReader paths (CoverImage.vue:96-103). Consider `capture` not set so the gallery/camera chooser appears.

### W2 BLOCKER - fantasymate World tab: two-pane layout squeezes the page to ~90 px
- Where: top tab "WORLD" (open fantasymate world): tree list + page.
- Wrong: the entries tree is a fixed 260 px sticky column; the page (create box, thing pages, stubs, tags, settings) gets ~90 px: "New character" box text wraps one word per line ("grizzle/d/ferrym/an"), buttons clipped ("Bo...", "CREATE" cut), thing page buttons overflow past the right edge (VIEWING: LATEST, REGENERATE PROSE, ADD OTHER NAME are cut). Unusable. Without the tree (I hid it with CSS to check) the page itself reflows fine (S/32b-full.png), so the list is the only cause.
- Shots: S/10-world-tab.png, S/22-char-unfold.png, S/31-thing-squeezed.png (vs S/32b-full.png with list hidden)
- Cause: C/worlds/WorldTab.vue:2 (`d-flex`), :385-400 `.world-list{width:260px;flex:none;position:sticky;height:calc(100vh - 120px)}`, :118 `.main`.
- Fix: below `md` (`$vuetify.display.mdAndDown` / `mobile`) render the tree as a v-navigation-drawer (temporary, `v-model` toggled by a "Browse entries" button at the top of the page) or stack: show the tree full-width when no thing is selected, and the page full-width with a Back button when one is (ThingPage already has Back). Close the drawer on `openThing`/`selectKind`. Keep search box in the drawer header.

### W3 BLOCKER - top tab bar: most tabs unreachable / tabs covered by icon buttons
- Where: app bar on every screen (affects Worlds, World, World Editor, Mods, Templates, Prompts, Home).
- Wrong: only ~190 px is left for the v-tabs after wordmark + 4-6 icon buttons. With a scene open there are 9 tabs (WORLDS, WORLD, <scene>, WORLD EDITOR, MODS, TEMPLATES, PROMPTS, SETTINGS, HOME), the strip is horizontally scrollable but under/behind the right icon buttons; Playwright could not tap "Home" (intercepted by the nav icon buttons). Visible tab labels are clipped ("LDS", "W", ")RLD"). With a scene the "Scene Actions" chip (DirectorConsoleWidget) overlaps the wordmark. System bar text also clipped ("connect", "Configuration required" wraps).
- Shots: S/03-open-world.png, S/10-world-tab.png, S/50-home.png, S/90-landing.png
- Cause: C/TalemateApp.vue:54-119 (everything in one v-app-bar, tabs in `<v-tabs>` :71-81 with icon+text, no responsive handling); system bar :6-52.
- Fix: on mobile replace the tab strip with a bottom `v-bottom-navigation` (icons only, 5 main) plus a "More" sheet, or a left v-navigation-drawer menu opened from a hamburger; at least `<v-tabs show-arrows density="compact">` with icon-only tabs (`<span class="d-none d-md-inline">` for the text) and move Help/Debug/Settings/Clients into an overflow v-menu on mobile. Hide the wordmark below `sm`. Shared fix, owner = app shell.

### W4 MAJOR - World Editor: the character/prompt/template list lives in the left drawer and nothing tells you; drawer stays open after picking
- Where: World Editor > Characters (and World, Templates, Prompts: "Select a character from the list on the left", "Click on a prompt in the sidebar").
- Wrong: on mobile the left drawer is closed (temporary) so the instructions refer to a list that is not visible; the only opener is the small "toggle sidebar" icon in the crowded app bar (overlapped by the Scene Actions chip). The drawer (300 px) pushes/overlays the page; after tapping a character it stays open (verified: drawer active after select) and must be closed by hand each time. Prompts drawer is 400 px = wider than 390 px phones.
- Shots: S/70b.png, S/71-drawer-open.png, S/72-after-select.png, S/82-Prompts.png
- Cause: C/TalemateApp.vue:126 (`:width="leftDrawerWidth"`), :937-940 (400 for prompts), :56 toggle icon; World editor selection in C/WorldStateManagerMenu.vue emits without closing; copy in C/WorldStateManagerCharacter.vue / WorldStateManager*.vue "list on the left".
- Fix: close `sceneDrawer` on selection when `$vuetify.display.mobile` (same for world entries, prompts, template items); cap width `Math.min(300, display.width*0.85)` / prompts `display.mobile ? '100%' : 400`; add an in-page "Characters" button (mdi-account-multiple) at the top of the empty state that opens the drawer; reword the hint using `display.mobile`.

### W5 MAJOR - Character page header and image column overflow
- Where: World Editor > Characters > (character).
- Wrong: card title row holds name + AI/Active chips + colour chip + a fixed 220 px folder field in one non-wrapping `v-card-title`, so the folder field is cut off at the right edge ("Ungrouped" box clipped) (S/73). The image column is fixed 250-300 px wide (`md="auto" max 300`) and left-aligned, leaving a dead band at the right, then action buttons stack. Sub-tabs (DESCRIPTION / ATTRIBUTES / DETAILS / STATES / ACTOR / VISUALS) are cut at the edge ("I"), scrollable only by swipe with no cue.
- Shots: S/73-elara.png, S/74-visuals.png
- Cause: C/WorldStateManagerCharacter.vue:9-10 (v-card-title no wrap), :684-688 `.folder-combobox-wrap{width:220px}`, :93 `<v-col cols="12" md="auto" :style="{minWidth:'250px',maxWidth:'300px'}">`; tabs v-tabs without show-arrows.
- Fix: `class="d-flex flex-wrap ga-1 align-center"` on the title; folder wrap `width:100%; max-width:220px`; make image col `cols="12"` with `mx-auto` and `max-width: min(300px,100%)` (or two-col with name on mobile); add `show-arrows` to the sub v-tabs.

### W6 MAJOR - Character Visuals: vertical tab rail truncates labels
- Where: Characters > (character) > Visuals.
- Wrong: 4 vertical tabs in a `cols=3` (~90 px) rail read "Cove", "Port", "Rule", "Pron" (Cover Image / Portrait / Rules / Prompt Finalization); content column only ~280 px, grid tiles 1 col (portrait tile huge, ~230x300); help text wraps to 14 short lines.
- Shots: S/74-visuals.png
- Cause: C/WorldStateManagerCharacterVisuals.vue:2-17 (`v-col cols="3"` + `direction="vertical"`), :18 `cols="9"`.
- Fix: below md use horizontal `v-tabs` (show-arrows, icon-only or short labels) in a `cols="12"` row, content `cols="12"`; same pattern applies to other vertical tab layouts (grep `direction="vertical"`).

### W7 MAJOR - Worlds home / open world header: buttons overflow, title squeezed
- Where: top tab WORLDS with a world open.
- Wrong: "Velmora Test" title wraps to 2 lines next to NEW SCENE and BROWSE WORLD buttons; BROWSE WORLD is cut at the right edge. Opened-world "Present: 1000" row fine. World row "OPEN" is a small text button (text-size small). Create-world form is OK.
- Shots: S/03-open-world.png
- Cause: C/worlds/WorldsHome.vue (header row `d-flex align-center` no wrap).
- Fix: `flex-wrap`, buttons `block` on xs (`:block="$vuetify.display.xs"`), size default instead of small.

### W8 MAJOR - Tap targets far too small in the fm World tree and pages
- Where: World tab tree/list: fold chevrons 18x18, "+" new-entry icons 14x14 (x-small, opacity .8), entry rows 21-29 px tall, stub "show ignored" 28x28; in scene World Editor: "Shared to World Context" checkbox 28x28, colour chip 46x20, sub-buttons 20 px tall. The 14 px "+" is the only way to create from the tree.
- Cause: C/worlds/WorldTab.vue:46-60 (`size="x-small"` icons as buttons), :430-455 `.kind-head`/`.list-item` padding 2-4 px; C/WorldStateManagerCharacter.vue chips `size="x-small"`.
- Fix: on mobile (`display.mobile`) row min-height 44 px, icon buttons as `v-btn icon variant="text" size="small"` (min 40 px hit area), or add padding via `.new-icon{padding:12px;margin:-12px}`. Use `density="comfortable"`.

### W9 MAJOR - Fact rows and thing-page action rows are cramped
- Where: thing page (fm world) even with the tree hidden: fact row text squeezed between category chip, "always", "..." and 2 icon buttons (S/32b-full.png: fact "A ferrywoman." wraps beside the chips); header buttons "NAME IT...", "MERGE INTO...", "ADD OTHER NAME" truncated with ellipsis; 6 stacked outlined buttons.
- Cause: C/worlds/FactRow.vue, FactRowActions.vue (single `d-flex`), C/worlds/ThingPage.vue header (~:1-80 buttons, `text-truncate`).
- Fix: on mobile put actions on a second line / into a "..." v-menu; make header buttons icon + short label or a v-menu "Actions".

### W10 MAJOR - Names settings table: clipped actions
- Where: World tab > Settings > Names.
- Wrong: tabs REAL NAMES / AI CLICHES / STOCK cut ("STOCK" clipped, no arrows); rows' "TURN OFF HERE" / "REMOVE EVERYWHERE" clipped at right on long names ("TURN OFF HERE" cut, "REMOVE EVERYW"); help text line cut ("The model also catches real names that aren't on any lis").
- Shots: S/41-settings-names.png
- Cause: C/worlds/NamesSettings.vue (rows `d-flex` nowrap; v-tabs without show-arrows).
- Fix: `flex-wrap`, text wrapping, `show-arrows`.

### W11 MAJOR - Mods tab table cut off
- Where: top tab MODS.
- Wrong: v-table Name/Author/Status/Actions: "Acti..." header clipped, the download action button sits half off-screen (S/82-Mods.png).
- Cause: C/PackageManager.vue (v-data-table/v-table with 4 fixed columns).
- Fix: hide Author column on xs (`d-none d-sm-table-cell`), or render rows as v-list items with the action as append button; table wrapper `overflow-x:auto`.

### W12 MINOR/MAJOR - Dialogs: some sized in % or large fixed px, no fullscreen on phone
- SceneCreator `max-width="50%"` = ~200 px on a phone (C/SceneCreator.vue:2). Others use px max-widths (SceneTimeline 900, NewSceneDialog 900, MergeDialog 760, SceneStateResetDialog 600, ThingDeleteDialog 560) which Vuetify clamps to viewport (OK) but all stay centred cards with 24 px margin; scrollable ones are fine. Not individually rendered except the Save menu (OK, S/94-savemenu.png) - verified in code only.
- Fix: `:fullscreen="$vuetify.display.xs"` (or `:max-width="display.xs ? undefined : N"`) on large dialogs; replace `50%` by `max-width="600"` + `width="100%"`.

### W13 MINOR - Scene toolbar row in World Editor
- Where: World Editor, top toolbar: save icon + scene name chip + "Generation Settings / Writing Style / Spice" stack is jammed in a 300 px strip, scene filename clipped ("shared-scen"); Save menu works (S/94). Inner tabs (SCENE/CHARACTERS/WORLD/HISTORY/CONTEXT/PINS/SUGGESTIONS) scroll horizontally with no arrows; SCENE inner tabs OUTLINE/DIRECTION/"GAME S" clipped.
- Shots: S/61-we.png, S/80-History.png
- Cause: C/WorldStateManager.vue:2-6 (`v-tabs` without show-arrows), :10 v-toolbar with fixed chip contents.
- Fix: `show-arrows`, `density="compact"`; toolbar `flex-wrap`/`height:auto`; hide labels on xs.

### W14 MINOR - Scene landing / load scene
- Landing (Home) is OK: Quick load is a 2-col card grid, library list, import, create buttons all fit (S/90-landing.png). Remaining: long scene names truncated ("infinity-quest-dynamic-scenaric") in the Scene Library; 4 px "..." menus under cards; Create button only reachable after long scroll. Dismissable config-issues banner takes 230 px at top.
- Cause: C/SceneBrowser.vue / IntroRecentScenes.vue.
- Fix: allow wrap on library titles; minor.

### W15 MINOR - Templates tab is mostly prose, three-column header at cols=4
- C/Templates.vue:14-37 uses `v-col cols="4"` x3 (no sm/xs fallback) so its header controls would shrink to ~120 px each; the page body reflows fine (S/82-Templates.png shows intro cards only, because template list is in the left drawer, W4).
- Fix: `cols="12" sm="4"`.

### W16 MINOR - hover/tooltip-only information
- Many controls explain themselves only through `v-tooltip` (e.g. character actions WorldStateManagerCharacter.vue:104-180, app bar icons TalemateApp.vue:94-117, fm world `title=` on stub rows WorldTab.vue:74, WorldTab "+" icons). On touch there are no tooltips; the 5 icon-only app bar buttons have no labels. Keep, but ensure every button has visible text or aria-label; the character action buttons do have text.

### W17 MINOR - app drawers when not configured
- With no client configured, the right Clients/Agents drawer opens at load and re-opens; on phone it covers the whole screen. Not a layout bug for configured users. Cause C/TalemateApp.vue:1834 (setNavigation settings sets drawer true). Right drawers use fixed widths 350/400 (TalemateApp.vue:186, 216) -> `width` should be `display.mobile ? '100%' : N`.

## Patterns
1. Fixed-width side panes never collapse: World tab tree (260 px), vertical tabs in `cols=3`, character image column (250-300 px), folder field 220 px, drawers 300/350/400 px. Introduce one `useDisplay().mobile` rule: panes become drawers or stacked, drawers `min(Npx, 85vw)`.
2. v-tabs everywhere without `show-arrows` and with long text labels: app bar, World Editor inner tabs, settings tabs, character tabs. Shared fix: global Vuetify default `VTabs: { showArrows: true }` in the Vuetify plugin defaults, plus icon-only labels on xs.
3. Drag-and-drop as the only upload path (CoverImage, VisualAssetGrid) - needs file input.
4. Selection in a left drawer does not close it on mobile (world editor, prompts, templates).
5. Rows built as nowrap `d-flex` with trailing action buttons (Names settings, facts, Mods table): add `flex-wrap` / collapse to menu.
6. Tap targets: x-small icons used as buttons (14-20 px) across the fm World tree and editor chips.
7. Hover tooltips for meaning; dialogs sized with % or px max-width and never fullscreen on xs.

(Not covered: landscape 844x390, soft keyboard overlap, Visual Library/Generate dialogs opened from the editor, History add-entry form, Pins, Context DB, Suggestions panels' inner layouts, languages/names/connections/draft pages of the fm World at depth - the squeezed tree pane (W2) blocks them on a phone, and with the tree hidden only the create box, thing page, stubs, tags, settings were rendered.)
