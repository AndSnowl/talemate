<template>
  <v-bottom-sheet :model-value="modelValue" @update:model-value="$emit('update:modelValue', $event)">
    <v-card data-testid="more-sheet" class="mobile-more-sheet">
      <v-list density="comfortable">
        <v-list-subheader>Screens</v-list-subheader>
        <v-list-item
          v-for="tab in tabs"
          :key="tab.value"
          :prepend-icon="tab.icon"
          :title="tab.title"
          :data-testid="`more-tab-${tab.value}`"
          @click="onTab(tab.value)"
        >
          <template v-if="tab.alert" v-slot:append>
            <v-icon size="small" :color="tab.alertColor || 'warning'">{{ tab.alertIcon || 'mdi-alert' }}</v-icon>
          </template>
        </v-list-item>
        <v-divider class="my-1"></v-divider>
        <v-list-subheader>Tools</v-list-subheader>
        <v-list-item
          v-for="tool in tools"
          :key="tool.key"
          :prepend-icon="tool.icon"
          :title="tool.title"
          :base-color="tool.color"
          :data-testid="`more-tool-${tool.key}`"
          @click="onTool(tool.key)"
        ></v-list-item>
      </v-list>
    </v-card>
  </v-bottom-sheet>
</template>

<script>
// Everything the bottom bar has no button for. `tabs` are screens
// ({value, title, icon, alert?, alertColor?, alertIcon?}); `tools` open a
// drawer, dialog or menu ({key, title, icon, color?}).
export default {
  name: 'MobileMoreSheet',
  props: {
    modelValue: { type: Boolean, default: false },
    tabs: { type: Array, default: () => [] },
    tools: { type: Array, default: () => [] },
  },
  emits: ['update:modelValue', 'tab', 'tool'],
  methods: {
    onTab(value) {
      this.$emit('update:modelValue', false);
      this.$emit('tab', value);
    },
    onTool(key) {
      this.$emit('update:modelValue', false);
      this.$emit('tool', key);
    },
  },
}
</script>

<style scoped>
.mobile-more-sheet {
  max-height: 80dvh;
  overflow-y: auto;
}
</style>
