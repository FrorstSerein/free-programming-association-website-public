<script setup>
import { nextTick, onMounted, onUnmounted, ref } from "vue";
import { api } from "../api-client.js";
import { statusMessage } from "../community-ui.js";
import { postCategories, resourceCategories } from "./categories.js";
import AttachmentPicker from "./AttachmentPicker.vue";

const props = defineProps({
  form: { type: HTMLFormElement, required: true },
  kind: { type: String, required: true },
});
const emit = defineEmits(["published"]);
const close = () => props.form.closest("dialog").close();
const isResource = props.kind === "resource";
const prefix = isResource ? "resource" : "post";
const categories = isResource ? resourceCategories : postCategories;
const picker = ref(null);
const status = ref(null);
const submitting = ref(false);
const submitLabel = isResource ? "分享资料" : "发布帖子";
const preview = ref(null);
const previewArea = ref(null);

// Preview local files without uploading them or changing the site's image policy.
async function togglePreview() {
  if (preview.value) {
    preview.value = null;
    return;
  }
  if (!props.form.reportValidity()) return;
  const { category, title, body } = props.form.elements;
  try {
    const photos = picker.value.previewImages();
    if (!photos.length && !body.value.trim()) throw new Error("请填写正文或添加一张图片。");
    statusMessage(status.value, "");
    preview.value = { category: category.value, title: title.value, body: body.value };
    await nextTick();
    const area = previewArea.value;
    area.focus();
    for (const { file } of photos) {
      if (!area.isConnected) break;
      const bitmap = await createImageBitmap(file);
      const scale = Math.min(1, 880 / bitmap.width, 1100 / bitmap.height);
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(bitmap.width * scale));
      canvas.height = Math.max(1, Math.round(bitmap.height * scale));
      canvas.setAttribute("aria-label", file.name);
      canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
      bitmap.close();
      area.append(canvas);
    }
  } catch (error) {
    statusMessage(status.value, preview.value ? "图片无法预览，请返回编辑检查文件。" : error.message, true);
  }
}

async function publish(event) {
  event.preventDefault();
  if (submitting.value) return;
  submitting.value = true;
  statusMessage(status.value, "");
  const { category, title, body } = props.form.elements;
  const value = { kind: props.kind, category: category.value, title: title.value, body: body.value };
  try {
    value[isResource ? "attachment" : "attachments"] = await picker.value.prepare();
    const result = await api("/api/entries", value);
    preview.value = null;
    props.form.reset();
    picker.value.clear();
    emit("published", result, value.category);
  } catch (error) {
    statusMessage(status.value, error.message, true);
  } finally {
    submitting.value = false;
  }
}

onMounted(() => props.form.addEventListener("submit", publish));
onUnmounted(() => props.form.removeEventListener("submit", publish));
</script>

<template>
  <div class="drawer-heading">
    <h3>{{ isResource ? "分享资料" : preview ? "帖子预览" : "发布图文" }}</h3>
    <button class="member-close" type="button" aria-label="收起编辑器" @click="close">×</button>
  </div>
  <div v-show="!preview" class="drawer-fields">
    <label :for="prefix + '-category'">分类</label>
    <select :id="prefix + '-category'" name="category" required :disabled="submitting">
      <option value="">请选择</option>
      <option v-for="category in categories" :key="category">{{ category }}</option>
    </select>
    <label :for="prefix + '-title'">{{ isResource ? "资料名称" : "标题" }}</label>
    <input :id="prefix + '-title'" name="title" maxlength="80" required :disabled="submitting"
      :placeholder="isResource ? '写下资料名称' : '给帖子起个标题'">
    <label :for="prefix + '-body'">
      {{ isResource ? "说明" : "正文" }} <span v-if="isResource" class="field-note">可选</span>
    </label>
    <textarea :id="prefix + '-body'" name="body" :rows="isResource ? 4 : 7" maxlength="4000" :disabled="submitting"
      :placeholder="isResource ? '介绍资料内容和使用方法' : '写下你的思路、做法或遇到的问题'"></textarea>
    <AttachmentPicker ref="picker" :input-id="prefix + '-file'" :resource="isResource" :busy="submitting" />
  </div>
  <article v-if="preview" ref="previewArea" class="drawer-fields post-preview" tabindex="-1">
    <small>{{ preview.category }}</small>
    <h3>{{ preview.title }}</h3>
    <p>{{ preview.body }}</p>
  </article>
  <div class="drawer-footer">
    <p ref="status" class="form-status" role="status" hidden></p>
    <button class="button button-outline" type="button" @click="close">收起</button>
    <button v-if="!isResource" class="button button-outline" type="button" :disabled="submitting" @click="togglePreview">
      {{ preview ? "返回编辑" : "预览" }}
    </button>
    <button class="button button-primary" type="submit" :disabled="submitting">
      {{ submitting ? (isResource ? "分享中…" : "发布中…") : submitLabel }}
    </button>
    <small>收起后可继续编辑，刷新或离开页面会清空草稿。</small>
  </div>
</template>
