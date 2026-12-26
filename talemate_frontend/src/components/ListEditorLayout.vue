<template>
    <!-- master / detail: a list column beside the editor; on a phone the list
         becomes a select above the editor -->
    <v-row>
        <v-col cols="12" :md="listCols">
            <slot name="before"></slot>
            <v-select
                v-if="phone"
                data-testid="list-select"
                :items="items"
                :model-value="modelValue"
                :label="label"
                :disabled="disabled"
                density="compact"
                hide-details="auto"
                class="mb-2"
                @update:model-value="$emit('update:modelValue', $event)">
            </v-select>
            <slot v-else name="list"></slot>
            <slot name="after"></slot>
        </v-col>
        <v-col cols="12" :md="12 - listCols">
            <slot name="editor"></slot>
        </v-col>
    </v-row>
</template>

<script>
export default {
    name: 'ListEditorLayout',
    props: {
        items: { type: Array, default: () => [] },
        modelValue: { type: [String, Number], default: null },
        label: { type: String, default: 'Select' },
        disabled: { type: Boolean, default: false },
        listCols: { type: Number, default: 4 },
    },
    emits: ['update:modelValue'],
    computed: {
        phone() {
            return !!this.$vuetify.display.smAndDown;
        },
    },
}
</script>
