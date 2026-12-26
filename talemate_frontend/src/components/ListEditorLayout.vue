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
                <!-- what the desktop list shows per row: status dot, subtitle, markers -->
                <template #item="{ props, item: row }">
                    <v-list-item v-bind="props" :title="rawOf(row).title" :subtitle="rawOf(row).subtitle">
                        <template v-if="hasStatus(rawOf(row))" #prepend>
                            <ItemStatus :item="rawOf(row)" />
                        </template>
                        <template v-if="hasMarks(rawOf(row))" #append>
                            <ItemMarks :item="rawOf(row)" />
                        </template>
                    </v-list-item>
                </template>
                <template #selection="{ item: sel }">
                    <div class="d-flex align-center list-select-selection" style="min-width: 0; width: 100%" data-testid="list-select-selection">
                        <ItemStatus v-if="hasStatus(rawOf(sel))" :item="rawOf(sel)" class="mr-2" />
                        <span class="text-truncate flex-shrink-0" style="max-width: 70%">{{ rawOf(sel).title }}</span>
                        <ItemMarks v-if="hasMarks(rawOf(sel))" :item="rawOf(sel)" class="ml-1" />
                        <span v-if="rawOf(sel).subtitle" class="text-muted text-body-small text-truncate ml-2" style="min-width: 0">{{ rawOf(sel).subtitle }}</span>
                    </div>
                </template>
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
import { h } from 'vue';
import { VChip, VIcon, VProgressCircular } from 'vuetify/components';

// item fields beyond value/title (all optional): subtitle, color (status dot),
// busy (spinner instead of the dot), icon, marks [{icon, color, text}],
// chips [{text, color}]
const ItemStatus = {
    props: { item: Object },
    render() {
        const item = this.item;
        if (item.busy) {
            return h(VProgressCircular, { indeterminate: 'disable-shrink', color: item.busyColor || 'primary', size: 14, width: 2, class: 'mr-2', 'data-testid': 'item-status' });
        }
        if (item.color) {
            return h(VIcon, { icon: 'mdi-checkbox-blank-circle', color: item.color, size: 14, class: 'mr-2', 'data-testid': 'item-status' });
        }
        return h(VIcon, { icon: item.icon, size: 'small', class: 'mr-2' });
    },
};
const ItemMarks = {
    props: { item: Object },
    render() {
        return h('span', { class: 'd-inline-flex align-center' }, [
            ...(this.item.marks || []).map((mark) => h(VIcon, { icon: mark.icon, color: mark.color, size: 14, class: 'ml-1', title: mark.text })),
            ...(this.item.chips || []).map((chip) => h(VChip, { size: 'x-small', label: true, variant: 'text', color: chip.color, class: 'ml-1', 'data-testid': 'item-chip' }, () => chip.text)),
        ]);
    },
};

export default {
    name: 'ListEditorLayout',
    components: { ItemStatus, ItemMarks },
    props: {
        items: { type: Array, default: () => [] },
        modelValue: { type: [String, Number], default: null },
        label: { type: String, default: 'Select' },
        disabled: { type: Boolean, default: false },
        listCols: { type: Number, default: 4 },
    },
    emits: ['update:modelValue'],
    methods: {
        // the item slot hands over the internal item (raw inside), the selection
        // slot the raw item itself; a value outside the items still renders
        rawOf(entry) {
            const raw = entry && typeof entry === 'object' && 'raw' in entry ? entry.raw : entry;
            return raw && typeof raw === 'object' ? raw : { title: String(raw ?? '') };
        },
        hasMarks(item) {
            return !!(item.marks?.length || item.chips?.length);
        },
        hasStatus(item) {
            return !!(item.busy || item.color || item.icon);
        },
    },
    computed: {
        phone() {
            return !!this.$vuetify.display.smAndDown;
        },
    },
}
</script>
