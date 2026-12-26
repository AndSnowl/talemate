<template>
  <!-- touch: Enter is a newline while editing, so Save is a button
       (mousedown.prevent keeps the editor focused: blur cancels the edit) -->
  <div v-if="editing && touch" class="message-toolbar-touch message-toolbar-touch--editing" @click.stop>
    <v-btn class="mr-2" color="success" variant="tonal" min-height="40" prepend-icon="mdi-content-save" data-testid="edit-save" @mousedown.prevent @click="$emit('save')">Save</v-btn>
    <v-btn color="cancel" variant="text" min-height="40" prepend-icon="mdi-cancel" data-testid="edit-cancel" @mousedown.prevent @click="$emit('cancel')">Cancel</v-btn>
  </div>

  <!-- editing indicator -->
  <v-chip size="x-small" label color="highlight1" variant="tonal" v-else-if="editing">
    <v-icon class="mr-1">mdi-pencil</v-icon>
    Editing - Press `enter` to submit. Click anywhere to cancel.
  </v-chip>

  <!-- touch: the same actions behind one always-visible menu -->
  <div v-else-if="touch" class="message-toolbar-touch" @click.stop>
    <MessageActionsMenu :actions="menuActions" @action="onMenuAction" />
  </div>

  <template v-else>
    <!-- edit hint -->
    <v-chip size="x-small" color="mutedheader" variant="text" class="mr-1">
      <v-icon>mdi-pencil</v-icon>
      {{ uxLocked || appBusy ? 'Editing locked' : 'Double-click to edit.' }}
    </v-chip>

    <!-- create pin -->
    <v-chip v-if="showPin" size="x-small" class="ml-2" label color="success" variant="tonal" @click="createPin(messageId)" :disabled="uxLocked || appBusy">
      <v-icon class="mr-1">mdi-pin</v-icon>
      Create Pin
    </v-chip>

    <!-- revision -->
    <v-chip v-if="showRevision && editorRevisionsEnabled && isLastMessage" size="x-small" class="ml-2" label color="dirty" variant="tonal" @click="reviseMessage(messageId)" :disabled="uxLocked || appBusy">
      <v-icon class="mr-1">mdi-typewriter</v-icon>
      {{ revisionLabel }}
    </v-chip>

    <!-- fork scene -->
    <v-tooltip v-if="showFork" :text="forkHint" location="top">
      <template #activator="{ props }">
        <span v-bind="props" class="ml-2">
          <v-chip size="x-small" label :color="forkable ? 'highlight1' : 'muted'" variant="tonal" @click="forkSceneInitiate(messageId)" :disabled="!forkable || uxLocked || appBusy">
            <v-icon class="mr-1">mdi-source-fork</v-icon>
            {{ canCopyUnsaved ? 'Copy from here' : 'Fork' }}
          </v-chip>
        </span>
      </template>
    </v-tooltip>

    <!-- type-specific actions (e.g. Continue) -->
    <slot name="extra-actions" />

    <!-- illustration asset menu -->
    <v-chip v-if="showIllustrationMenu" size="x-small" class="ml-2" label color="primary" variant="tonal" @click="$emit('open-illustration-menu', $event)" :disabled="uxLocked || appBusy">
      <v-icon class="mr-1">mdi-image-frame</v-icon>
      Illustration
    </v-chip>

    <!-- visualize -->
    <v-chip v-if="showVisualize" size="x-small" class="ml-2" label color="primary" variant="tonal" @click="visualizeMessage(messageId)" :disabled="uxLocked || appBusy || visualizeBusy">
      <v-icon class="mr-1">mdi-image-plus</v-icon>
      Visualize
      <v-progress-circular v-if="visualizeBusy" class="ml-2" size="14" indeterminate="disable-shrink" color="primary"></v-progress-circular>
    </v-chip>

    <!-- generate tts -->
    <v-chip v-if="showTts && ttsAvailable" size="x-small" class="ml-2" label color="secondary" variant="tonal" @click="generateTTS(messageId)" :disabled="uxLocked || appBusy || ttsBusy">
      <v-icon class="mr-1">mdi-account-voice</v-icon>
      TTS
      <v-progress-circular v-if="ttsBusy" class="ml-2" size="14" indeterminate="disable-shrink" color="secondary"></v-progress-circular>
    </v-chip>

    <!-- memories the memory pass gave this reply -->
    <v-tooltip v-if="memoryPass" :text="memoryPassTooltip" location="top">
      <template #activator="{ props }">
        <v-chip v-bind="props" size="x-small" class="ml-2" label color="primary" variant="tonal" data-testid="memory-pass-chip" @click="$emit('open-memory-pass')">
          <v-icon class="mr-1">mdi-head-lightbulb-outline</v-icon>
          Memories
          <span class="ml-1 text-medium-emphasis">{{ memoryPass.kept.length }}</span>
        </v-chip>
      </template>
    </v-tooltip>

    <!-- insert time passage -->
    <v-chip v-if="showTimePassage" size="x-small" class="ml-2" label color="time" variant="tonal" @click="insertTimePassage(messageId)" :disabled="uxLocked || appBusy">
      <v-icon class="mr-1">mdi-clock-plus-outline</v-icon>
      Time Passage
    </v-chip>
  </template>
</template>

<script>
import { memoryPassChipTooltip } from '@/utils/memoryPass';
import { isTouch } from '@/mobile.js';
import MessageActionsMenu from './MessageActionsMenu.vue';

// Short chip labels for the editor agent's revision methods. Values mirror
// `revision_method` choices in src/talemate/agents/editor/revision.py.
const REVISION_METHOD_LABELS = {
  dedupe: 'Dedupe',
  unslop: 'Unslop',
  rewrite: 'Targeted Rewrite',
};

// Shared hover toolbar for scene message components (CharacterMessage,
// NarratorMessage, ContextInvestigationMessage, ...). Action handlers are
// pulled from the provide/inject tree exposed by SceneMessages.vue, so the
// only wiring a consumer needs is state props + which actions to show.
export default {
  name: 'MessageToolbar',
  // Renders a fragment (multiple sibling chips) — consumers must wrap it
  // (e.g. in a <v-sheet>); inheritAttrs is off so stray attrs don't warn.
  inheritAttrs: false,
  components: { MessageActionsMenu },
  props: {
    // id passed to the action handlers
    messageId: {
      type: [String, Number],
      required: true,
    },
    editing: {
      type: Boolean,
      default: false,
    },
    uxLocked: {
      type: Boolean,
      default: false,
    },
    appBusy: {
      type: Boolean,
      default: false,
    },
    isLastMessage: {
      type: Boolean,
      default: false,
    },
    editorRevisionsEnabled: {
      type: Boolean,
      default: false,
    },
    // editor agent revision method: 'dedupe' | 'unslop' | 'rewrite'
    editorRevisionMethod: {
      type: String,
      default: null,
    },
    ttsAvailable: {
      type: Boolean,
      default: false,
    },
    ttsBusy: {
      type: Boolean,
      default: false,
    },
    rev: {
      type: Number,
      default: null,
    },
    canCopyUnsaved: Boolean,
    immutableSave: Boolean,
    sceneRev: {
      type: Number,
      default: 0,
    },
    // action toggles
    showPin: {
      type: Boolean,
      default: true,
    },
    showRevision: {
      type: Boolean,
      default: true,
    },
    showFork: {
      type: Boolean,
      default: true,
    },
    showTts: {
      type: Boolean,
      default: true,
    },
    showTimePassage: {
      type: Boolean,
      default: true,
    },
    showVisualize: {
      type: Boolean,
      default: false,
    },
    visualizeBusy: {
      type: Boolean,
      default: false,
    },
    // the memory pass result of the active version; null shows no chip
    memoryPass: {
      type: Object,
      default: null,
    },
    memoryPassCharacter: {
      type: String,
      default: '',
    },
    // offer the illustration asset menu (used when the message's image is
    // the active scene backdrop, where no inline image is rendered to click on)
    showIllustrationMenu: {
      type: Boolean,
      default: false,
    },
    // touch menu only: the consumer's own actions (what it puts in the
    // extra-actions slot), [{key, title, icon, disabled?}]; picked ones come
    // back as `extra-action`
    extraActions: {
      type: Array,
      default: () => [],
    },
    // touch menu only: offer Edit (the consumer starts the edit on `edit`)
    // and Delete (`delete`)
    canEdit: {
      type: Boolean,
      default: true,
    },
  },
  emits: ['open-illustration-menu', 'open-memory-pass', 'extra-action', 'edit', 'delete', 'save', 'cancel'],
  data() {
    return { touch: isTouch() };
  },
  inject: [
    'createPin',
    'reviseMessage',
    'forkSceneInitiate',
    'generateTTS',
    'insertTimePassage',
    'visualizeMessage',
  ],
  computed: {
    // what the chips above offer, as menu rows, then Edit and Delete
    menuActions() {
      const locked = this.uxLocked || this.appBusy;
      const actions = [];
      if (this.showPin) {
        actions.push({ key: 'pin', title: 'Create Pin', icon: 'mdi-pin', disabled: locked });
      }
      if (this.showRevision && this.editorRevisionsEnabled && this.isLastMessage) {
        actions.push({ key: 'revise', title: this.revisionLabel, icon: 'mdi-typewriter', disabled: locked });
      }
      if (this.showFork) {
        actions.push({
          key: 'fork',
          title: this.canCopyUnsaved ? 'Copy from here' : 'Fork',
          icon: 'mdi-source-fork',
          disabled: !this.forkable || locked,
        });
      }
      actions.push(...this.extraActions);
      if (this.showIllustrationMenu) {
        actions.push({ key: 'illustration', title: 'Illustration', icon: 'mdi-image-frame', disabled: locked });
      }
      if (this.showVisualize) {
        actions.push({ key: 'visualize', title: 'Visualize', icon: 'mdi-image-plus', disabled: locked || this.visualizeBusy });
      }
      if (this.showTts && this.ttsAvailable) {
        actions.push({ key: 'tts', title: 'TTS', icon: 'mdi-account-voice', disabled: locked || this.ttsBusy });
      }
      if (this.memoryPass) {
        actions.push({ key: 'memories', title: `Memories (${this.memoryPass.kept.length})`, icon: 'mdi-head-lightbulb-outline' });
      }
      if (this.showTimePassage) {
        actions.push({ key: 'time-passage', title: 'Time Passage', icon: 'mdi-clock-plus-outline', disabled: locked });
      }
      if (this.canEdit) {
        actions.push({ key: 'edit', title: 'Edit', icon: 'mdi-pencil', disabled: locked });
      }
      actions.push({ key: 'delete', title: 'Delete', icon: 'mdi-delete', disabled: this.uxLocked });
      return actions;
    },
    forkable() {
      return this.canCopyUnsaved || (Number.isInteger(this.rev) && this.rev >= 0 && this.rev <= this.sceneRev);
    },
    forkHint() {
      if (this.canCopyUnsaved) return 'Copy the scene through this message, using current world state and character details';
      if (this.forkable) return 'Open this saved state in Scene revisions';
      return this.immutableSave ? 'Save As first to fork from this message' : 'Save the scene to fork from this message';
    },
    revisionLabel() {
      return REVISION_METHOD_LABELS[this.editorRevisionMethod] || 'Revise';
    },
    memoryPassTooltip() {
      return memoryPassChipTooltip(this.memoryPass, this.memoryPassCharacter);
    },
  },
  methods: {
    onMenuAction(key, event) {
      const id = this.messageId;
      switch (key) {
        case 'pin': return this.createPin(id);
        case 'revise': return this.reviseMessage(id);
        case 'fork': return this.forkSceneInitiate(id);
        case 'illustration': return this.$emit('open-illustration-menu', event);
        case 'visualize': return this.visualizeMessage(id);
        case 'tts': return this.generateTTS(id);
        case 'memories': return this.$emit('open-memory-pass');
        case 'time-passage': return this.insertTimePassage(id);
        case 'edit': return this.$emit('edit');
        case 'delete': return this.$emit('delete');
        default: return this.$emit('extra-action', key);
      }
    },
  },
}
</script>

<style scoped>
.message-toolbar-touch {
  display: flex;
  justify-content: flex-end;
}
</style>
