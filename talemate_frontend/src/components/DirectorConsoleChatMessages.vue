<template>
    <div class="message-container">
        <div v-for="(m, idx) in messages" :key="m.id || idx" class="message-row" :class="(m.source === 'user' || m.type === 'user_interaction') ? 'from-user' : 'from-director'">
            <v-card
                class="message-card pa-2"
                :color="getMessageColor(m)"
                variant="tonal"
                elevation="1"
                rounded
            >
                <DirectorConsoleChatMessageConfirm
                    v-if="m.type === 'confirm_request'"
                    :id="m.id"
                    :name="m.name"
                    :description="m.description"
                    :decision="m.decision"
                    :timer="m.timer"
                    :confirming="confirming[m.id]"
                    @decide="onDecide"
                />
                <DirectorConsoleChatMessageActionResult
                    v-else-if="m.type === 'action_result' || m.type === 'batch_result'"
                    :name="m.type === 'batch_result' ? `Batch: ${m.applied_count} applied · ${m.not_applied_count} not applied` : m.name"
                    :details="m.type === 'batch_result' ? m.message : undefined"
                    :args="m.arguments"
                    :result="m.result"
                />
                <DirectorConsoleChatMessageAssetView
                    v-else-if="m.type === 'asset_view'"
                    :asset-id="m.asset_id"
                    :message="m.message"
                />
                <div v-else-if="m.type === 'user_interaction'" class="text-body-medium">
                    <v-chip :size="phone ? undefined : 'x-small'" label color="primary" class="mr-2">{{ m.is_direction ? 'instruction' : 'user' }}</v-chip>
                    <span v-if="m.is_direction">{{ m.user_input }}</span>
                    <span v-else-if="m.user_input && m.user_input.trim()">User interacted: {{ m.preview || m.user_input }}</span>
                    <span v-else>User decided to yield the turn back to you</span>
                </div>
                <DirectorConsoleChatMessageMarkdown v-else-if="!m.loading && m.type !== 'compaction_notice'" :text="m.message" />
                <DirectorConsoleChatMessageLoading v-else-if="m.loading" :label="m.loading_label" />
                <v-alert v-else-if="m.type === 'compaction_notice'" density="compact" variant="tonal" color="muted">
                    <v-icon start>mdi-archive</v-icon>
                    {{ m.message }}
                </v-alert>
            </v-card>
            <div v-if="!readonly && phone" class="message-actions">
                <MessageActionsMenu
                    v-if="messageActions(m, idx).length"
                    :actions="messageActions(m, idx)"
                    @action="key => onMenuAction(key, m)"
                />
            </div>
            <div v-else-if="!readonly" class="message-actions">
                <ConfirmActionInline
                    confirm-label="Delete"
                    color="delete"
                    icon="mdi-close"
                    :disabled="appBusy || !appReady || !idx || !m.id"
                    @confirm="onRemove(m.id)"
                    size="x-small"
                    density="comfortable"
                    vertical
                />
                <v-btn
                    v-if="isLastDirectorText(idx)"
                    size="x-small"
                    icon
                    variant="text"
                    density="comfortable"
                    color="primary"
                    :disabled="appBusy || !appReady || !idx"
                    @click.stop="onRegenerateLast()"
                >
                    <v-tooltip activator="parent" location="top">Regenerate</v-tooltip>
                    <v-icon>mdi-refresh</v-icon>
                </v-btn>
            </div>
        </div>
        <div v-if="messages.length === 0" class="text-body-small text-muted pa-2">
            <slot name="empty">No messages yet</slot>
        </div>
        <ConfirmActionPrompt
            ref="deletePrompt"
            action-label="Delete message"
            description="Delete this message from the chat?"
            icon="mdi-close"
            color="delete"
            confirm-text="Delete"
            cancel-text="Cancel"
            @confirm="params => onRemove(params && params.id)"
        />
    </div>
    
</template>

<script>
import DirectorConsoleChatMessageConfirm from './DirectorConsoleChatMessageConfirm.vue';
import DirectorConsoleChatMessageActionResult from './DirectorConsoleChatMessageActionResult.vue';
import DirectorConsoleChatMessageMarkdown from './DirectorConsoleChatMessageMarkdown.vue';
import DirectorConsoleChatMessageLoading from './DirectorConsoleChatMessageLoading.vue';
import DirectorConsoleChatMessageAssetView from './DirectorConsoleChatMessageAssetView.vue';
import ConfirmActionInline from './ConfirmActionInline.vue';
import ConfirmActionPrompt from './ConfirmActionPrompt.vue';
import MessageActionsMenu from './MessageActionsMenu.vue';

export default {
    name: 'DirectorConsoleChatMessages',
    components: {
        DirectorConsoleChatMessageConfirm,
        DirectorConsoleChatMessageActionResult,
        DirectorConsoleChatMessageMarkdown,
        DirectorConsoleChatMessageLoading,
        DirectorConsoleChatMessageAssetView,
        ConfirmActionInline,
        ConfirmActionPrompt,
        MessageActionsMenu,
    },
    props: {
        messages: {
            type: Array,
            default: () => [],
        },
        readonly: {
            type: Boolean,
            default: false,
        },
        confirming: {
            type: Object,
            default: () => ({}),
        },
        appBusy: {
            type: Boolean,
            default: false,
        },
        appReady: {
            type: Boolean,
            default: true,
        },
    },
    emits: ['confirm-action', 'remove-message', 'regenerate-last'],
    computed: {
        phone() {
            return this.$vuetify.display.smAndDown;
        },
    },
    methods: {
        // phone: delete / regenerate behind one "⋮" (the delete asks once)
        messageActions(m, idx) {
            const disabled = this.appBusy || !this.appReady;
            const actions = [];
            if(idx && m.id) {
                actions.push({ key: 'delete', title: 'Delete', icon: 'mdi-close', disabled });
            }
            if(idx && this.isLastDirectorText(idx)) {
                actions.push({ key: 'regenerate', title: 'Regenerate', icon: 'mdi-refresh', disabled });
            }
            return actions;
        },
        onMenuAction(key, m) {
            if(key === 'delete') {
                this.$refs.deletePrompt.initiateAction({ id: m.id });
            } else if(key === 'regenerate') {
                this.onRegenerateLast();
            }
        },
        getMessageColor(m) {
            if(m && (m.source === 'user' || m.type === 'user_interaction')) return 'actor';
            if(m && (m.type === 'action_result' || m.type === 'batch_result')) return 'dchat_msg_action_result';
            if(m && m.type === 'compaction_notice') return 'dchat_msg_compaction';
            if(m && m.type === 'asset_view') return 'dchat_msg_director';
            return 'dchat_msg_director';
        },
        onDecide(payload) {
            this.$emit('confirm-action', payload);
        },
        isLastDirectorText(idx) {
            if(!this.messages || this.messages.length === 0) return false;
            if(idx !== this.messages.length - 1) return false;
            const m = this.messages[idx];
            return !!(m && m.source === 'director' && m.type === 'text' && !m.loading);
        },
        onRemove(id) {
            if(!id) return;
            this.$emit('remove-message', id);
        },
        onRegenerateLast() {
            this.$emit('regenerate-last');
        },
    },
}
</script>

<style scoped>
.message-container {
    flex: 1;
    overflow: auto;
    min-height: 200px;
}
.message-row {
    display: flex;
    margin: 4px 6px;
}
.message-row.from-user .message-actions {
    order: 0;
    margin-left: 6px;
}
.message-row.from-director .message-actions {
    margin-left: 6px;
}
.message-row.from-user {
    justify-content: flex-end;
}
.message-row.from-director {
    justify-content: flex-start;
}
.message-card {
    width: 100%;
    max-width: 100%;
}
.message-actions {
    display: flex;
    flex-direction: column;
    gap: 2px;
    align-items: center;
}
</style>

