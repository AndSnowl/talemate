<template>

    <v-sheet color="transparent" class="mb-2 scene-quick-settings" :class="{ 'scene-quick-settings--phone': phone }">
        <v-spacer v-if="!phone"></v-spacer>
        <!-- phone: the toggles, Replay, Perspective and Settings are one menu
             chip, so the row stays one line -->
        <v-menu v-if="phone" v-model="quickMenuOpen" :close-on-content-click="false" location="top start">
            <template v-slot:activator="{ props }">
                <v-chip size="x-small" v-bind="props" data-testid="scene-quick-menu"
                    :color="quickOnCount ? 'success' : 'muted'"
                    class="ma-1">
                    <v-icon class="mr-1">mdi-tune-variant</v-icon>
                    Scene · {{ quickOnCount }} on
                    <v-icon class="ml-1">mdi-menu-down</v-icon>
                </v-chip>
            </template>
            <v-list density="compact" class="scene-quick-menu" data-testid="scene-quick-menu-list" min-width="280">
                <v-list-subheader>This scene</v-list-subheader>
                <template v-for="option in visibleQuickSettings" :key="option.value">
                    <v-list-item v-if="option.action" role="menuitem"
                        :prepend-icon="option.icon" :title="option.title"
                        :disabled="appBusy || !appReady"
                        @click="quickMenuOpen = false; toggleQuickSetting(option.value)">
                    </v-list-item>
                    <v-list-item v-else role="menuitemcheckbox"
                        :aria-checked="option.status() === true ? 'true' : 'false'"
                        :prepend-icon="option.icon" :title="option.title"
                        :subtitle="typeof option.status() === 'string' ? option.status() : undefined"
                        :disabled="appBusy || !appReady"
                        @click="toggleQuickSetting(option.value)">
                        <template v-slot:append>
                            <v-switch :model-value="option.status() === true" color="success"
                                inset hide-details density="compact" readonly
                                tabindex="-1" aria-hidden="true" class="ml-2"></v-switch>
                        </template>
                    </v-list-item>
                </template>
                <v-list-group v-if="perspectivesActive" value="perspective">
                    <template v-slot:activator="{ props }">
                        <v-list-item v-bind="props" prepend-icon="mdi-eye-outline" title="Perspective"
                            :subtitle="perspectiveCharacter || 'None'"></v-list-item>
                    </template>
                    <v-list-item :active="!perspectiveCharacter" title="None"
                        @click="$emit('update:perspectiveCharacter', null)"></v-list-item>
                    <v-list-item v-for="name in activeCharacters" :key="name" :title="name"
                        :active="name === perspectiveCharacter"
                        @click="$emit('update:perspectiveCharacter', name)"></v-list-item>
                </v-list-group>
                <SceneToolsSettings embedded :app-busy="appBusy" :app-ready="appReady" @picked="quickMenuOpen = false" />
            </v-list>
        </v-menu>
        <!-- quick settings as v-chips -->
        <template v-else>
        <v-tooltip v-for="(option, index) in visibleQuickSettings" :key="index" :text="option.description" location="top">
            <template v-slot:activator="{ props: tooltipProps }">
                <v-chip size="x-small" v-bind="tooltipProps" @click="toggleQuickSetting(option.value)"
                    :color="option.status() === true ? 'success' : 'muted'"
                    :disabled="appBusy || !appReady" class="ma-1">
                    <v-icon class="mr-1">{{ option.icon }}</v-icon>
                    {{ option.title }}
                    <v-icon class="ml-1" v-if="option.status() === true">mdi-check-circle-outline</v-icon>
                    <v-icon class="ml-1" v-else-if="option.status() === false">mdi-circle-outline</v-icon>
                    <v-tooltip v-else :text="option.status()">
                        <template v-slot:activator="{ props }">
                            <v-icon class="ml-1" v-bind="props" color="warning">mdi-alert-outline</v-icon>
                        </template>
                    </v-tooltip>
                </v-chip>
            </template>
        </v-tooltip>
        </template>

        <v-menu v-if="perspectivesActive && !phone">
            <template v-slot:activator="{ props: menuProps }">
                <v-tooltip text="Show what one character noticed of each message, beside the message." location="top">
                    <template v-slot:activator="{ props: tooltipProps }">
                        <v-chip size="x-small" v-bind="mergeProps(menuProps, tooltipProps)"
                            :color="perspectiveCharacter ? 'success' : 'muted'"
                            :disabled="!appReady" class="ma-1">
                            <v-icon class="mr-1">mdi-eye-outline</v-icon>
                            {{ perspectiveChipLabel }}
                            <v-icon class="ml-1">mdi-menu-down</v-icon>
                        </v-chip>
                    </template>
                </v-tooltip>
            </template>
            <v-list density="compact">
                <v-list-item :active="!perspectiveCharacter" @click="$emit('update:perspectiveCharacter', null)">
                    <v-list-item-title>None</v-list-item-title>
                </v-list-item>
                <v-list-item v-for="name in activeCharacters" :key="name"
                    :active="name === perspectiveCharacter"
                    @click="$emit('update:perspectiveCharacter', name)">
                    <v-list-item-title>{{ name }}</v-list-item-title>
                </v-list-item>
            </v-list>
        </v-menu>

        <KnowledgeSyncIndicator v-if="perspectivesActive" :sync="scene?.data?.knowledge_sync" :disabled="appBusy || !appReady" />

        <SceneToolsSettings v-if="!phone" :app-busy="appBusy" :app-ready="appReady" />

        <v-tooltip v-if="sceneHelp" :text="sceneHelp" class="pre-wrap">
            <template v-slot:activator="{ props }">
                <v-chip size="x-small" v-bind="props" color="primary" variant="text" class="ma-1">
                    <v-icon class="mr-1">mdi-help-circle-outline</v-icon>
                    {{ sceneName }} instructions
                </v-chip>
            </template>
        </v-tooltip>

        <v-tooltip v-if="sceneExperimental" text="This scenario is classified as experimental, likely requiring usage of a strong LLM to produce a decent experience." class="pre-wrap">
            <template v-slot:activator="{ props }">
                <v-chip size="x-small" v-bind="props" variant="text" color="warning" class="ma-1">
                    <v-icon class="mr-1">mdi-flask</v-icon>
                    Experimental
                </v-chip>
            </template>
        </v-tooltip>

        <!-- if in creative mode provide a button to exit -->
        <v-chip v-if="scene?.environment === 'creative'" size="x-small" variant="tonal" color="secondary" class="ma-1" @click="exitCreativeMode()">
            <v-icon class="mr-1">mdi-exit-to-app</v-icon>
            Exit node editor
        </v-chip>

        <v-chip
            class="mx-1 text-capitalize agent-message-chip"
            :class="{ 'highlight-flash': messageHighlights[agent_name] }"
            @click="openAgentMessages(agent_name)"
            v-for="(message, agent_name) in agentMessages"
            :key="agent_name"
            color="highlight2"
            size="x-small">
            <v-icon class="mr-1">mdi-message-text-outline</v-icon>
            {{ agent_name }} {{ message.data.action }}
        </v-chip>
    </v-sheet>

    <RequestInput
        ref="requestDirectedRegenerate"
        title="Directed regenerate"
        :instructions="`Provide instructions for regeneration. ${primaryModifierLabel}+Enter submits.`"
        icon="mdi-refresh"
        inputType="multiline"
        @continue="directedRegenerateContinue"
        @cancel="pendingDirectedRegen = null"
    />

    <SceneToolShortcutModal ref="shortcutModal" :catalog="sceneToolActions" :template-groups="templateGroups" />

    <!-- Hotbuttons Section -->
    <div class="hotbuttons-section">


        <!-- Section 0: Loading indicator and regenerate tool -->

        <v-card class="hotbuttons-section-1">
            <v-card-actions>
                <v-progress-circular class="ml-3 mr-3" size="24" v-if="appBusy" indeterminate="disable-shrink"
                    color="primary"></v-progress-circular>                
                <v-icon class="ml-3 mr-3" v-else-if="isWaitingForInput()">mdi-keyboard</v-icon>
                <v-icon class="ml-3 mr-3" v-else>mdi-circle-outline</v-icon>

                <v-tooltip v-if="appBusy" location="top"
                    text="Interrupt the current generation(s)"
                    class="pre-wrap"
                    max-width="300px">
                    <template v-slot:activator="{ props }">
                        <v-btn class="hotkey mr-3" v-bind="props"
                            @click="interruptScene" color="primary" aria-label="Interrupt generation" icon>
                            <v-icon>mdi-stop-circle-outline</v-icon>
                        </v-btn>
                    </template>
                </v-tooltip>

                <v-divider vertical></v-divider>

                <!-- audio control -->
                <v-tooltip v-if="ttsAgentEnabled" location="top" text="Stop audio">
                    <template v-slot:activator="{ props }">
                        <v-btn class="hotkey mr-3" v-bind="props"
                            @click="cancelAudioQueue" 
                            :color="audioPlayedForMessageId ? 'play_audio' : ''"
                            :disabled="!audioPlayedForMessageId" 
                            aria-label="Stop audio"
                            icon>
                            <v-icon>mdi-volume-high</v-icon>
                        </v-btn>
                    </template>
                </v-tooltip>

                <v-tooltip :disabled="touch || appBusy || !appReady" location="top"
                    :text="regenTooltip(`Redo most recent AI message.\n[${primaryModifierLabel}: Provide instructions, +Alt: Rewrite]`)"
                    class="pre-wrap"
                    max-width="300px">
                    <template v-slot:activator="{ props }">
                        <v-btn class="hotkey" v-bind="props" :disabled="appBusy || !appReady || !canRegenerate"
                            @click="regenerate" color="primary" aria-label="Regenerate" icon>
                            <v-icon>mdi-refresh</v-icon>
                        </v-btn>
                    </template>
                </v-tooltip>

                <v-tooltip :disabled="touch || appBusy || !appReady" location="top"
                    :text="regenTooltip(`Redo most recent AI message (Nuke Option - use this to attempt to break out of repetition) \n[${primaryModifierLabel}: Provide instructions, +Alt: Rewrite]`)"
                    class="pre-wrap"
                    max-width="300px">
                    <template v-slot:activator="{ props }">
                        <v-btn class="hotkey" v-bind="props" :disabled="appBusy || !appReady || !canRegenerate"
                            @click="regenerateNuke" color="primary" aria-label="Regenerate (nuke option)" icon>
                            <v-icon>mdi-nuke</v-icon>
                        </v-btn>
                    </template>
                </v-tooltip>

                <!-- touch: no Ctrl/Alt to hold, so the variants are menu entries -->
                <v-menu v-if="touch">
                    <template v-slot:activator="{ props }">
                        <v-btn class="hotkey" v-bind="props" :disabled="appBusy || !appReady || !canRegenerate"
                            data-testid="regenerate-more" aria-label="More regenerate options" icon>
                            <v-icon>mdi-dots-vertical</v-icon>
                        </v-btn>
                    </template>
                    <v-list density="comfortable">
                        <v-list-item v-for="option in touchRegenOptions" :key="option.key"
                            :data-testid="`regenerate-${option.key}`" :title="option.title" min-height="48"
                            @click="startRegenerate(option)" />
                    </v-list>
                </v-menu>


                <v-tooltip v-if="commandActive" location="top"
                    text="Abort / end action.">
                    <template v-slot:activator="{ props }">
                        <v-btn class="hotkey mr-1" v-bind="props" :disabled="!isWaitingForInput()"
                            @click="sendHotButtonMessage('!abort')" color="primary" aria-label="Abort action" icon>
                            <v-icon>mdi-cancel</v-icon>
                            
                        </v-btn>
                        <span class="mr-1 ml-3 text-body-small text-muted">{{ commandName }}</span>
                    </template>
                </v-tooltip>
            </v-card-actions>
        </v-card>


        <!-- Section 2: Game Actions & Tools -->
        <v-card class="hotbuttons-section-2">
            <v-card-text class="pa-2">
                <div class="d-flex flex-wrap align-center" style="gap: 4px;">

                <!-- actor actions -->

                <SceneToolsActor
                    :disabled="appBusy || !appReady"
                    :npc-characters="npc_characters"
                    :shortcut-catalog="sceneToolActions"
                    :shortcuts="sceneToolShortcuts"
                    :shortcut-templates="sceneToolShortcutTemplates"
                    @shortcut-add="openShortcutModal"
                    @shortcut-edit="editShortcut"
                    @shortcut-add-template="installShortcutTemplate"
                />

                <!-- narrator actions -->

                <SceneToolsNarrator
                    :disabled="appBusy || !appReady"
                    ref="narratorTools"
                    :npc-characters="npc_characters"
                    :shortcut-catalog="sceneToolActions"
                    :shortcuts="sceneToolShortcuts"
                    :shortcut-templates="sceneToolShortcutTemplates"
                    @shortcut-add="openShortcutModal"
                    @shortcut-edit="editShortcut"
                    @shortcut-add-template="installShortcutTemplate"
                />

                <!-- director actions -->

                <SceneToolsDirector
                    :disabled="appBusy || !appReady"
                    ref="directorTools"
                    :npc-characters="npc_characters"
                    :scene-characters="scene_characters"
                    :agent-status="agentStatus"
                    :shortcut-catalog="sceneToolActions"
                    :shortcuts="sceneToolShortcuts"
                    :shortcut-templates="sceneToolShortcutTemplates"
                    @shortcut-add="openShortcutModal"
                    @shortcut-edit="editShortcut"
                    @shortcut-add-template="installShortcutTemplate"
                />

                <!-- advance time -->

                <SceneToolsTime :disabled="appBusy || !appReady" />

                <!-- world tools -->
                <SceneToolsWorld 
                    :disabled="appBusy || !appReady"
                    :npc-characters="npc_characters"
                    :world-state-templates="worldStateTemplates"
                    @open-world-state-manager="openWorldStateManager"
                />
                

                <!-- creative tools -->
                
                <SceneToolsCreative 
                    :disabled="appBusy || !appReady"
                    :active-characters="activeCharacters"
                    :inactive-characters="inactiveCharacters"
                    :passive-characters="passiveCharacters"
                    :player-character-name="playerCharacterName"
                    :scene="scene"
                    :world-state-templates="worldStateTemplates"
                />
                <!-- custom commands -->

                <SceneToolsCommands :disabled="appBusy || !appReady" />

                <!-- visualizer actions -->

                <SceneToolsVisual
                    :disabled="appBusy || !appReady"
                    :agent-status="agentStatus"
                    :visual-agent-ready="visualAgentReady"
                    :npc-characters="npc_characters"
                    :player-character="playerCharacterName"
                    :shortcut-catalog="sceneToolActions"
                    :shortcuts="sceneToolShortcuts"
                    :shortcut-templates="sceneToolShortcutTemplates"
                    @shortcut-add="openShortcutModal"
                    @shortcut-edit="editShortcut"
                    @shortcut-add-template="installShortcutTemplate"
                />

                <!-- save menu -->

                <SceneToolsSave :app-busy="appBusy" :app-ready="appReady" :scene="scene" />


                </div>
            </v-card-text>
        </v-card>



    </div>
</template>


<script>
import SceneToolsDirector from './SceneToolsDirector.vue';
import { assetTarget, setAssetMessage } from '@/utils/assetTargets';
import SceneToolsNarrator from './SceneToolsNarrator.vue';
import SceneToolsActor from './SceneToolsActor.vue';
import SceneToolsCreative from './SceneToolsCreative.vue';
import SceneToolsCommands from './SceneToolsCommands.vue';
import SceneToolsVisual from './SceneToolsVisual.vue';
import SceneToolsWorld from './SceneToolsWorld.vue';
import SceneToolsSettings from './SceneToolsSettings.vue';
import KnowledgeSyncIndicator from './KnowledgeSyncIndicator.vue';
import SceneToolsSave from './SceneToolsSave.vue';
import SceneToolsTime from './SceneToolsTime.vue';
import SceneToolShortcutModal from './SceneToolShortcutModal.vue';
import RequestInput from './RequestInput.vue';
import { mergeProps } from 'vue';
import { isTouch, quickToggleCount } from '@/mobile';
import { isPrimaryModifier, primaryModifierLabel } from '@/utils/keyboardModifiers';
import { applyShortcutTemplateMessage } from '@/utils/sceneToolShortcuts';
import { playthroughAvailable } from '@/utils/playthrough';
import { perspectivesEnabled } from '@/utils/sceneSettings';
import { perspectiveChipLabel } from '@/utils/messagePerspective';

export default {

    name: 'SceneTools',
    components: {
        KnowledgeSyncIndicator,
        SceneToolsDirector,
        SceneToolsNarrator,
        SceneToolsActor,
        SceneToolsCreative,
        SceneToolsCommands,
        SceneToolsVisual,
        SceneToolsSave,
        SceneToolsWorld,
        SceneToolsSettings,
        SceneToolsTime,
        SceneToolShortcutModal,
        RequestInput,
    },
    props: {
        appBusy: Boolean,
        appReady: {
            type: Boolean,
            default: true,
        },
        passiveCharacters: Array,
        inactiveCharacters: Array,
        activeCharacters: Array,
        playerCharacterName: String,
        messageInput: String,
        worldStateTemplates: Object,
        agentStatus: Object,
        scene: Object,
        visualAgentReady: Boolean,
        // most recent message-attached background asset the "Immersive"
        // chip promotes when the scene has no backdrop set yet
        sceneBackdropCandidate: String,
        audioPlayedForMessageId: [Number, String],
        perspectiveCharacter: {
            type: String,
            default: null,
        },
    },
    computed: {
        perspectivesActive() {
            return perspectivesEnabled(this.scene?.data);
        },

        perspectiveChipLabel() {
            return perspectiveChipLabel(this.perspectiveCharacter);
        },

        // Mirrors the button :disabled binding — the hotkey path bypasses the
        // DOM disabled state, so the regenerate handlers must gate on this too.
        canStartRegen() {
            return this.appReady && this.canRegenerate;
        },

        deactivatableCharacters() {
            // this.activeCharacters without playerCharacterName
            let characters = [];
            for (let character of this.activeCharacters) {
                if (character !== this.playerCharacterName) {
                    characters.push(character);
                }
            }
            return characters;
        },
        
        creativeGameMenuFiltered() {
            return this.creativeGameMenu.filter(option => {
                if (option.condition) {
                    return option.condition();
                } else {
                    return true;
                }
            });
        },

        ttsAgentEnabled() {
            const ttsAgent = this.agentStatus?.tts;
            return ttsAgent && ttsAgent.available;
        },

        sceneBackdropAssetId() {
            return this.scene?.data?.assets?.backdrop || null;
        },

        immersiveActive() {
            return !!(this.sceneBackdropAssetId && this.scene?.data?.assets?.backdrop_enabled);
        },

        visibleQuickSettings() {
            return this.quickSettings.filter(option => !option.condition || option.condition());
        },

        phone() {
            return this.$vuetify.display.smAndDown;
        },

        quickOnCount() {
            return quickToggleCount(this.visibleQuickSettings);
        },

        sceneToolShortcuts() {
            return this.appConfig()?.shortcuts?.scene_tools || {};
        },

        sceneToolShortcutTemplates() {
            return this.worldStateTemplates?.by_type?.scene_tool_shortcut || {};
        },

        templateGroups() {
            return this.worldStateTemplates?.managed?.groups || [];
        },
    },
    data() {
        return {
            // touch: tooltips that set their own `disabled` must still stay off
            touch: isTouch(),
            primaryModifierLabel,
            // what Ctrl/Cmd and Alt do on the regenerate buttons, for touch
            touchRegenOptions: [
                { key: 'direction', title: 'Regenerate with instructions', nuke: false, withDirection: true },
                { key: 'rewrite', title: 'Regenerate, rewrite in place', nuke: false, method: 'edit' },
                { key: 'direction-rewrite', title: 'Regenerate with instructions, rewrite', nuke: false, withDirection: true, method: 'edit' },
                { key: 'nuke-direction', title: 'Nuke with instructions', nuke: true, withDirection: true },
                { key: 'nuke-rewrite', title: 'Nuke, rewrite in place', nuke: true, method: 'edit' },
                { key: 'nuke-direction-rewrite', title: 'Nuke with instructions, rewrite', nuke: true, withDirection: true, method: 'edit' },
            ],
            commandActive: false,
            commandName: null,
            autoSave: true,
            autoProgress: true,
            sceneName: "Scene",
            sceneHelp: "",
            sceneExperimental: false,
            canAutoSave: false,
            // Backend-authoritative: whether the tail of scene history can
            // be regenerated right now. Drives the regenerate buttons.
            canRegenerate: false,
            canRegenerateReason: null,
            npc_characters: [],
            scene_characters: [],
            sceneToolActions: [],
            agentMessages: {},
            messageHighlights: {},
            pendingDirectedRegen: null,
            quickMenuOpen: false,
            quickSettings: [
                {"value": "toggleAutoSave", "title": "Auto Save", "icon": "mdi-content-save", "description": "Automatically save after each game-loop", "status": () => { return this.canAutoSave ? this.autoSave : "Manually save scene for auto-save to be available"; }},
                {"value": "toggleAutoProgress", "title": "Auto Progress", "icon": "mdi-robot", "description": "AI automatically progresses after player turn.", "status": () => { return this.autoProgress }},
                {"value": "toggleImmersive", "title": "Immersive", "icon": "mdi-image-area", "description": "Render the scene backdrop image behind the scene", "condition": () => { return !!(this.sceneBackdropAssetId || this.sceneBackdropCandidate) }, "status": () => { return this.immersiveActive }},
                {"value": "togglePlaythrough", "action": true, "title": "Replay", "icon": "mdi-play-box-outline", "description": "Replay the scene from the beginning, one message at a time.", "condition": () => { return playthroughAvailable(this.scene?.data?.history_stats) }, "status": () => { return this.isPlaythroughActive() }},
            ],
        }
    },
    inject: [
        'getWebsocket',
        'registerMessageHandler',
        'setInputDisabled',
        'isWaitingForInput',
        'creativeEditor',
        'appConfig',
        'getTrackedCharacterState',
        'getTrackedWorldState',
        'getPlayerCharacterName',
        'formatWorldStateTemplateString',
        'openAppConfig',
        'isPlaythroughActive',
        'startPlaythrough',
        // Provided by SceneMessages; flags the last regen-eligible
        // message as `regenerating` so its pager spinner shows up
        // before the in-place edit lands.
        'requestRegenerateLastMessage',
    ],
    emits: [
        'open-world-state-manager',
        'open-agent-messages',
        'cancel-audio-queue',
        'update:perspectiveCharacter',
    ],
    methods: {
        mergeProps,

        sendHotButtonMessage(message) {
            if (message == "!abort" || !this.appBusy) {
                this.getWebsocket().send(JSON.stringify({ type: 'interact', text: message }));
                this.setInputDisabled(true);
            }
        },

        toggleQuickSetting(setting) {
            if (setting == "toggleAutoSave") {
                this.autoSave = !this.autoSave;
                this.getWebsocket().send(JSON.stringify({ type: 'quick_settings', action: 'set', setting: 'auto_save', value: this.autoSave }));
            } else if (setting == "toggleAutoProgress") {
                this.autoProgress = !this.autoProgress;
                this.getWebsocket().send(JSON.stringify({ type: 'quick_settings', action: 'set', setting: 'auto_progress', value: this.autoProgress }));
            } else if (setting == "toggleImmersive") {
                this.toggleImmersive();
            } else if (setting == "togglePlaythrough") {
                this.startPlaythrough();
            }
        },

        toggleImmersive() {
            // the scene owns the backdrop: toggle rendering when one is set,
            // otherwise promote the most recent scene background image
            const message = { type: 'scene_assets', action: 'set_scene_backdrop' };
            if (this.sceneBackdropAssetId) {
                message.enabled = !this.immersiveActive;
            } else if (this.sceneBackdropCandidate) {
                this.getWebsocket().send(JSON.stringify(
                    setAssetMessage(this.sceneBackdropCandidate, [assetTarget.sceneBackdrop()]),
                ));
                message.enabled = true;
            } else {
                return;
            }
            this.getWebsocket().send(JSON.stringify(message));
        },

        openWorldStateManager(tab, sub1, sub2, sub3) {
            this.$emit('open-world-state-manager', tab, sub1, sub2, sub3);
        },

        openAgentMessages(agent_name) {
            delete this.agentMessages[agent_name];
            this.$emit('open-agent-messages', agent_name);
        },

        requestSceneToolActions() {
            this.getWebsocket().send(JSON.stringify({
                type: 'config',
                action: 'request_scene_tool_actions',
                data: {},
            }));
        },

        openShortcutModal(section) {
            this.$refs.shortcutModal.open(section);
        },

        editShortcut(shortcut) {
            this.$refs.shortcutModal.openEdit(shortcut);
        },

        installShortcutTemplate(template) {
            this.getWebsocket().send(JSON.stringify(applyShortcutTemplateMessage(template)));
        },

        directedRegenerateContinue(direction) {
            if (!this.pendingDirectedRegen) return;
            if (this.appBusy) return;

            const { nuke_repetition, method } = this.pendingDirectedRegen;
            this.pendingDirectedRegen = null;

            if (!this.canStartRegen) return;

            // Nothing regenerable on the frontend either — also flags the
            // target slot as `regenerating` for its pager spinner.
            if (!this.requestRegenerateLastMessage()) return;

            this.setInputDisabled(true);
            this.getWebsocket().send(JSON.stringify({
                type: 'assistant',
                action: 'regenerate_directed',
                nuke_repetition,
                method,
                direction,
            }));
        },

        // Tooltip text for the regenerate buttons.
        regenTooltip(baseText) {
            if (this.canRegenerate) return baseText;
            return this.canRegenerateReason || 'Nothing to regenerate.';
        },

        regenerate(event) {
            // primary modifier (Ctrl/Cmd) opens the directed regenerate dialog,
            // Alt rewrites in place
            this.startRegenerate({
                nuke: false,
                withDirection: isPrimaryModifier(event),
                method: event.altKey ? "edit" : "replace",
            });
        },

        regenerateNuke(event) {
            this.startRegenerate({
                nuke: true,
                withDirection: isPrimaryModifier(event),
                method: event.altKey ? "edit" : "replace",
            });
        },

        // the shared body of the regenerate buttons and their touch menu
        startRegenerate({ nuke, withDirection, method = "replace" }) {
            const nuke_repetition = nuke ? 0.5 : 0.0;

            if (!this.canStartRegen) return;

            if (withDirection) {
                this.pendingDirectedRegen = { nuke_repetition, method };
                this.$refs.requestDirectedRegenerate?.openDialog({});
                return;
            }

            if (this.appBusy) return;

            if (!this.requestRegenerateLastMessage()) return;

            this.setInputDisabled(true);
            this.getWebsocket().send(JSON.stringify({
                type: 'assistant',
                action: 'regenerate',
                nuke_repetition,
            }));
        },

        interruptScene() {
            this.getWebsocket().send(JSON.stringify({ type: 'interrupt' }));
        },

        exitCreativeMode() {
            if (this.appBusy) return;
            this.setInputDisabled(true);
            this.getWebsocket().send(JSON.stringify({ type: 'assistant', action: 'set_environment', environment: 'scene' }));
        },

        cancelAudioQueue() {
            this.$emit('cancel-audio-queue');
        },

        // Handle incoming messages

        handleMessage(data) {

            if (data.type === "command_status") {
                if(data.status === "started") {
                    this.commandActive = true;
                    this.commandName = data.name;
                } else {
                    this.commandActive = false;
                    this.commandName = null;
                }
            } else if (data.type === "config" && data.action === "scene_tool_actions") {
                this.sceneToolActions = data.data.actions;
                return;
            } else if (data.type === "scene_status") {
                // the catalog is static per backend build — keep requesting on
                // scene_status until the first response lands, then never again
                if (!this.sceneToolActions.length) {
                    this.requestSceneToolActions();
                }
                this.canAutoSave = data.data.can_auto_save;
                this.canRegenerate = data.data.can_regenerate;
                this.canRegenerateReason = data.data.can_regenerate_reason;
                this.autoSave = data.data.auto_save;
                this.autoProgress = data.data.auto_progress;
                this.sceneHelp = data.data.help;
                this.sceneExperimental = data.data.experimental;
                this.sceneName = data.name;

                // collect npc characters
                this.npc_characters = [];
                this.scene_characters = data.data.characters || [];
                for (let character of data.data.characters) {
                    if (!character.is_player) {
                        this.npc_characters.push(character.name);
                    }
                }
                return;
            } else if (data.type === "quick_settings" && data.action === 'set_done') {
                return;
            } else if (data.type === "assistant" && data.action === "regenerate_done") {
                this.setInputDisabled(!this.isWaitingForInput());
                return;
            } else if (data.type === "assistant" && data.action === "regenerate_failed") {
                this.setInputDisabled(!this.isWaitingForInput());
                return;
            } else if (data.type === 'agent_message') {
                const agent = data.data.agent;
                this.agentMessages[agent] = data;

                // Trigger highlight animation
                this.messageHighlights[agent] = true;
                setTimeout(() => {
                    this.messageHighlights[agent] = false;
                }, 1000); // Remove highlight after 1 second
            }


        },

    },
    mounted() {
    },
    created() {
        this.registerMessageHandler(this.handleMessage);
    }
}

</script>

<style scoped>
.hotbuttons-section {
    display: flex;
    justify-content: flex-start;
    margin-bottom: 10px;
    flex-wrap: wrap;
    gap: 5px;
}

.hotbuttons-section-1,
.hotbuttons-section-2,
.hotbuttons-section-3 {
    display: flex;
    align-items: center;
    flex-shrink: 0;
    min-width: 0;
}

/* Make card content responsive */
.hotbuttons-section-2 .v-card-text {
    padding: 8px !important;
}

.hotbuttons-section-2 .d-flex {
    min-height: 40px;
}

/* Consistent button styling for all sections */
.hotbuttons-section .v-btn,
.hotbuttons-section-1 .v-btn,
.hotbuttons-section-2 .v-btn {
    min-width: 40px !important;
    width: 40px !important;
    height: 40px !important;
    padding: 0 !important;
    margin: 2px !important;
}

.hotbuttons-section .v-btn.v-btn--icon,
.hotbuttons-section-1 .v-btn.v-btn--icon,
.hotbuttons-section-2 .v-btn.v-btn--icon {
    border-radius: 50% !important;
}

.hotbuttons-section .v-progress-circular,
.hotbuttons-section-1 .v-progress-circular,
.hotbuttons-section-2 .v-progress-circular {
    margin: 2px 4px;
}

/* Ensure proper spacing for child components */
.hotbuttons-section-2 > div > * {
    margin: 2px;
}

/* Ensure v-card-actions maintains compact styling */
.hotbuttons-section-1 .v-card-actions {
    padding: 8px !important;
    min-height: 40px;
}

@media (max-width: 768px) {
    .hotbuttons-section {
        flex-direction: column;
        align-items: stretch;
    }
    
    .hotbuttons-section-1,
    .hotbuttons-section-2,
    .hotbuttons-section-3 {
        width: 100%;
        margin-bottom: 5px;
    }
    
    .hotbuttons-section-2 .d-flex {
        justify-content: center;
    }
}

@media (max-width: 480px) {
    .hotbuttons-section {
        gap: 3px;
    }
    
    .hotbuttons-section-2 .d-flex {
        gap: 2px !important;
    }
    
    .hotbuttons-section .v-btn,
    .hotbuttons-section-1 .v-btn,
    .hotbuttons-section-2 .v-btn {
        min-width: 36px !important;
        width: 36px !important;
        height: 36px !important;
        margin: 1px !important;
    }
}

/* phone: both cards become one row of icons that scrolls sideways, and the
   quick-setting chips are big enough to tap */
@media (max-width: 959.98px) {
    .hotbuttons-section {
        flex-direction: row;
        align-items: center;
        flex-wrap: nowrap;
        gap: 0;
        overflow-x: auto;
        overscroll-behavior-x: contain;
        scrollbar-width: none;
    }

    .hotbuttons-section-1,
    .hotbuttons-section-2,
    .hotbuttons-section-3 {
        width: auto;
        margin-bottom: 0;
        flex: none;
    }

    .hotbuttons-section .v-card {
        background: transparent;
        box-shadow: none;
    }

    .hotbuttons-section .v-btn.hotkey {
        min-width: 48px !important;
        width: 48px !important;
        height: 48px !important;
        margin: 0 !important;
    }

    .hotbuttons-section-2 .d-flex {
        flex-wrap: nowrap !important;
        justify-content: flex-start;
    }

    .scene-quick-settings .v-chip {
        min-height: 40px;
        height: 40px;
        font-size: 0.8125rem;
    }

    /* one line that scrolls sideways, like the tool row below it */
    .scene-quick-settings--phone {
        display: flex;
        flex-wrap: nowrap;
        align-items: center;
        overflow-x: auto;
        overscroll-behavior-x: contain;
        scrollbar-width: none;
    }

    .scene-quick-settings--phone > * {
        flex: none;
    }

    .scene-quick-menu .v-list-item {
        min-height: 48px;
    }
}

.pre-wrap {
    white-space: pre-wrap;
}

.btn-notification {
    position: absolute;
    top: 0px;
    right: 0px;
    font-size: 15px;
    border-radius: 50%;
    width: 20px;
    height: 20px;
    display: flex;
    justify-content: center;
    align-items: center;
}

.agent-message-chip {
    transition: all 0.3s ease-in-out;
}

.agent-message-chip.highlight-flash {
    animation: highlight-pulse 1s ease-in-out;
}

@keyframes highlight-pulse {
    0% {
        transform: scale(1);
        box-shadow: 0 0 0 rgba(var(--v-theme-highlight2), 0.4);
    }
    50% {
        transform: scale(1.05);
        box-shadow: 0 0 10px rgba(var(--v-theme-highlight2), 0.8);
    }
    100% {
        transform: scale(1);
        box-shadow: 0 0 0 rgba(var(--v-theme-highlight2), 0.4);
    }
}

.hotbuttons-section .v-btn.v-btn--variant-elevated,
.hotbuttons-section-1 .v-btn.v-btn--variant-elevated,
.hotbuttons-section-2 .v-btn.v-btn--variant-elevated {
    background-color: transparent !important;
    box-shadow: none !important;
}
</style>