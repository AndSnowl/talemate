<template>
  <v-bottom-navigation
    :model-value="activeKey"
    grow
    density="comfortable"
    data-testid="bottom-nav"
    class="mobile-bottom-nav"
  >
    <v-btn
      v-for="item in items"
      :key="item.key"
      :value="item.key"
      :disabled="item.disabled"
      :data-testid="`bottom-nav-${item.key}`"
      @click="$emit('select', item.key)"
    >
      <v-badge :model-value="!!item.badge" dot color="warning" :offset-x="-2" :offset-y="-2">
        <v-icon>{{ item.icon }}</v-icon>
      </v-badge>
      <span>{{ item.label }}</span>
    </v-btn>
  </v-bottom-navigation>
</template>

<script>
// Phone-only main navigation. `items` come from mobile.bottomNavItems (an item
// may carry a `badge` flag); `activeKey` is the key of the current screen.
export default {
  name: 'MobileBottomNav',
  props: {
    items: { type: Array, required: true },
    activeKey: { type: String, default: null },
  },
  emits: ['select'],
}
</script>

<style scoped>
.mobile-bottom-nav :deep(.v-btn) {
  min-width: 0;
}
</style>
