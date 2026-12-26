<template>
    <div>
    <v-toolbar density="compact" flat color="transparent" class="chat-selector-toolbar">
        <v-select
            v-if="chatSelectItems.length > 0"
            :model-value="activeChatId"
            :items="chatSelectItems"
            item-title="title"
            item-value="value"
            density="compact"
            variant="solo-filled"
            flat
            hide-details
            :disabled="appBusy || !appReady"
            class="chat-select ml-5"
            @update:model-value="$emit('select-chat', $event)"
        />

        <v-tooltip text="New chat" location="top">
            <template v-slot:activator="{ props }">
                <v-btn
                    v-bind="props"
                    icon
                    size="small"
                    variant="text"
                    :disabled="appBusy || !appReady"
                    @click="$emit('start-chat')"
                >
                    <v-icon>mdi-plus</v-icon>
                </v-btn>
            </template>
        </v-tooltip>

        <v-btn color="delete" icon variant="text" size="small" :disabled="!activeChatId || appBusy || !appReady" @click="$emit('delete-chat')">
            <v-icon>mdi-delete-outline</v-icon>
            <v-tooltip activator="parent" location="top">Delete chat</v-tooltip>
        </v-btn>
    </v-toolbar>

    <v-toolbar density="compact" flat color="transparent" :class="{ 'wrapping-toolbar': phone }">
        <v-toolbar-title class="text-title-small text-muted d-flex align-center" :class="{ 'flex-wrap ga-1': phone }" style="overflow: visible;">

            <v-tooltip v-if="activeChatId" text="Select chat mode" location="top">
                <template v-slot:activator="{ props: tooltipProps }">
                    <v-menu>
                        <template v-slot:activator="{ props: menuProps }">
                            <v-chip
                                v-bind="Object.assign({}, menuProps, tooltipProps)"
                                :size="phone ? undefined : 'small'"
                                :color="modeOptions[mode].color"
                                label
                                clickable
                                class="ml-1"
                                :disabled="appBusy || !appReady"
                            >
                                <v-icon start>{{ modeOptions[mode].icon }}</v-icon>
                                {{ modeOptions[mode].title }}
                                <v-icon end>mdi-chevron-down</v-icon>
                            </v-chip>
                        </template>
                        <v-list density="compact">
                            <v-list-item
                                v-for="modeOption in modeOptions"
                                :key="modeOption.value"
                                @click="$emit('update-mode', modeOption.value)"
                                :active="mode === modeOption.value"
                            >
                                <template v-slot:prepend>
                                    <v-icon>{{ modeOption.icon }}</v-icon>
                                </template>
                                <v-list-item-title>{{ modeOption.title }}</v-list-item-title>
                            </v-list-item>
                        </v-list>
                    </v-menu>
                </template>
            </v-tooltip>

            <v-tooltip v-if="activeChatId" text="Toggle write-action confirmation" location="top">
                <template v-slot:activator="{ props }">
                    <v-chip
                        :disabled="appBusy"
                        v-bind="props"
                        :size="phone ? undefined : 'small'"
                        class="ml-1"
                        :color="confirmWriteActions ? 'success' : 'warning'"
                        label
                        clickable
                        @click="$emit('update-confirm-write-actions', !confirmWriteActions)"
                    >
                        <v-icon start>{{ confirmWriteActions ? 'mdi-shield-check' : 'mdi-shield-off-outline' }}</v-icon>
                        {{ confirmWriteActions ? 'Confirm On' : 'Confirm Off' }}
                    </v-chip>
                </template>
            </v-tooltip>

            <DirectorActionsMenu
                v-if="activeChatId"
                mode="chat"
                :app-busy="appBusy"
                :app-ready="appReady"
            />

        </v-toolbar-title>



        <!-- phone: no hover, so the token budget and the cheat sheet open on tap -->
        <v-menu v-if="phone" :close-on-content-click="false" location="bottom end">
            <template v-slot:activator="{ props }">
                <v-btn
                    v-bind="props"
                    icon="mdi-information-outline"
                    variant="text"
                    color="muted"
                    size="40"
                    aria-label="Chat info"
                    data-testid="director-chat-info"
                />
            </template>
            <v-card max-width="320">
                <v-card-text class="text-body-small">
                    <div v-if="tokens != null" class="mb-3">
                        <div class="text-muted">Tokens / Scene Context Max. / Chat Context Max.</div>
                        <div class="font-weight-medium">
                            {{ tokens }} / {{ budgets ? budgets.scene_context : '-' }} / {{ budgets ? budgets.director_chat : '-' }}
                        </div>
                    </div>
                    <div class="pre-wrap">{{ usageCheatSheet }}</div>
                </v-card-text>
            </v-card>
        </v-menu>

        <v-tooltip v-if="!phone && tokens != null" text="Tokens / Scene Context Max. / Chat Context Max." location="top">
            <template v-slot:activator="{ props }">
                <v-chip size="small" class="mr-2" variant="text" color="muted" label v-bind="props">
                    <v-icon start>mdi-counter</v-icon>
                    {{ tokens }}
                    <span class="mx-1">/</span>

                    <span v-if="budgets">{{ budgets.scene_context }}</span>
                    <span v-else>-</span>

                    <span class="mx-1">/</span>

                    <span v-if="budgets">{{ budgets.director_chat }}</span>
                    <span v-else>-</span>
                </v-chip>
            </template>
        </v-tooltip>

        <v-tooltip v-if="!phone" :text="usageCheatSheet" location="top" max-width="300" class="pre-wrap">
            <template v-slot:activator="{ props }">
                <v-icon v-bind="props" color="muted">mdi-information-outline</v-icon>
            </template>
        </v-tooltip>

    </v-toolbar>
    </div>

</template>

<script>
import DirectorActionsMenu from './DirectorActionsMenu.vue';

const usageCheatSheet = "Chat with the director about the story.\n\nPlan what to do next, ask it to make changes or retrieve information.\n\nThis is a new, experimental feature and can absolutely destroy your scene. Save often.\n\nAbsolute minimum recommended parameters: 12k+ context, 32B+ model with reasoning enabled. Operating with smaller LLMs can work, but requests need to be specific and sessions short.\n\nIdeally, aim for 100B+ models."

export default {
    name: 'DirectorConsoleChatsToolbar',
    components: {
        DirectorActionsMenu,
    },
    props: {
        activeChatId: {
            type: [String, Number, Object],
            default: null,
        },
        tokens: {
            type: Number,
            default: null,
        },
        mode: {
            type: String,
            default: 'normal',
        },
        budgets: {
            type: Object,
            default: null,
        },
        confirmWriteActions: {
            type: Boolean,
            default: true,
        },
        appBusy: {
            type: Boolean,
            default: false,
        },
        appReady: {
            type: Boolean,
            default: true,
        },
        chats: {
            type: Array,
            default: () => [],
        },
    },
    data() {
        return {
            usageCheatSheet: usageCheatSheet,
        }
    },
    emits: ['start-chat', 'delete-chat', 'update-mode', 'update-confirm-write-actions', 'select-chat'],
    computed: {
        phone() {
            return this.$vuetify.display.smAndDown;
        },
        modeOptions() {
            return {
                normal: { value: 'normal', title: 'Normal', icon: 'mdi-chat-processing', color: '' },
                decisive: { value: 'decisive', title: 'Decisive', icon: 'mdi-lightning-bolt', color: 'warning' },
                nospoilers: { value: 'nospoilers', title: 'No Spoilers', icon: 'mdi-emoticon-cool', color: 'primary' },
                generate_arc: { value: 'generate_arc', title: 'Generate Arc', icon: 'mdi-movie-open', color: 'success' },
                generate_arc_expand: { value: 'generate_arc_expand', title: 'Generate Arc (Expand)', icon: 'mdi-lightning-bolt', color: 'success' }
            }
        },
        chatSelectItems() {
            return this.chats.map(chat => {
                const shortId = (chat.id || '').substring(0, 4);
                return {
                    title: chat.title || `Untitled Chat (${shortId})`,
                    value: chat.id,
                };
            });
        },
    }
}
</script>

<style scoped>

.pre-wrap {
    white-space: pre-wrap;
}

.chat-selector-toolbar :deep(.v-toolbar__content) {
    padding-right: 0;
}

/* phone: the chips wrap onto a second line instead of running off the edge */
.wrapping-toolbar :deep(.v-toolbar__content) {
    height: auto !important;
    min-height: 48px;
    flex-wrap: wrap;
    row-gap: 4px;
    padding-top: 4px;
    padding-bottom: 4px;
}
.wrapping-toolbar :deep(.v-toolbar-title) {
    flex: 1 1 0;
    min-width: 0;
}

</style>


