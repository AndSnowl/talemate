<template>
    <v-row>
        <v-col cols="12" md="3">
            <v-tabs color="secondary" :direction="$vuetify.display.smAndDown ? 'horizontal' : 'vertical'" v-model="tab" show-arrows>
                <v-tab value="cover" class="text-body-small" prepend-icon="mdi-image-frame">
                    {{ $vuetify.display.smAndDown ? 'Cover' : 'Cover Image' }}
                </v-tab>
                <v-tab value="avatar" class="text-body-small" prepend-icon="mdi-account-circle">
                    Portrait
                </v-tab>
                <v-tab value="rules" class="text-body-small" prepend-icon="mdi-format-list-bulleted-type">
                    Rules
                </v-tab>
                <v-tab value="finalizers" class="text-body-small" prepend-icon="mdi-auto-fix">
                    {{ $vuetify.display.smAndDown ? 'Finalizers' : 'Prompt Finalization' }}
                </v-tab>
            </v-tabs>
        </v-col>
        <v-col cols="12" md="9">
            <WorldStateManagerCharacterVisualsCover 
                v-if="tab === 'cover'"
                ref="cover"
                :character="character"
                :scene="scene"
                :visual-agent-ready="visualAgentReady"
                :image-edit-available="imageEditAvailable"
                :image-create-available="imageCreateAvailable"
                @require-scene-save="$emit('require-scene-save')"
            />
            <WorldStateManagerCharacterVisualsAvatar 
                v-else-if="tab === 'avatar'"
                ref="avatar"
                :character="character"
                :scene="scene"
                :visual-agent-ready="visualAgentReady"
                :image-edit-available="imageEditAvailable"
                :image-create-available="imageCreateAvailable"
                @require-scene-save="$emit('require-scene-save')"
            />
            <WorldStateManagerCharacterVisualsRules
                v-else-if="tab === 'rules'"
                ref="rules"
                :character="character"
                :scene="scene"
            />
            <WorldStateManagerCharacterVisualsFinalizers
                v-else-if="tab === 'finalizers'"
                ref="finalizers"
                :character="character"
                :scene="scene"
                :agent-status="agentStatus"
                @require-scene-save="$emit('require-scene-save')"
            />
        </v-col>
    </v-row>
</template>

<script>
import WorldStateManagerCharacterVisualsCover from './WorldStateManagerCharacterVisualsCover.vue';
import WorldStateManagerCharacterVisualsAvatar from './WorldStateManagerCharacterVisualsAvatar.vue';
import WorldStateManagerCharacterVisualsRules from './WorldStateManagerCharacterVisualsRules.vue';
import WorldStateManagerCharacterVisualsFinalizers from './WorldStateManagerCharacterVisualsFinalizers.vue';

export default {
    name: 'WorldStateManagerCharacterVisuals',
    components: {
        WorldStateManagerCharacterVisualsCover,
        WorldStateManagerCharacterVisualsAvatar,
        WorldStateManagerCharacterVisualsRules,
        WorldStateManagerCharacterVisualsFinalizers,
    },
    data() {
        return {
            tab: 'cover',
        }
    },
    props: {
        character: Object,
        scene: Object,
        agentStatus: Object,
        visualAgentReady: Boolean,
        imageEditAvailable: Boolean,
        imageCreateAvailable: Boolean,
    },
    emits: [
        'require-scene-save',
    ],
}
</script>
