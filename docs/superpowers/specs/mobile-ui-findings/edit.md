# Mobile re-survey, area Q: everything outside play (upstream 0.40.1, branch `phone`)

(Screenshots referenced below lived in a git-ignored folder and are not kept.)

Viewport 390x844 (is_mobile, touch, dpr 2) unless stated; 412x915 and 844x390 spot-checked. Shots: `shots/` next to this file (abbrev S/). Components are in `talemate_frontend/src/components` (abbrev C/).
Artefacts of having no model (not reported as findings): "Configuration required", the Clients/Agents right drawer re-opening itself, disabled Create button. I added one KoboldCpp client through the UI only to see the Clients page. Sheets named `sA..sP.png` are contact sheets of several pages.

## Findings

### Q1 BLOCKER - app bar with a scene open: tab strip is 0 px wide, Clients/Agents button is pushed off screen (old W3, D1)
- Where: app bar, any screen once a scene is loaded (World Editor, Mods, Templates, Prompts, Settings and Home are all tabs).
- Measured: bar 390 wide; two left nav icons (88) + Scene Actions chip (48) + 5 to 6 icon buttons of 48 = no room. `.v-tabs` and `.v-slide-group__container` both measure 92..92 (width 0). The last icon (Clients/Agents, 380-428) is past the right edge. The "Scene Actions" chip draws over the sidebar toggle (S/11-scene.png, S/12-we-b.png). Playwright cannot tap any tab (intercepted by the icons); I had to click the tabs through JS. A phone user in a scene cannot reach World Editor, Mods, Templates, Prompts, Settings (except via the cog icon) or Home at all. Without a scene (Home) the strip has ~150 px and is clipped ("ettings", S/03-home-landing.png).
- Cause: C/TalemateApp.vue:55-119 (everything in one `v-app-bar`, `v-tabs` at :72-81 with icon + text, no responsive rule); DirectorConsoleWidget, VoiceLibrary, VisualLibrary, Help, Debug, ThemeSwitcher, Settings, Clients each add a 48 px button.
- Fix: below `md` render the tabs as a `v-bottom-navigation` (icons + short labels, 5 main, rest in a "More" sheet) or a hamburger `v-navigation-drawer`; move Help/Debug/Theme/Clients into an overflow menu; icons-only tabs plus `show-arrows` as the minimum. Shared fix, owner = app shell.

### Q2 BLOCKER - Settings > Connections > Clients: list/editor split crushes every field (replaces old D8)
- Where: Settings > Clients (add client lands here, "Add client" in the drawer/Clients page).
- Measured: `v-col cols=4` list (~130 px, names "Ko...") + `cols=8` editor (~210 px). Inside, `cols=6` pairs: Client Type 69 px, Client Name 69 px ("Kobo"), API URL 84 px, API Key 53 px, help text wraps one word per line (~12 lines for "The client type is picked when ..."). Header row "KoboldCpp / Pin parameters / Assign to all agents / Remove" overflows: page content reaches x=539 on a 390 screen, so "Assign to all agents" (150 px) and "Remove" are cut. Sticky toolbar (Save / Discard / Unsaved changes) takes ~160 px at the top.
- Shots: S/07-clients-page.png, S/05-set-Clients.png (sA.png).
- Cause: C/AppSettingsClients.vue:3 (`<v-col cols="4">`), :43 (`<v-col cols="8">`), action row :44-67 (nowrap `d-flex`); C/ClientConfigEditor.vue:8,11,16,19,41,45,52,55,154-204 (`cols="6"`, `7/5`, no breakpoint variants). ClientConfigEditor.vue:839 has one `@media (max-width: 959px)` rule, not enough.
- Fix: below `md` stack: client list as a `v-select` / horizontal chip list (full width) above the editor; every `v-col` `cols="12" md="N"`; action row `flex-wrap` with the secondary actions in a `v-menu`.

### Q3 MAJOR - Settings > Agents: same split, agent names truncated, action button clipped (replaces old D9)
- Where: Settings > Agents (and the agent config sections inside).
- Measured: `cols=4` list shows "Co...", "Cre..", "Dir...", "Me.." with a one-word subtitle "Kobo."; editor column ~210 px; header "Conversation [Agent action overrides]" overflows (button 281 to 447 on a 390 screen, so its right half is off screen). Config sections (General / Generation / Content / Long Term Memory / Character Knowledge) fit but selects read "Auto (use cl...". The "Agent action overrides" dialog itself fits (342x453, S/10-overrides.png).
- Shots: S/09-agent-director.png, sA.png.
- Cause: C/AppSettingsAgents.vue:3 (`cols="4"`), :39 (`cols="8"`), header row in the detail pane; AgentConfigSection.vue / AgentActionOverrides.vue not at fault.
- Fix: as Q2 (select above, editor full width, `flex-wrap` header).

### Q4 BLOCKER - cannot add a character or scene image on a phone (old W1 and W3-class, still present)
- Where: World Editor > Characters > (character) cover image panel; Characters > Visuals > Cover Image and Portrait tiles; Scene > Visuals > background illustration tile; the scene cover image in the left drawer (same CoverImage component).
- Measured: the empty cover card reads "Drag, drop or paste an image to update Elara's main image." (S/14-char-elara in sG.png). The Visuals tile reads "Drop or paste image" (S/15b-char-visuals.png). I tapped both with a touch pointer and waited for a file chooser: none opened. The page has exactly one `input[type=file]` (the Home import), none on these screens. 0.40 added paste (ImagePasteTargetMixin) but a phone has no way to paste an image into a div. The Visual Library "Scene Assets" upload tile does have a browse input (C/VisualLibraryUpload.vue:15) but sits in a crushed pane (Q13) and uploads to the scene, not to a character.
- Cause: C/CoverImage.vue:9-21 (only `v-on:drop`/`dragover`, FileReader at :118 is fed from the drop/paste event); C/VisualAssetGrid.vue:8-26 (`dropzone-card`, `@drop` only, no `@click`, no input); VisualAssetsMixin.js `onDrop` (:177) takes an event with `dataTransfer.files`.
- Fix: a hidden `<input type="file" accept="image/*">` in CoverImage and in the VisualAssetGrid dropzone card; tap on the empty card / tile (and a visible "Upload image" `v-btn` with `mdi-upload`, always shown, also when an image exists so it can be replaced) calls `input.click()`; `@change` feeds the same code path as the drop (wrap the File in `{dataTransfer:{files}}` or split a `handleFile(file)` out of `onDrop`). Copy: "Tap to upload, or drop / paste an image" (drop "Drag" when `$vuetify.display.mobile`). Do not set `capture` so Android shows camera/gallery/files.

### Q5 MAJOR - Settings page: menu drawer covers the page on arrival and stays open after each pick (old D10)
- Where: Settings (cog or tab). The left drawer (300 px, temporary) opens over the page when you arrive and after every pick of a section (Clients ... Perspective Presets, 16 entries); each pick needs a tap on the scrim or the toggle. A drawer toggle tooltip ("Settings", "Toggle sidebar") also stays stuck over the bar after a tap (S/04-settings-open.png).
- Measured: `drawer_after_pick True` for all 16 entries. The drawer starts with a 4-line warning alert and the search field, so the first entry is at y=300.
- Cause: C/TalemateApp.vue:128 (`:model-value="sceneDrawer && tab !== 'home'"`), :182 `AppSettingsMenu @navigate`, :2438 `onAppSettingsNavigate` (does not close it).
- Fix: in `onAppSettingsNavigate`, `onNavigatePromptTemplate`, `onNavigateTemplate`, world-state-manager navigate: `if ($vuetify.display.mobile) this.sceneDrawer = false`; start with the drawer closed on mobile; collapse the alert into one line.

### Q6 MAJOR - Settings > Presets: Embeddings, System Prompts, Inference are list/editor splits with an empty, crushed editor (old D11)
- Embeddings: list col ~120 px ("Ad...", "all-...", "Alib.", "text.", "ope.") beside "Select a preset to edit". C/AppConfigPresetsEmbeddings.vue:4 (`cols="4"`), :20 (`cols="8"`), nested `cols=3/6/3` at :99-105.
- System Prompts: `cols=4/8`, names "Conve...", "Narrat...", "Creati...". C/AppConfigPresetsSystemPrompts.vue:4,23.
- Inference: group select "Defa..." 82 px next to "New Group Name"; action list "An...", "Co...", "Cre.."; editor pane empty. C/AppConfigPresetsInference.vue:15,22,34,42.
- Shots: sD.png (Embeddings, System Prompts), sC.png (Inference).
- Fix: below `md`, a single column: the list as a `v-select`, the editor underneath; `cols="12" md="4"/"8"`.

### Q7 MAJOR - Settings > Appearance > Visuals and Messages: tables clipped, colour picker off screen (old D11)
- Visuals: 4-column table (Visual Type / Render Cadence / Display Size / Auto-Backdrop), table 302 px in a 302 px wrapper, selects 55 and 46 px wide (blank boxes), last column "Aut Bac" clipped, its checkbox half cut (sC.png). C/AppConfigAppearanceAssets.vue:17 `v-table`, selects `style="max-width: 200px"` at :41-145.
- Messages: the style table is 491 px wide inside a 302 px frame (columns Italic/Bold/Show, "Show" col reaches x=535; horizontal scroll with no cue), and the message preview is a 8/4 split: preview column ~150 px with words wrapping per line and a 300 px `v-color-picker` at L243..R543, i.e. 150 px past the screen edge (S/23-messages-low.png). C/AppConfigAppearanceScene.vue:12 `v-table`, :79-80 `cols="8"`, :141 `cols="4"` with the picker.
- Fix: below `md` render rows as stacked cards (label on top, the 2 or 3 controls in a row), preview above or below the table, picker `cols=12`.

### Q8 MINOR - Settings > Sound and small pages
- Sound volume slider sits in `cols=6` with its label: the track is ~20 px and the help text "Playback volume for generated speech and sounds" wraps one letter-pair per line (sB.png). C/AppSettingsSound.vue:3 `cols="6"`; same `cols="6"` for "Max backscroll" (label "Max ba...", C/AppSettingsGameplay.vue:13) and the Name/Gender pair in Player Character (C/AppSettingsPlayerCharacter.vue:3,7), env var Name/Value/+ `5/6/1` with a 24 px add icon (C/AppSettingsEnvVariables.vue:8-29), scene header slots A/B `cols=6` (AppSettingsGameplay.vue:28,31).
- Fix: `cols="12" sm="6"`; env var rows stack on xs.
- Pages that already fit fine: Decision Model (uses `md=`), API Keys, General, Theme, Content Classification, Perspective Presets.

### Q9 MAJOR - World Editor, Templates, Prompts: the list lives in the left drawer, nothing says so, and it stays open (old W4)
- Where: World Editor Characters/World, Templates, Prompts.
- Measured: opening the Characters tab shows the empty cover card and no list; the list (Bran, Elara, Zed, Create Character, Import Character) is only in the left drawer, opened by the leftmost app-bar icon (on a screen where Scene Actions overlaps it, Q1). After tapping a character the drawer stays open (`['L']`), and "Create Character" adds a "New character" row in the drawer, so the form appears behind it. Prompts drawer width is 400, clamped to 390 = whole screen; its tabs are icon-only (S/18-prompts-files.png). Prompts empty text says "Click on a prompt in the sidebar".
- Cause: C/TalemateApp.vue:128 (drawer), :1018-1020 (`leftDrawerWidth` 400 for prompts), WorldStateManagerMenu.vue (`world-state-manager-navigate` does not close), TemplatesMenu.vue, PromptsMenu.vue.
- Fix: close the drawer on selection on mobile; width `Math.min(300, display.width*0.85)`; an in-page "Characters" button at the top of the empty state that opens the drawer; reword the hints with `display.mobile`.

### Q10 MAJOR - Character page: image column + 5 stacked buttons push the content ~1000 px down; header overflows (old W5)
- Measured: Elara page (S/15b-char-description in sH.png): the cover card (~300x420) + Generate Image / Suggest Changes / Make Player Character / Deactivate / Delete + the "Shared to World Context" box fill the first 1070 px; the Description/Attributes/Details tabs start at document y=1069 (of 1520). The card title row has name + AI + Active + colour chip + a 220 px folder field in a non-wrapping `v-card-title`: the field spans x=249..469 on a 390 screen ("Ungrouped" box clipped). The sub-tabs (Description ... Knowledge, 784 px wide) scroll with no arrows ("Hi" in the outer row).
- Cause: C/WorldStateManagerCharacter.vue:9-27 (title, no wrap), :719 `.folder-combobox-wrap` (fixed 220), :93 `<v-col cols="12" md="auto" :style="{minWidth:'250px',maxWidth:'300px'}">`, :213 `<v-tabs>` without `show-arrows`.
- Fix: title `d-flex flex-wrap`, folder field `width:100%; max-width:220px`; on mobile put the image beside the name in a small 96 px thumbnail and the actions in a `v-menu` ("..."); `show-arrows` on the tabs.

### Q11 MAJOR - Vertical tab rails truncate labels: Character Visuals and Scene Visuals (old W6)
- Character > Visuals: 4 vertical tabs in `cols=3` read "Cov", "Por", "Rule", "Pro" (Cover Image / Portrait / Rules / Prompt Finalization); content ~280 px. C/WorldStateManagerCharacterVisuals.vue:3-4 (`cols="3"`, `direction="vertical"`), :18 (`cols="9"`). Same pattern in Scene > Visuals: "Back", "Scen", "Scen", "Prom" (C/WorldStateManagerSceneVisuals.vue, S/20-scene-visuals in sL.png). Shot S/15b-char-visuals.png.
- Fix: below `md` use horizontal `v-tabs` `show-arrows` (icons + short label) in a `cols=12` row; grep `direction="vertical"` for the rest.

### Q12 MAJOR - World Editor > Pins: pin list is a 70 px sliver (new, not in old list)
- "No pins defined." wraps one word per line in a `cols=3` column beside a `cols=9` column of help text; the "+" and pin-type dropdown above it are 24-40 px (sF.png, S/13-we-pins.png). Once pins exist the list is unreadable.
- Cause: C/WorldStateManagerPins.vue:6 (`cols="3"`), :43 (`cols="9"`).
- Fix: `cols="12" md="3"` / `cols="12" md="9"`, list first.

### Q13 MAJOR - Visual Library dialog: Scene Assets is crushed (old D12, partly fixed)
- Changed since 0.39: the title ("survey-scene"), a close X and the settings icons now fit, status chips (Text to Image / Image Edit / Image...) scroll in a row. The Review and Pending queue tabs are fine (S/16-vl-open, S/16-vl-Pending in sI.png).
- Still present: Scene Assets is `cols=3` + `cols=9`: the upload dropzone is a 30 px sliver (its browse input is unreachable, which is the only phone upload path in the app), the filter field is "A...", the viewer reads "Select an asset to view" (sI.png, third image). The dialog is a 342x600 card with 24 px margins (`max-width=1920`, no fullscreen).
- Cause: C/VisualLibraryScene.vue:3 (`cols="3"`), :34 (`cols="9"`); C/VisualLibrary.vue:12 (`<v-dialog max-width="1920">`).
- Fix: `cols="12" md="3"/"9"` (list stacked above the viewer, or viewer as a bottom sheet), `:fullscreen="$vuetify.display.mobile"`.

### Q14 MAJOR - Mods tab: table cut, Install button off screen (old W11)
- 4 fixed-width columns (Name 300, Author 200, Status 100, Actions 400, Description), table 491+ px in a 302 px card; header "A" is clipped and the "Install" button spans x=353..446 (card ends at 374), so it is invisible unless the user swipes the card sideways (no cue). S/17-Mods (sJ.png).
- Cause: C/PackageManager.vue:10-17 (`<v-table>` with `width="300|200|100|400"` headers).
- Fix: below `sm` render each package as a card/list item (name, author, description, Install/Uninstall button full width).

### Q15 MINOR - World Editor toolbar and nested tab rows (old W13)
- Row 1 tabs Scene/Characters/World/History/Context/Pins/Suggestions are 750 px wide ("Hi" cut at the edge); row 2 (Scene sub-tabs Outline/Direction/Game State/Shared World/Visuals/Settings/Export) another 790 px; for characters a third row (Description ... Knowledge). Three stacked scroll rows with no arrows or fade. The toolbar with save icon, scene filename chip ("survey-scer" cut) and Generation Settings / Writing Style / Spice is a 300 px strip where the three chips overlap (S/12-we-b.png).
- Cause: C/WorldStateManager.vue:3-6 (`v-tabs` no `show-arrows`), toolbar below it.
- Fix: global `VTabs` default `showArrows: true`, `density="compact"`, icon-only labels on xs; toolbar `flex-wrap`.

### Q16 MINOR - Dialogs are centred cards, not fullscreen (old W12)
- C/SceneCreator.vue:2 `max-width="50%"` is ~170 px on a phone (not reachable without a model here; code only). Import Character (342x268) and Agent action overrides (342x453) look fine. OnboardingWizard (C/OnboardingWizard.vue:2, max-width 960) fits: see Q21.
- Fix: `max-width` in px plus `:fullscreen="$vuetify.display.xs"` for the big ones (SceneCreator, VisualLibrary, NewSceneSetupModal 900).

### Q17 MINOR - Tooltips stay on screen after a tap (old W16)
- After tapping the Settings cog and the sidebar toggle the "Settings" / "Toggle sidebar" tooltip stays drawn over the bar and the first alert (S/04-settings-open.png, S/18-prompts-files.png). Many controls carry their meaning only in `v-tooltip` (app bar icons TalemateApp.vue:94-117, Prompts tabs are icon-only).
- Fix: `open-on-click=false`/disable tooltips when `display.mobile` or `(hover: none)`, and give icon-only tabs/buttons `aria-label` plus a visible label where there is room.

### Q18 MINOR - Right Clients/Agents drawer re-opens on every client/agent status update while not ready (old W17)
- Cause: C/TalemateApp.vue:1706-1709 (`client_status`/`agent_status` with `!ready` calls `setNavigation('settings')` which sets `drawer = true`); also :1378 on socket error. A real user whose model server is offline gets a full-screen drawer thrown over whatever they are doing at every status ping. Drawers are not mutually exclusive: left + right were both active in many screenshots (e.g. S/11-scene.png, 6 right-drawer-opened states).
- Fix: open it once per session (flag), not on every update; on mobile make drawers mutually exclusive.

### Q19 MINOR - system bar overflows its 24 px (new)
- "Configuration required", "v0.40.1" and "0 sound(s) queued" wrap onto a second line and spill under/over the app bar on every screen (clipped text at the top, S/01-initial.png, S/02-home.png); in a scene, client/agent activity chips are laid out to the left of the screen (x=-90).
- Cause: C/TalemateApp.vue:7-53 (`v-system-bar`, fixed 24 px, no `text-truncate`/hide rules).
- Fix: below `sm` hide the version and sound counter, ellipsis the rest.

### Q20 MINOR - Home / load scene: small delete buttons and truncated library names (old W14)
- Home layout fits (Quick load 2-col cards, Import dropzone, Create button, S/19-home-lib in sK.png). Library rows: names cut ("infinity-quest-dynamic-stor"), the red delete icon is 28x28 on a row 40 px tall, 40 px right of the name that is the load tap target; card "..." menus are 32x32 (C/SceneLanding.vue / C/SceneBrowser.vue). "Create" was disabled because no model; not checked.
- Fix: allow two-line names, 40 px min tap area, a confirm for delete (check one exists).

### Q21 MINOR - Onboarding wizard (old D13): changed, title no longer cut
- 342 px wide card; "Welcome to Talemate" fits, but the close X (C/OnboardingWizard.vue:4-10, absolute) overlaps the last letter; the cards below fit, Skip button reachable (S/01-initial.png). No fullscreen. Fix: `text-wrap`, padding-right on the title.

### Q22 MINOR - landscape 844x390: 36% of the height is fixed chrome (new)
- System bar 24 + app bar 48 + the sticky Settings toolbar (up to y=140 with the page title) = 140 of 390 px; with the left drawer open the 300 px menu shows two entries (S/22-land-settings in sO.png). In a scene the tabs are partly visible in landscape (Story/World Editor/Mods/Templates). World Editor content starts at y=121.
- Fix: hide the system bar and make the Settings toolbar non-sticky on short viewports (`@media (max-height: 500px)`).

### Q23 MINOR - Settings: sticky toolbar and page header cost ~290 px before the first control (new)
- Sticky pinned toolbar (Save / Discard / "Unsaved changes." wraps to 2 rows, ~96 px) + page header with a 3-4 line description (~120 px) at 390 px width (S/07-clients-page.png, sB.png). Fix: one-line toolbar (icon Save), page descriptions collapse behind an info icon on xs.

## Old findings status
- D8 Add/Edit Client dialog: changed (dialog gone; now the Settings > Clients page, still crushed, see Q2).
- D9 Agent settings dialog: changed (now Settings > Agents page, crushed, see Q3).
- D10 settings menu stays open: present (Q5), 16 of 16 entries.
- D11 settings pages crushed: present (Q6, Q7, Q8); Decision Model, API Keys, General, Theme are fine.
- D12 Visual Library: changed (title/close/chips fixed; Scene Assets 3/9 split still crushed, Q13).
- D13 onboarding title: changed/mostly gone (Q21, minor).
- W1 no touch upload: present, Q4 (plus the scene background tile).
- W3 tab bar: present and worse, Q1 (strip is 0 px wide in a scene, Clients button off screen).
- W4 list in the drawer, stays open: present, Q9.
- W5 character header/image column: present, Q10.
- W6 character visuals vertical tabs: present, Q11 (also Scene Visuals).
- W11 Mods table: present, Q14.
- W12 dialogs not fullscreen: present (code), Q16.
- W13 World Editor toolbar/tabs: present, Q15.
- W14 landing/load scene: mostly fine, Q20 (minor leftovers).
- W15 Templates `cols=4`: present in code (C/Templates.vue:15,27,38), body reflows fine; folded into Q15/Q16 (minor, not separately screenshotted).
- W16 tooltip-only info: present, Q17.
- W17 right drawer at load/while unconfigured: present, cause now TalemateApp.vue:1706-1709, Q18.
- Not applicable (fantasymate only, skipped): W2, W7-W10.

## Patterns
1. List/editor splits with a fixed `cols=4/8` or `3/9` and no breakpoint are everywhere in the new Settings pages (Clients, Agents, Embeddings, System Prompts, Inference, Visual Library Scene Assets, Pins, Character/Scene Visuals). One `md` breakpoint rule (stack, list as `v-select` or a top strip) fixes about 10 findings; a small `<ResponsiveSplit>` wrapper would keep them consistent. grep `cols="[0-9]"` without `sm|md`.
2. Fixed-width tables (Visuals, Messages, Mods, env vars) need card rows on xs, or a visible scroll cue.
3. Drawers: not mutually exclusive, not closed after navigation, open themselves, 300-400 px wide (400 = whole screen). Add the mobile rule in `toggleNavigation`/`setNavigation` and in the navigate handlers (Q5, Q9, Q18).
4. v-tabs without `show-arrows`, and 2 to 3 nested scroll rows in the World Editor (Q1, Q15): set `VTabs` defaults globally.
5. Drag-and-drop/paste as the only image upload (Q4): the pattern to copy is already in VisualLibraryUpload.vue.
6. Hover tooltips and 20-32 px icon buttons (Q17, Q20); one global rule for `display.mobile`.
7. App bar capacity (Q1) and system bar (Q19) are the root of most "cannot reach X" problems; fix first.
