<script setup>
import { onMounted, onUnmounted, ref } from "vue";
import { api } from "../api-client.js";
import { statusMessage } from "../community-ui.js";
import AttachmentPicker from "./AttachmentPicker.vue";

const props = defineProps({
  form: { type: HTMLFormElement, required: true },
  kind: { type: String, required: true },
  refresh: { type: Function, required: true },
});
const isResource = props.kind === "resource";
const prefix = isResource ? "resource" : "post";
const categories = isResource ? ["课程资料", "算法训练", "项目参考", "其他资料"]
  : ["学习交流", "竞赛经验", "项目实践", "协会日常"];
const picker = ref(null);
const status = ref(null);
const submitting = ref(false);
const submitLabel = isResource ? "分享资料" : "发布帖子";

async function publish(event) {
  event.preventDefault();
  if (submitting.value) return;
  submitting.value = true;
  statusMessage(status.value, "");
  const { category, title, body } = props.form.elements;
  const value = { kind: props.kind, category: category.value, title: title.value, body: body.value };
  try {
    value[isResource ? "attachment" : "attachments"] = await picker.value.prepare();
    await api("/api/entries", value);
    props.form.reset();
    picker.value.clear();
    statusMessage(status.value, isResource ? "资料已分享。" : "帖子已发布。");
    await props.refresh();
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
  <h3>{{ isResource ? "分享资料" : "发布图文" }}</h3>
  <label :for="prefix + '-category'">分类</label>
  <select :id="prefix + '-category'" name="category" required>
    <option value="">请选择</option>
    <option v-for="category in categories" :key="category">{{ category }}</option>
  </select>
  <label :for="prefix + '-title'">{{ isResource ? "资料名称" : "标题" }}</label>
  <input :id="prefix + '-title'" name="title" maxlength="80" required>
  <label :for="prefix + '-body'">
    {{ isResource ? "说明" : "正文" }} <span v-if="isResource" class="field-note">可选</span>
  </label>
  <textarea :id="prefix + '-body'" name="body" :rows="isResource ? 4 : 5" maxlength="4000"></textarea>

  <AttachmentPicker ref="picker" :input-id="prefix + '-file'" :resource="isResource" :busy="submitting" />

  <p ref="status" class="form-status" role="status" hidden></p>
  <button class="button button-primary" type="submit" :disabled="submitting">
    {{ submitting ? (isResource ? "分享中…" : "发布中…") : submitLabel }}
  </button>
</template>
