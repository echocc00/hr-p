<!--
  案件列表 —— 案件分页 + 展开某案件的简历列表 + 逐份简历「开始诊断」

  语义要点：
  - 诊断幂等键是 (case_id, resume_id, rubric_version)，所以「开始诊断」必须针对
    **某一份简历**，不能只对着案件（裁决 H）。
  - 简历尚未解析出文本时后端会 400，页面给出可读提示，不直接抛原始错误串。
-->
<template>
  <div class="p-4 flex flex-col gap-4">
    <header class="flex items-start justify-between gap-2 flex-wrap">
      <h1 class="text-sm font-medium">案件列表</h1>
      <div class="flex gap-2">
        <button
          type="button"
          class="px-3 py-1 rounded border border-(--default-border) text-xs"
          @click="showCreate = !showCreate"
        >
          {{ showCreate ? "收起新建案件" : "新建案件" }}
        </button>
        <button
          type="button"
          class="px-3 py-1 rounded border border-(--default-border) text-xs"
          :disabled="loading"
          @click="loadCases"
        >
          刷新
        </button>
      </div>
    </header>

    <!-- 新建案件 -->
    <section
      v-if="showCreate"
      class="p-4 rounded-lg bg-(--default-box-color) border border-(--default-border)"
      data-testid="case-create-panel"
    >
      <h2 class="text-sm font-medium mb-2">新建案件</h2>
      <form class="flex gap-3 items-end flex-wrap" @submit.prevent="submitCreate">
        <label class="flex flex-col gap-1 text-xs">
          <span>候选人姓名</span>
          <input
            v-model="createForm.name"
            type="text"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            placeholder="必填"
          />
        </label>
        <label class="flex flex-col gap-1 text-xs">
          <span>目标岗位</span>
          <input
            v-model="createForm.job_title"
            type="text"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
          />
        </label>
        <label class="flex flex-col gap-1 text-xs">
          <span>目标公司</span>
          <input
            v-model="createForm.job_company"
            type="text"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
          />
        </label>
        <label class="flex flex-col gap-1 text-xs grow">
          <span>岗位 JD</span>
          <textarea
            v-model="createForm.jd_text"
            rows="2"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
          />
        </label>
        <button
          type="submit"
          class="px-3 py-1 rounded text-xs bg-primary text-white disabled:opacity-50"
          :disabled="submitting"
        >
          提交
        </button>
      </form>
    </section>

    <!-- 搜索 -->
    <section class="p-4 rounded-lg bg-(--default-box-color) border border-(--default-border)">
      <form class="flex gap-3 items-end flex-wrap" @submit.prevent="searchCases">
        <label class="flex flex-col gap-1 text-xs">
          <span>候选人姓名</span>
          <input
            v-model="searchForm.name"
            type="text"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            placeholder="模糊匹配"
          />
        </label>
        <label class="flex flex-col gap-1 text-xs">
          <span>目标岗位</span>
          <input
            v-model="searchForm.job_title"
            type="text"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
          />
        </label>
        <button type="submit" class="px-3 py-1 rounded text-xs bg-primary text-white">查询</button>
        <button
          type="button"
          class="px-3 py-1 rounded border border-(--default-border) text-xs"
          @click="resetSearch"
        >
          重置
        </button>
      </form>
    </section>

    <p v-if="errorMsg" class="text-xs text-danger" role="alert" data-testid="case-error">
      {{ errorMsg }}
    </p>

    <!-- 待办下钻筛选（来自工作台待办卡）：只显示这批档案 -->
    <p
      v-if="drilldownIds.length"
      class="text-xs text-g-700 flex items-center gap-2"
      data-testid="case-drilldown-hint"
    >
      <span>仅显示待办筛选出的 {{ drilldownIds.length }} 个档案</span>
      <button
        type="button"
        class="px-2 py-1 rounded border border-(--default-border)"
        data-testid="case-drilldown-clear"
        @click="clearDrilldown"
      >
        清除筛选
      </button>
    </p>

    <!-- 案件列表 -->
    <section class="p-4 rounded-lg bg-(--default-box-color) border border-(--default-border)">
      <table class="w-full text-xs" data-testid="case-table">
        <thead>
          <tr class="text-left text-g-600">
            <th class="py-1">候选人姓名</th>
            <th class="py-1">目标岗位</th>
            <th class="py-1">目标公司</th>
            <th class="py-1">阶段</th>
            <th class="py-1">沟通轮次</th>
            <th class="py-1">创建时间</th>
            <th class="py-1">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in cases" :key="row.id" class="border-t border-(--default-border)">
            <td class="py-1">{{ row.name }}</td>
            <td class="py-1">{{ row.job_title || "—" }}</td>
            <td class="py-1">{{ row.job_company || "—" }}</td>
            <td class="py-1">{{ stageText(row.stage) }}</td>
            <td class="py-1" data-testid="case-round-count">{{ row.round_count ?? 0 }} 轮</td>
            <td class="py-1">{{ row.created_time || "—" }}</td>
            <td class="py-1">
              <div class="flex gap-2 items-center">
                <button
                  type="button"
                  class="px-2 py-1 rounded border border-(--default-border)"
                  :disabled="row.id === undefined"
                  data-testid="case-detail-entry"
                  @click="openDetail(row)"
                >
                  详情
                </button>
                <button
                  type="button"
                  class="px-2 py-1 rounded border border-(--default-border)"
                  @click="toggleResumes(row)"
                >
                  {{ expandedCaseId === row.id ? "收起简历" : "简历" }}
                </button>
                <button
                  type="button"
                  class="px-2 py-1 rounded border border-(--default-border)"
                  @click="openUpload(row)"
                >
                  上传简历
                </button>
                <!--
                  阶段流转：**只展示后端给的合法去向**（allowed_next_stages），
                  前端不再用 `(stage + 1) % 6` 猜下一步 —— 猜法在「已流失」这种终态上
                  会发出必然被拒的请求（5→0）。无合法去向时整个控件不渲染。
                -->
                <select
                  v-if="row.allowed_next_stages?.length"
                  class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
                  data-testid="case-stage-select"
                  @change="advanceStage(row, $event)"
                >
                  <option value="">流转阶段…</option>
                  <option v-for="target in row.allowed_next_stages" :key="target" :value="target">
                    {{ stageText(target) }}
                  </option>
                </select>
              </div>
            </td>
          </tr>
          <tr v-if="!cases.length">
            <td colspan="6" class="py-3 text-g-600">暂无案件</td>
          </tr>
        </tbody>
      </table>

      <div class="flex gap-2 items-center mt-3 text-xs">
        <button
          type="button"
          class="px-2 py-1 rounded border border-(--default-border)"
          :disabled="pageNo <= 1"
          @click="goPage(pageNo - 1)"
        >
          上一页
        </button>
        <span>第 {{ pageNo }} / {{ totalPages }} 页（共 {{ total }} 条）</span>
        <button
          type="button"
          class="px-2 py-1 rounded border border-(--default-border)"
          :disabled="pageNo >= totalPages"
          @click="goPage(pageNo + 1)"
        >
          下一页
        </button>
      </div>
    </section>

    <!-- 上传简历 -->
    <section
      v-if="uploadTarget"
      class="p-4 rounded-lg bg-(--default-box-color) border border-(--default-border)"
      data-testid="resume-upload-panel"
    >
      <h2 class="text-sm font-medium mb-2">上传简历 —— {{ uploadTarget.name }}</h2>
      <form class="flex gap-3 items-end flex-wrap" @submit.prevent="submitUpload">
        <input ref="fileInput" type="file" accept=".pdf,.doc,.docx,.txt" />
        <button
          type="submit"
          class="px-3 py-1 rounded text-xs bg-primary text-white disabled:opacity-50"
          :disabled="uploading"
        >
          上传
        </button>
      </form>
    </section>

    <!-- 某案件的简历列表 -->
    <section
      v-if="expandedCaseId"
      class="p-4 rounded-lg bg-(--default-box-color) border border-(--default-border)"
      data-testid="resume-panel"
    >
      <h2 class="text-sm font-medium mb-2">简历列表</h2>
      <table class="w-full text-xs">
        <thead>
          <tr class="text-left text-g-600">
            <th class="py-1">文件名</th>
            <th class="py-1">解析状态</th>
            <th class="py-1">上传时间</th>
            <th class="py-1">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in resumes" :key="item.id" class="border-t border-(--default-border)">
            <td class="py-1">{{ item.file_name }}</td>
            <td class="py-1">{{ resumeStatusText(item.status) }}</td>
            <td class="py-1">{{ item.created_time || "—" }}</td>
            <td class="py-1">
              <button
                type="button"
                class="px-2 py-1 rounded text-xs bg-primary text-white disabled:opacity-50"
                :disabled="runningResumeId === item.id"
                data-testid="run-diagnosis"
                @click="runDiagnosis(item)"
              >
                开始诊断
              </button>
            </td>
          </tr>
          <tr v-if="!resumes.length">
            <td colspan="4" class="py-3 text-g-600">该案件还没有简历</td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>

<script setup lang="ts">
import { ElMessage } from "element-plus";

import CaseAPI, { type CaseTable } from "@/api/module_coach/case";
import DiagnosisAPI from "@/api/module_coach/diagnosis";
import ResumeAPI, { type ResumeTable } from "@/api/module_coach/resume";

/** 案件阶段（与后端 coach_case.stage 注释一致） */
const STAGE_TEXT: string[] = ["待筛", "待沟通", "辅导中", "已面试", "已成交", "已流失"];

/** 简历解析状态（与后端 coach_resume.status 注释一致） */
const RESUME_STATUS_TEXT: string[] = ["待解析", "已解析", "解析失败"];

const router = useRouter();
const route = useRoute();

/**
 * 待办下钻带来的案件 id 集合（工作台待办卡 → 本页）
 *
 * id 由**后端**给出（哪些档案算待办是后端口径），前端只负责传下去。
 */
const drilldownIds = computed<number[]>(() => {
  const raw = route.query.ids;
  const value = Array.isArray(raw) ? raw[0] : raw;
  if (!value) return [];
  return String(value)
    .split(",")
    .map((item) => Number(item.trim()))
    .filter((item) => Number.isFinite(item) && item > 0);
});

const cases = ref<CaseTable[]>([]);
const total = ref(0);
const pageNo = ref(1);
const pageSize = 10;
const loading = ref(false);
const submitting = ref(false);
const uploading = ref(false);
const errorMsg = ref("");

const showCreate = ref(false);
const createForm = reactive<{
  name: string;
  job_title: string;
  job_company: string;
  jd_text: string;
}>({
  name: "",
  job_title: "",
  job_company: "",
  jd_text: "",
});

const searchForm = reactive<{ name: string; job_title: string }>({
  name: "",
  job_title: "",
});

const expandedCaseId = ref<number | null>(null);
const resumes = ref<ResumeTable[]>([]);
const runningResumeId = ref<number | null>(null);

const uploadTarget = ref<CaseTable | null>(null);
const fileInput = ref<HTMLInputElement | null>(null);

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize)));

function stageText(stage?: number): string {
  return STAGE_TEXT[stage ?? 0] ?? "未知";
}

function resumeStatusText(status?: number): string {
  return RESUME_STATUS_TEXT[status ?? 0] ?? "未知";
}

/** 把后端错误转成页面可读文案（不要直接把原始错误串甩给用户） */
function readableError(err: unknown, fallback: string): string {
  const raw = err instanceof Error ? err.message : String(err ?? "");
  if (raw.includes("尚未解析出文本")) {
    return "该简历尚未解析出文本，无法开始诊断；请确认文件内容可被解析后重新上传。";
  }
  return raw || fallback;
}

async function loadCases(): Promise<void> {
  loading.value = true;
  errorMsg.value = "";
  try {
    const res = await CaseAPI.listCase({
      page_no: pageNo.value,
      page_size: pageSize,
      name: searchForm.name || undefined,
      job_title: searchForm.job_title || undefined,
      ids: drilldownIds.value.length ? drilldownIds.value : undefined,
    });
    const page = res.data.data;
    cases.value = page.items ?? [];
    total.value = page.total ?? 0;
  } catch (err) {
    errorMsg.value = readableError(err, "案件列表加载失败");
  } finally {
    loading.value = false;
  }
}

function searchCases(): void {
  pageNo.value = 1;
  void loadCases();
}

function resetSearch(): void {
  searchForm.name = "";
  searchForm.job_title = "";
  pageNo.value = 1;
  void loadCases();
}

/** 清除待办下钻筛选（回到全量列表） */
function clearDrilldown(): void {
  void router.replace({ path: "/coach/case" });
  pageNo.value = 1;
  void loadCases();
}

function goPage(next: number): void {
  if (next < 1 || next > totalPages.value) return;
  pageNo.value = next;
  void loadCases();
}

async function submitCreate(): Promise<void> {
  if (!createForm.name.trim()) {
    errorMsg.value = "候选人姓名不能为空";
    return;
  }
  submitting.value = true;
  errorMsg.value = "";
  try {
    await CaseAPI.createCase({
      name: createForm.name.trim(),
      job_title: createForm.job_title.trim() || undefined,
      job_company: createForm.job_company.trim() || undefined,
      jd_text: createForm.jd_text.trim() || undefined,
    });
    ElMessage.success("案件已创建");
    createForm.name = "";
    createForm.job_title = "";
    createForm.job_company = "";
    createForm.jd_text = "";
    showCreate.value = false;
    pageNo.value = 1;
    await loadCases();
  } catch (err) {
    errorMsg.value = readableError(err, "案件创建失败");
  } finally {
    submitting.value = false;
  }
}

/** 打开案件详情页（路由由后端菜单驱动：/coach + detail = /coach/detail） */
function openDetail(row: CaseTable): void {
  if (row.id === undefined) return;
  void router.push({ path: "/coach/detail", query: { id: String(row.id) } });
}

/** 阶段流转：只允许后端给的合法去向 */
async function advanceStage(row: CaseTable, event: Event): Promise<void> {
  const select = event.target as HTMLSelectElement;
  const raw = select.value;
  const target = Number(raw);
  if (row.id === undefined || !raw || !Number.isFinite(target)) return;
  // 复位：同一个目标不重复提交（浏览器不刷新，select 保持原值）
  select.value = "";
  try {
    const res = await CaseAPI.updateCaseStage(row.id, { stage: target });
    row.stage = res.data.data.stage ?? target;
    row.allowed_next_stages = res.data.data.allowed_next_stages ?? [];
    ElMessage.success(`案件阶段已流转到「${stageText(row.stage)}」`);
  } catch (err) {
    errorMsg.value = readableError(err, "阶段流转失败");
  }
}

async function toggleResumes(row: CaseTable): Promise<void> {
  if (expandedCaseId.value === row.id) {
    expandedCaseId.value = null;
    resumes.value = [];
    return;
  }
  expandedCaseId.value = row.id ?? null;
  await loadResumes();
}

async function loadResumes(): Promise<void> {
  if (expandedCaseId.value === null) return;
  try {
    const res = await ResumeAPI.listResume({
      page_no: 1,
      page_size: 100,
      case_id: expandedCaseId.value,
    });
    resumes.value = res.data.data.items ?? [];
  } catch (err) {
    errorMsg.value = readableError(err, "简历列表加载失败");
  }
}

function openUpload(row: CaseTable): void {
  uploadTarget.value = row;
}

async function submitUpload(): Promise<void> {
  const target = uploadTarget.value;
  const file = fileInput.value?.files?.[0];
  if (!target?.id) {
    errorMsg.value = "请先选择要上传简历的案件";
    return;
  }
  if (!file) {
    errorMsg.value = "请选择要上传的简历文件";
    return;
  }
  uploading.value = true;
  errorMsg.value = "";
  try {
    const form = new FormData();
    form.append("file", file);
    form.append("case_id", String(target.id));
    await ResumeAPI.uploadResume(form);
    ElMessage.success("简历已上传");
    uploadTarget.value = null;
    if (fileInput.value) fileInput.value.value = "";
    await loadResumes();
  } catch (err) {
    errorMsg.value = readableError(err, "简历上传失败");
  } finally {
    uploading.value = false;
  }
}

async function runDiagnosis(item: ResumeTable): Promise<void> {
  const caseId = expandedCaseId.value;
  if (caseId === null || item.id === undefined) return;
  runningResumeId.value = item.id;
  errorMsg.value = "";
  try {
    const res = await DiagnosisAPI.runDiagnosis({ case_id: caseId, resume_id: item.id });
    const report = res.data.data;
    ElMessage.success("诊断完成");
    await router.push({ path: "/coach/diagnosis", query: { id: String(report.id) } });
  } catch (err) {
    errorMsg.value = readableError(err, "诊断启动失败");
  } finally {
    runningResumeId.value = null;
  }
}

onMounted(() => {
  void loadCases();
});
</script>
