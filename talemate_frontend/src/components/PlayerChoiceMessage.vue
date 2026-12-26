<template>
    <v-alert color="muted" variant="text" :class="{ 'choice-alert--phone': $vuetify.display.xs }">
        <template v-slot:close>
            <MessageCloseButton label="Dismiss these suggestions" @click="cancel" />
        </template>
        <v-card-title class="text-body-large choice-heading">
            The
            <span class="text-director text-secondary"><v-icon size="small">mdi-bullhorn</v-icon> Director</span> 
            suggests some actions for <span class="text-primary">{{ character }}</span>
        </v-card-title>

        <div class="d-flex flex-wrap ga-1 mb-1">
            <v-btn variant="text" :size="actionSize" :min-height="actionMinHeight" color="secondary" prepend-icon="mdi-refresh" @click="regenerate" :disabled="busy">Regenerate</v-btn>
            <v-btn variant="text" :size="actionSize" :min-height="actionMinHeight" color="primary" prepend-icon="mdi-cogs" @click="settings" :disabled="busy">Settings</v-btn>
        </div>

        <p v-if="busy">
            <v-progress-linear color="primary" height="2" indeterminate></v-progress-linear>
        </p>

        <v-list density="compact" :disabled="busy">
            <v-list-item class="choice-item" v-for="(choice, index) in choices" :key="index" @click="selectChoice(index)">
                <v-list-item-title class="choice-title">
                    {{ choice }}
                </v-list-item-title>
            </v-list-item>
            <v-list-item class="choice-item" @click="cancel" prepend-icon="mdi-cancel">
                <v-list-item-title>Cancel</v-list-item-title>
            </v-list-item>
        </v-list>
    </v-alert>


</template>

<script>
import MessageCloseButton from './MessageCloseButton.vue';

export default {
    name: 'PlayerChoiceMessage',
    components: {
        MessageCloseButton,
    },
    props: {
        choices: Array,
        character: String,
        uxLocked: Boolean,
        isLastMessage: Boolean,
    },
    data() {
        return {
            busy: false,
        }
    },
    computed: {
        // >= 40 px tall touch targets on phones
        actionSize() {
            return this.$vuetify.display.smAndDown ? 'default' : 'small';
        },
        actionMinHeight() {
            return this.$vuetify.display.smAndDown ? 40 : undefined;
        },
    },
    watch: {
        choices() {
            this.busy = false;
        }
    },
    inject: ['getWebsocket', 'registerMessageHandler', 'setWaitingForInput', 'unregisterMessageHandler', 'openAgentSettings'],
    emits: ['close'],
    methods: {
        selectChoice(index) {
            this.$emit('close');
            this.getWebsocket().send(JSON.stringify({
                type: "director",
                action: "select_choice",
                choice: this.choices[index],
                character: this.character,
            }));
        },
        settings() {
            this.openAgentSettings('director', '_generate_choices');
        },
        cancel() {
            this.$emit('close');
        },
        regenerate() {
            this.busy = true;
            this.getWebsocket().send(JSON.stringify({
                type: "director",
                action: "request_dynamic_choices",
                character: this.character,
            }));
        },
    }
}

</script>

<style scoped>
.choice-heading {
    white-space: normal;
    overflow-wrap: anywhere;
    line-height: 1.4;
}

/* the alert's left inset is wasted width on a phone */
.choice-alert--phone {
    padding-inline-start: 0;
}
</style>
