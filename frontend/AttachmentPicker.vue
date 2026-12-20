<script setup>
import { computed, nextTick, ref, shallowRef } from "vue";
import { droppedAttachments, encodeImages, encodeResource, individualFile, selectedFolders, selectedImages } from "./attachments.js";

const props = defineProps({
  inputId: { type: String, required: true },
  resource: Boolean,
  busy: Boolean,
});
const imageFormats = ".png,.jpg,.jpeg,.webp,.gif";
const resourceFormats = ".pdf,.docx,.pptx,.xlsx,.zip,.txt,.md,.csv,.py,.c,.cpp,.h,.java,.json," + imageFormats;
const folderSupported = "webkitdirectory" in document.createElement("input");
const fileInput = ref(null);
const fileButton = ref(null);
const folderInput = ref(null);
const parentButton = ref(null);
const choicesHeading = ref(null);
const selectionList = ref(null);
const selections = shallowRef([]);
const candidates = shallowRef([]);
const checked = ref([]);
const feedback = ref("");
const readingDrop = ref(false);
const controlsDisabled = computed(() => props.busy || readingDrop.value);
let fromParent = false;
let nextKey = 0;

function append(items) {
  selections.value = [...selections.value, ...items.map((item) => ({ ...item, key: ++nextKey }))];
  feedback.value = "";
}

function onFiles(event) {
  const { files } = event.target;
  if (files.length) append([...files].map(individualFile));
  event.target.value = "";
}

function pickFolder(parent) {
  fromParent = parent;
  folderInput.value.click();
}

async function onFolders(event) {
  const { files } = event.target;
  const items = selectedFolders(files, fromParent);
  event.target.value = "";
  if (!items.length) {
    feedback.value = fromParent ? "未找到包含文件的子文件夹。" : "文件夹中没有可上传的文件。";
    return;
  }
  if (fromParent) {
    candidates.value = items;
    checked.value = [];
    feedback.value = "";
    await nextTick();
    choicesHeading.value?.focus();
  } else {
    append(items);
  }
}

async function closeChoices(add) {
  if (add) {
    const selected = new Set(checked.value);
    append(candidates.value.filter(({ name }) => selected.has(name)));
  }
  candidates.value = [];
  checked.value = [];
  await nextTick();
  parentButton.value?.focus();
}

async function removeItem(index) {
  selections.value = selections.value.filter((_, position) => index !== position);
  feedback.value = "";
  await nextTick();
  const buttons = selectionList.value?.querySelectorAll("button");
  (buttons?.[index] || buttons?.[index - 1] || fileButton.value)?.focus();
}

function allowDrop(event) {
  if (!props.resource || !event.dataTransfer.types.includes("Files")) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = controlsDisabled.value ? "none" : "copy";
}

async function onDrop(event) {
  if (!props.resource || !event.dataTransfer.types.includes("Files")) return;
  event.preventDefault();
  if (controlsDisabled.value) return;
  readingDrop.value = true;
  feedback.value = "";
  try {
    const items = await droppedAttachments(event.dataTransfer);
    if (items.length) append(items);
    else feedback.value = "未找到可上传的文件。";
  } catch {
    feedback.value = "无法读取拖入的文件或文件夹，请重新选择。";
  } finally {
    readingDrop.value = false;
  }
}

function prepare() {
  if (readingDrop.value) throw new Error("文件夹仍在读取，请稍后提交。");
  if (candidates.value.length && checked.value.length) throw new Error("请先加入已勾选的文件夹。");
  return props.resource ? encodeResource(selections.value) : encodeImages(selections.value);
}

function clear() {
  selections.value = [];
  candidates.value = [];
  checked.value = [];
  feedback.value = "";
}

defineExpose({ prepare, clear, previewImages: () => selectedImages(selections.value) });
</script>

<template>
  <fieldset class="attachment-picker" @dragover="allowDrop" @drop="onDrop" :aria-describedby="inputId + '-note'">
    <legend>{{ resource ? "文件与文件夹" : "图片（可选）" }}</legend>
    <div class="attachment-picker-actions">
      <button ref="fileButton" :id="inputId + '-choose'" type="button" class="button button-outline"
        :disabled="controlsDisabled" @click="fileInput.click()">{{ resource ? "选择文件" : "选择图片" }}</button>
      <input :id="inputId" ref="fileInput" :name="inputId === 'site-content-image' ? 'image' : 'attachment'"
        type="file" :accept="resource ? resourceFormats : imageFormats" multiple hidden
        :disabled="controlsDisabled" @change="onFiles">
      <template v-if="resource && folderSupported">
        <button id="resource-pick-folder" type="button" class="button button-outline"
          :disabled="controlsDisabled" @click="pickFolder(false)">选择文件夹</button>
        <button id="resource-pick-parent" ref="parentButton" type="button" class="button button-outline"
          :disabled="controlsDisabled" aria-controls="resource-folder-choices" :aria-expanded="!!candidates.length"
          @click="pickFolder(true)">从父文件夹多选</button>
        <input id="resource-folder" ref="folderInput" name="folder" type="file" webkitdirectory multiple hidden
          :disabled="controlsDisabled" @change="onFolders">
      </template>
    </div>
    <p :id="inputId + '-note'" class="field-note">
      {{ resource ? "可混合选择或拖入多个文件和文件夹，打包后最大 8 MB。空文件夹可先压缩为 ZIP。"
        : "每张最大 4 MB，同批合计最大 8 MB。" }}
    </p>
    <div v-if="resource" id="resource-folder-choices" v-show="candidates.length" class="attachment-choices">
      <p ref="choicesHeading" tabindex="-1">勾选要加入的子文件夹</p>
      <label v-for="item in candidates" :key="item.name" class="folder-choice">
        <input v-model="checked" type="checkbox" :value="item.name" :disabled="controlsDisabled" data-folder-choice>
        <span>{{ item.name }}（{{ item.files.length }} 个文件）</span>
      </label>
      <div class="attachment-picker-actions">
        <button id="resource-add-folders" type="button" class="button button-outline"
          :disabled="controlsDisabled || !checked.length" @click="closeChoices(true)">加入勾选的文件夹</button>
        <button type="button" class="button button-outline" :disabled="controlsDisabled"
          @click="closeChoices(false)">取消</button>
      </div>
    </div>
    <p class="field-note" role="status" :data-selection-count="selections.length">
      {{ readingDrop ? "正在读取拖入的文件夹…" : selections.length ? `已选择 ${selections.length} 项` : "未选择附件" }}
    </p>
    <p v-if="feedback" class="form-status is-error" role="status">{{ feedback }}</p>
    <ul v-if="selections.length" ref="selectionList" class="attachment-selection">
      <li v-for="(item, index) in selections" :key="item.key" data-selected-attachment>
        <span>{{ item.name }}<small v-if="item.directory" class="field-note">（{{ item.files.length }} 个文件）</small></span>
        <button type="button" class="button button-outline" :disabled="controlsDisabled"
          :aria-label="'移除 ' + item.name" @click="removeItem(index)">移除</button>
      </li>
    </ul>
  </fieldset>
</template>
