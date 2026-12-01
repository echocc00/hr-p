<!--
  诊断工作台 —— 逐条审核诊断漏洞 + 查看本案件的审核反馈记录

  语义要点：
  - 详情用查询参数 `?id=` 承载（菜单表表达不了路径参数，裁决 B）。
  - 漏洞清单来自诊断报告，AI 的每条判断都带证据与出处。
  - 猎头自己写下的原话只能通过 `GET /coach/feedback/list` 读到（案件维度，
    只返回当前用户可见案件的反馈）—— 候选页的 suggestion 是系统派生的修订说明，
    不是猎头的理由（裁决 P）。
-->
<template>
  <div class="p-4 flex flex-col gap-4">
    <header class="flex items-start justify-between gap-2 flex-wrap">
      <div>
        <h1 class="text-sm font-medium">诊断工作台</h1>
        <p v-if="report" class="mt-1 text-xs text-g-600" data-testid="report-summary">
          {{ sceneText(report.scene) }} · 方法论版本 v{{ report.rubric_version ?? "—" }} · 模型 {{ report.model_name || "未知" }} ·
          得分 {{ report.overall_score ?? "—" }} · 采纳率 {{ adoptRate }}
        </p>
      </div>
      <button
        type="button"
        class="px-3 py-1 rounded border border-(--default-border) text-xs"
        :disabled="loading"
        @click="loadReport"
      >
        刷新
      </button>
    </header>

    <p v-if="errorMsg" class="text-xs text-danger" role="alert" data-testid="diagnosis-error">
      {{ errorMsg }}
    </p>
    <p v-if="loading" class="text-xs text-g-600">正在加载诊断报告…</p>
    <p v-if="!reportId" class="text-xs text-g-600" data-testid="diagnosis-no-id">
      缺少诊断报告 ID：请从案件列表页选择一份简历点「开始诊断」。
    </p>

    <p v-if="!loading && reportId && !findings.length" class="text-xs text-g-600">
      该报告没有待审核的漏洞
    </p>

    <ul v-if="findings.length" class="flex flex-col gap-3">
      <li
        v-for="finding in findings"
        :key="finding.id"
        class="p-4 rounded-lg bg-(--default-box-color) border border-(--default-border) flex flex-col gap-2"
        data-testid="finding-card"
      >
        <div class="flex gap-3 items-center flex-wrap">
          <span class="text-sm font-medium" data-testid="finding-dimension">
            {{ finding.dimension_name || finding.dimension_key }}
          </span>
          <span class="text-xs text-g-600">严重度 {{ severityText(finding.severity) }}</span>
          <span class="text-xs text-g-600">审核状态 {{ adoptStateText(finding.adopt_state) }}</span>
        </div>

        <blockquote class="text-xs border-l-2 border-(--default-border) pl-2">
          「{{ finding.evidence }}」
        </blockquote>

        <p class="text-xs">修改建议：{{ finding.suggestion }}</p>

        <div class="text-xs flex gap-2 items-start flex-wrap">
          <span class="text-g-600 line-through">{{ finding.before_text || "（无）" }}</span>
          <span>→</span>
          <span>{{ finding.after_text || "（无）" }}</span>
        </div>

        <p class="text-xs text-g-600">方法论出处：{{ finding.source_ref }}</p>

        <div class="flex gap-2 items-center flex-wrap">
          <input
            v-model="finding.adopt_note"
            type="text"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent text-xs grow"
            placeholder="审核理由（不采纳 / 改写时必填）"
            data-testid="finding-note"
          />
          <button
            type="button"
            class="px-2 py-1 rounded text-xs border border-(--default-border)"
            data-testid="finding-adopt"
            :disabled="submittingId === finding.id"
            @click="submitAdopt(finding, 1)"
          >
            采纳
          </button>
          <button
            type="button"
            class="px-2 py-1 rounded text-xs border border-(--default-border)"
            data-testid="finding-reject"
            :disabled="submittingId === finding.id"
            @click="submitAdopt(finding, 2)"
          >
            不采纳
          </button>
          <button
            type="button"
            class="px-2 py-1 rounded text-xs border border-(--default-border)"
            data-testid="finding-rewrite"
            :disabled="submittingId === finding.id"
            @click="submitAdopt(finding, 3)"
          >
            改写
          </button>
        </div>
      </li>
    </ul>

    <!-- 审核反馈记录：猎头自己写下的原话在这里 -->
    <section
      v-if="feedbacks.length || feedbackNotice"
      class="p-4 rounded-lg bg-(--default-box-color) border border-(--default-border)"
      data-testid="feedback-panel"
    >
      <h2 class="text-sm font-medium">本案件的审核反馈记录</h2>
      <p v-if="feedbackNotice" class="mt-2 text-xs text-g-600" data-testid="feedback-notice">
        {{ feedbackNotice }}
      </p>
      <ul class="mt-2 flex flex-col gap-2">
        <li v-for="item in feedbacks" :key="item.id" class="text-xs">
          <span>{{ decisionText(item.decision) }}</span>
          <span v-if="item.rubric_dim"> · {{ item.rubric_dim }}</span>
          <span v-if="item.reason"> · {{ item.reason }}</span>
        </li>
      </ul>
    </section>
  </div>
</template>

<script setup lang="ts">
import { ElMessage } from "element-plus";

import CandidateAPI, { type FeedbackTable } from "@/api/module_coach/candidate";
import DiagnosisAPI, { type FindingTable } from "@/api/module_coach/diagnosis";

/** 审核状态：0 未审 1 采纳 2 不采纳 3 改写 */
const ADOPT_STATE_TEXT: string[] = ["未审", "采纳", "不采纳", "改写"];

/** 反馈决策：1 采纳 2 不采纳 3 改写 */
const DECISION_TEXT: string[] = ["", "采纳", "不采纳", "改写"];

/** 严重度：1 轻微 2 一般 3 严重 */
const SEVERITY_TEXT: string[] = ["", "轻微", "一般", "严重"];

/** 页面内的漏洞模型：adopt_note 收成字符串，方便直接 v-model */
interface WorkbenchFinding {
  id: number;
  dimension_key: string;
  /** 方法论维度中文名（后端按报告那一版解析，缺名时回落成 key） */
  dimension_name: string;
  severity: number;
  evidence: string;
  suggestion: string;
  before_text: string;
  after_text: string;
  source_ref: string;
  adopt_state: number;
  adopt_note: string;
}

/** 页面内的反馈模型 */
interface WorkbenchFeedback {
  id: number;
  decision: number;
  reason: string;
  rubric_dim: string;
}

const route = useRoute();

/**
 * **本页自己的路由 path**（组件创建那一刻的）。
 *
 * `?id=` 是「页面承载自己的实体 id」的通用约定 —— 本页是**报告 id**，
 * 案件详情页是**案件 id**。KeepAlive 的缓存键是叶子 path（query 变化不新建实例）→
 * 跳去别的页面时本页的实例还在缓存里，`route.query.id` 却变成了**别人的 id**。
 */
const workbenchPath = route.path;

const report = ref<{
  id?: number;
  case_id?: number;
  scene?: string;
  resume_id?: number;
  rubric_version?: number;
  model_name?: string;
  overall_score?: number | null;
} | null>(null);
const findings = ref<WorkbenchFinding[]>([]);
const feedbacks = ref<WorkbenchFeedback[]>([]);
/** 反馈区块的中性提示（无权限等）—— 不占用页面级红色横幅 */
const feedbackNotice = ref("");
const loading = ref(false);
const submittingId = ref<number | null>(null);
const errorMsg = ref("");

/**
 * 当前报告的 id。
 *
 * **只在「诊断工作台」这条路由上才有值** —— 别的页面也用 `?id=` 承载自己的实体 id
 * （案件详情是案件 id）→ 跳走时这里是 null，本页不会拿别人的 id 去查报告。
 */
const reportId = computed(() => {
  if (route.path !== workbenchPath) return null;
  const raw = route.query.id;
  const value = Array.isArray(raw) ? raw[0] : raw;
  const parsed = Number(value);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
});

const adoptedCount = computed(() => findings.value.filter((item) => item.adopt_state === 1).length);

const adoptRate = computed(() => {
  if (!findings.value.length) return "—";
  return `${adoptedCount.value}/${findings.value.length}`;
});

function severityText(severity: number): string {
  return SEVERITY_TEXT[severity] ?? "未知";
}

/**
 * 诊断场景的中文名。
 *
 * **为什么必须写出来**：简历诊断与聊天记录诊断**进的是同一个页面**，
 * 不标场景的话，顾问打开一份 call 报告还以为在看简历诊断（漏洞卡长得一样）。
 * 老报告没有 scene 字段 → 按 resume 回落（与后端 schema 的默认值一致）。
 */
function sceneText(scene?: string): string {
  if (scene === "call") return "聊天记录诊断";
  return "简历诊断";
}

function adoptStateText(state: number): string {
  return ADOPT_STATE_TEXT[state] ?? "未知";
}

function decisionText(decision: number): string {
  return DECISION_TEXT[decision] ?? "未知";
}

function readableError(err: unknown, fallback: string): string {
  const raw = err instanceof Error ? err.message : String(err ?? "");
  return raw || fallback;
}

/**
 * 判断是不是「无权限」（403）。
 *
 * `utils/http` 的响应拦截器在 403 分支里抛 `new HttpError(msg, ApiStatus.forbidden)`
 * → `code === 403`；这里同时兜住裸 axios 错误的 `response.status`。
 */
function isForbiddenError(err: unknown): boolean {
  if (!err || typeof err !== "object") return false;
  const e = err as { code?: unknown; response?: { status?: unknown } };
  return e.code === 403 || e.response?.status === 403;
}

function normalizeFinding(raw: FindingTable): WorkbenchFinding {
  return {
    id: raw.id ?? 0,
    dimension_key: raw.dimension_key ?? "",
    dimension_name: raw.dimension_name ?? "",
    severity: raw.severity ?? 1,
    evidence: raw.evidence ?? "",
    suggestion: raw.suggestion ?? "",
    before_text: raw.before_text ?? "",
    after_text: raw.after_text ?? "",
    source_ref: raw.source_ref ?? "",
    adopt_state: raw.adopt_state ?? 0,
    adopt_note: raw.adopt_note ?? "",
  };
}

function normalizeFeedback(raw: FeedbackTable): WorkbenchFeedback {
  return {
    id: raw.id ?? 0,
    decision: raw.decision ?? 0,
    reason: raw.reason ?? "",
    rubric_dim: raw.rubric_dim ?? "",
  };
}

async function loadReport(): Promise<void> {
  const id = reportId.value;
  if (id === null) return;
  loading.value = true;
  errorMsg.value = "";
  try {
    const res = await DiagnosisAPI.detailDiagnosis(id);
    const data = res.data.data;
    report.value = {
      id: data.id,
      case_id: data.case_id,
      scene: data.scene,
      resume_id: data.resume_id,
      rubric_version: data.rubric_version,
      model_name: data.model_name,
      overall_score: data.overall_score,
    };
    findings.value = (data.findings ?? []).map(normalizeFinding);
  } catch (err) {
    errorMsg.value = readableError(err, "诊断报告加载失败");
  } finally {
    loading.value = false;
  }
  await loadFeedbacks();
}

/** 拉本案件的审核反馈（含猎头原话）—— 只调自己的接口，不做跨用户假设 */
async function loadFeedbacks(): Promise<void> {
  const caseId = report.value?.case_id;
  if (caseId === undefined) return;
  try {
    const res = await CandidateAPI.listFeedback({ case_id: caseId });
    feedbacks.value = (res.data.data ?? []).map(normalizeFeedback);
    feedbackNotice.value = "";
  } catch (err) {
    // **403 不弹页面级红色横幅**（A18）：反馈列表是诊断页的**附属区块**，
    // 读不到它不该让整页看起来「坏了」——主作业面（报告 + 逐条审核）照常可用。
    // 与「档案页不被录音列表拖垮」同一口径：可选能力失败不连坐主作业面。
    // 但要**如实**说明这一块读不到（不能装作「没有反馈」——那会让顾问
    // 以为自己写过的原话丢了）。
    if (isForbiddenError(err)) {
      feedbacks.value = [];
      feedbackNotice.value = "当前账号没有查看本案件审核反馈记录的权限";
      return;
    }
    feedbackNotice.value = "";
    errorMsg.value = readableError(err, "反馈记录加载失败");
  }
}

async function submitAdopt(finding: WorkbenchFinding, adoptState: number): Promise<void> {
  const note = finding.adopt_note.trim();
  if (adoptState !== 1 && !note) {
    errorMsg.value = "不采纳或改写时必须填写审核理由";
    return;
  }
  submittingId.value = finding.id;
  errorMsg.value = "";
  try {
    const res = await DiagnosisAPI.patchFinding(finding.id, {
      adopt_state: adoptState,
      adopt_note: note || null,
    });
    const updated = res.data.data;
    finding.adopt_state = updated.adopt_state ?? adoptState;
    finding.adopt_note = updated.adopt_note ?? note;
    ElMessage.success("审核状态已更新");
    await loadFeedbacks();
  } catch (err) {
    errorMsg.value = readableError(err, "审核失败，请稍后重试");
  } finally {
    submittingId.value = null;
  }
}

onMounted(() => {
  void loadReport();
});

/**
 * 报告 ID 变了就**重新加载**。
 *
 * **为什么不能只靠 `onMounted`**：KeepAlive 的缓存键是叶子 path（query 变化不新建实例）→
 * 从一份报告换到另一份报告（案件列表 → 诊断 → 回列表 → 诊断，或浏览器前进/后退）时，
 * 组件**不会重新挂载** → 页面停在**上一份报告**上，而 URL 写的是新的 →
 * **顾问以为在看新报告，实际看的是旧的**。
 *
 * **null 不加载**：null = 当前路由已经不是本页了，那时的 `?id=` 是**别的实体 id**。
 */
watch(
  () => reportId.value,
  (next) => {
    if (next === null) return;
    void loadReport();
  },
);
</script>
