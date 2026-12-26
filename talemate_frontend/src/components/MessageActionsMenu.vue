<template>
    <v-menu v-model="open" location="bottom end">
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
        <v-list density="comfortable" class="message-actions-list">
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
    </v-menu>
</template>

<script>
// A message's actions behind one always-visible "⋮" (touch screens have no
// hover toolbar). Delete is emitted like any other action: the app's own
// delete confirmation (requestDeleteMessage) asks.
export default {
    name: 'MessageActionsMenu',
    props: {
        // [{key, title, icon, disabled?}]
        actions: { type: Array, required: true },
    },
    emits: ['action'],
    data() {
        return { open: false };
    },
    methods: {
        pick(action, event) {
            this.open = false;
            // let the menu finish closing: it hands focus back to the "⋮",
            // which would end an edit the action starts
            setTimeout(() => this.$emit('action', action.key, event), 0);
        },
    },
};
</script>
