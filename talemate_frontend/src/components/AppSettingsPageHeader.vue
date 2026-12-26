<template>
    <!-- phone: title row only, the description opens from an info icon -->
    <div v-if="phone" class="settings-page-header-phone">
        <div class="d-flex align-center">
            <v-icon v-if="icon" class="mr-2" size="small" color="primary">{{ icon }}</v-icon>
            <span class="text-title-medium">{{ title }}</span>
            <v-spacer></v-spacer>
            <v-btn v-if="$slots.default" icon="mdi-information-outline" size="small" variant="text"
                :color="showDescription ? 'primary' : undefined" aria-label="About this page"
                data-testid="settings-page-info" @click="showDescription = !showDescription"></v-btn>
        </div>
        <div v-if="showDescription" class="text-medium-emphasis text-body-small mb-2" data-testid="settings-page-description">
            <slot></slot>
        </div>
    </div>
    <v-alert v-else variant="text" :icon="icon" density="compact">
        <v-alert-title>{{ title }}</v-alert-title>
        <div class="text-medium-emphasis">
            <slot></slot>
        </div>
    </v-alert>
    <v-divider :class="phone ? 'mb-0' : 'mb-2'"></v-divider>
</template>

<script>
export default {
    name: 'AppSettingsPageHeader',
    props: {
        title: String,
        icon: String,
    },
    data() {
        return { showDescription: false };
    },
    computed: {
        phone() {
            return !!this.$vuetify.display.smAndDown;
        },
    },
}
</script>
