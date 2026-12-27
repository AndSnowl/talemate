<template>
    <!-- touch only: stands in for holding Ctrl/Cmd (or Alt) while clicking -->
    <v-btn
        v-if="touch"
        class="touch-variant-btn"
        data-testid="touch-variant"
        :aria-label="label"
        :title="label"
        :disabled="disabled"
        :color="color"
        icon
        variant="text"
        @click.stop.prevent="$emit('activate')"
    >
        <v-icon>{{ icon }}</v-icon>
    </v-btn>
</template>

<script>
import { isTouch } from '@/mobile.js';

export default {
    name: 'TouchVariantButton',
    props: {
        label: { type: String, required: true },
        icon: { type: String, default: 'mdi-text-box-edit-outline' },
        color: { type: String, default: undefined },
        disabled: Boolean,
    },
    emits: ['activate'],
    data() {
        return { touch: isTouch() };
    },
}
</script>
