<template>
    <v-menu v-model="open" :close-on-content-click="false" location="bottom end" @update:model-value="onToggle">
        <template #activator="{ props: menuProps }">
            <v-btn
                v-bind="menuProps"
                class="message-actions-button"
                data-testid="message-actions"
                icon="mdi-dots-vertical"
                variant="text"
                size="40"
                aria-label="Message actions" />
        </template>
        <v-list v-if="!confirming" density="comfortable" class="message-actions-list">
            <v-list-item
                v-for="action in actions"
                :key="action.key"
                :disabled="action.disabled"
                :prepend-icon="action.icon"
                :title="action.title"
                :data-testid="`message-action-${action.key}`"
                min-height="48"
                @click="pick(action, $event)" />
        </v-list>
        <v-list v-else density="comfortable" class="message-actions-list">
            <v-list-subheader>{{ confirmText }}</v-list-subheader>
            <v-list-item
                prepend-icon="mdi-delete"
                title="Delete"
                base-color="error"
                data-testid="message-action-confirm-delete"
                min-height="48"
                @click="confirmDelete" />
            <v-list-item
                prepend-icon="mdi-cancel"
                title="Cancel"
                min-height="48"
                @click="open = false" />
        </v-list>
    </v-menu>
</template>

<script>
// A message's actions behind one always-visible "⋮" (touch screens have no
// hover toolbar). `delete` asks again before it is emitted.
export default {
    name: 'MessageActionsMenu',
    props: {
        // [{key, title, icon, disabled?}]
        actions: { type: Array, required: true },
        confirmText: { type: String, default: 'Delete this message?' },
    },
    emits: ['action'],
    data() {
        return { open: false, confirming: false };
    },
    methods: {
        onToggle(value) {
            if (!value) {
                this.confirming = false;
            }
        },
        pick(action, event) {
            if (action.key === 'delete') {
                this.confirming = true;
                return;
            }
            this.open = false;
            // let the menu finish closing: it hands focus back to the "⋮",
            // which would end an edit the action starts
            setTimeout(() => this.$emit('action', action.key, event), 0);
        },
        confirmDelete() {
            this.open = false;
            setTimeout(() => this.$emit('action', 'delete'), 0);
        },
    },
};
</script>
