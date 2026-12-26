<template>
    <!-- v-dialog that fills the screen on a phone and is a plain v-dialog elsewhere -->
    <v-dialog
        :model-value="modelValue"
        :max-width="phone ? undefined : maxWidth"
        :scrollable="scrollable"
        :persistent="persistent"
        :fullscreen="phone"
        v-bind="dialogAttrs()"
        @update:model-value="$emit('update:modelValue', $event)">
        <template v-for="(_, name) in $slots" #[name]="slotProps">
            <slot :name="name" v-bind="slotProps || {}" :phone="phone"></slot>
        </template>
    </v-dialog>
</template>

<script>
export default {
    name: 'ResponsiveDialog',
    inheritAttrs: false,
    props: {
        modelValue: { type: Boolean, default: false },
        maxWidth: { type: [String, Number], default: undefined },
        scrollable: { type: Boolean, default: false },
        persistent: { type: Boolean, default: false },
    },
    emits: ['update:modelValue'],
    computed: {
        phone() {
            return !!this.$vuetify.display.smAndDown;
        },
    },
    methods: {
        // a fullscreen dialog fills the screen: fixed widths would win over it.
        // A method, not a computed: $attrs is not reactive, so this is read at render time.
        dialogAttrs() {
            if (!this.phone) {
                return this.$attrs;
            }
            const { width, maxWidth, 'max-width': maxWidthKebab, ...rest } = this.$attrs;
            return rest;
        },
    },
}
</script>
