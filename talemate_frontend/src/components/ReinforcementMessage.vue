<template>
    <CollapsedMessageRow
        class="reinforcement-row"
        icon="mdi-image-auto-adjust"
        kind="State Update"
        :label="label"
        :color="getMessageColor('reinforcement')"
        :tooltip="tooltip"
        expandable
        :expanded="expanded"
        removable
        editable
        remove-label="Remove this state reinforcement from the history"
        :locked="locked"
        @toggle="toggle"
        @remove="remove"
        @edit="editFromMenu"
        @mouseenter="hovered = true"
        @mouseleave="hovered = false">
        <div v-if="expanded" class="reinforcement-details">
            <div v-if="editing">
                <v-textarea
                    ref="textarea"
                    v-model="draft"
                    color="highlight1"
                    bg-color="surface"
                    density="compact"
                    rows="2"
                    max-rows="12"
                    auto-grow
                    persistent-hint
                    :hint="editHint"
                    @keydown.enter.exact="onEnter"
                    @keydown.escape.prevent="cancelEdit"
                    @blur="cancelEdit" />
                <div v-if="touch" class="d-flex mt-1">
                    <v-btn class="mr-2" color="success" variant="tonal" min-height="40" prepend-icon="mdi-content-save" data-testid="edit-save" @mousedown.prevent @click="save">Save</v-btn>
                    <v-btn color="cancel" variant="text" min-height="40" prepend-icon="mdi-cancel" data-testid="edit-cancel" @mousedown.prevent @click="cancelEdit">Cancel</v-btn>
                </div>
                <HistoryEditNotice :message-id="message.id" />
            </div>
            <template v-else>
                <div
                    ref="text"
                    class="reinforcement-text"
                    :class="{ clamped: !showAll }"
                    :style="getMessageStyle('reinforcement')"
                    @dblclick="startEdit">{{ message.text }}</div>
                <div class="reinforcement-footer">
                    <v-btn
                        v-if="overflowing || showAll"
                        class="reinforcement-more mr-2"
                        size="x-small"
                        variant="text"
                        :append-icon="showAll ? 'mdi-chevron-up' : 'mdi-chevron-down'"
                        @click="showAll = !showAll">{{ showAll ? 'Show less' : 'Show more' }}</v-btn>
                    <v-chip
                        v-show="hovered"
                        class="reinforcement-edit-hint"
                        size="x-small"
                        color="mutedheader"
                        variant="text">
                        <v-icon>mdi-pencil</v-icon>
                        {{ locked ? 'Editing locked' : 'Double-click to edit.' }}
                    </v-chip>
                </div>
            </template>
        </div>
    </CollapsedMessageRow>
</template>

<script>
import HistoryEditNotice from './HistoryEditNotice.vue';
import CollapsedMessageRow from './CollapsedMessageRow.vue';
import { isTouch } from '@/mobile.js';

export default {
    name: 'ReinforcementMessage',
    components: {
        HistoryEditNotice,
        CollapsedMessageRow,
    },
    props: {
        message: { type: Object, required: true },
        // the newest entry of its tracked state: an edit also becomes the state's answer
        latest: { type: Boolean, default: true },
        locked: Boolean,
    },
    inject: ['requestDeleteMessage', 'getWebsocket', 'getMessageColor', 'getMessageStyle'],
    data() {
        return {
            expanded: false,
            hovered: false,
            touch: isTouch(),
            showAll: false,
            overflowing: false,
            editing: false,
            draft: '',
        };
    },
    computed: {
        subject() {
            return this.message.character || 'World';
        },
        label() {
            return `${this.subject} — ${this.message.question}`;
        },
        tooltip() {
            const action = this.expanded ? 'Click to collapse.' : 'Click to show the answer.';
            return `State Update for ${this.subject}: ${this.message.question} ${action}`;
        },
        editHint() {
            const keys = this.touch
                ? 'Enter adds a new line. Use Save to submit.'
                : 'Enter to save, Shift+Enter for a new line, Esc to cancel.';
            if (this.latest) return `Saving also updates the tracked state's answer. ${keys}`;
            return `An earlier answer: saving changes only this entry. ${keys}`;
        },
    },
    watch: {
        'message.text'() {
            this.measure();
        },
        showAll(value) {
            if (!value) this.measure();
        },
    },
    methods: {
        toggle() {
            this.expanded = !this.expanded;
            if (!this.expanded) {
                this.editing = false;
                return;
            }
            this.measure();
        },
        measure() {
            // the fully shown answer is not clamped, so it cannot tell whether it overflows
            if (this.showAll) return;
            this.$nextTick(() => {
                const el = this.$refs.text;
                this.overflowing = !!el && el.scrollHeight > el.clientHeight + 1;
            });
        },
        // touch: a plain Enter is the soft keyboard's new line; Save submits
        onEnter(event) {
            if (this.touch) return;
            event.preventDefault();
            this.save();
        },
        // the touch menu's Edit: the editor lives in the expanded details
        editFromMenu() {
            if (!this.expanded) {
                this.toggle();
            }
            this.$nextTick(() => this.startEdit());
        },
        startEdit() {
            if (this.locked) return;
            this.draft = this.message.text;
            this.editing = true;
            this.$nextTick(() => this.$refs.textarea?.focus());
        },
        cancelEdit() {
            if (!this.editing) return;
            this.editing = false;
            this.measure();
        },
        save() {
            const text = this.draft.trim();
            this.editing = false;
            if (text && text !== this.message.text) {
                this.getWebsocket().send(JSON.stringify({
                    type: 'scene_message',
                    action: 'edit',
                    id: this.message.id,
                    text,
                }));
            }
            this.measure();
        },
        remove() {
            this.requestDeleteMessage(this.message.id);
        },
    },
};
</script>

<style scoped>
.reinforcement-details { margin: 6px 16px 0 28px; }
.reinforcement-text {
    white-space: pre-wrap;
    overflow-wrap: anywhere;
}
.reinforcement-text.clamped {
    display: -webkit-box;
    -webkit-line-clamp: 6;
    line-clamp: 6;
    -webkit-box-orient: vertical;
    overflow: hidden;
}
.reinforcement-footer {
    display: flex;
    align-items: center;
    min-height: 24px;
}
.reinforcement-more { margin-left: -8px; }
.reinforcement-edit-hint { margin-left: -8px; }
.reinforcement-more + .reinforcement-edit-hint { margin-left: 0; }
</style>
