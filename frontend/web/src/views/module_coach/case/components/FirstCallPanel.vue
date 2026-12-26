<script setup lang="ts">
/**
 * 首轮深度沟通面板（案件详情「首轮沟通」页签）
 *
 * 一块面板干完一件事：**给这一通电话准备要点，并在通话中回填判定**。
 *
 * 口径（与后端 firstcall 一致，前端不二次加工）：
 * - 材料由顾问手工录入（不做自动网搜）；生成要点是**新版本快照**，不覆盖旧版；
 * - **AI 只预判、不判定**：20 个点初始恒为「待确认」，命中 / 排除 / 强度 / 原话只能由顾问回填；
 * - 保存判定**只提交有改动的那几个点**（没改的不发，避免把别人的改动手感覆盖掉）；
 * - 事实、切入点、话术全部**原样展示**后端快照内容 —— 页面不解析、不改写、不补写。
 *
 * 响应式纪律：只用 flex-wrap / grid（`grid-cols-1 lg:grid-cols-2`），不写固定像素宽度；
 * 每个 input / select / textarea 都包在 `<label>` 里（可及性）。
 */
import { computed, reactive, ref, watch } from "vue";
import { ElMessage } from "element-plus";

import FirstCallAPI, {
  CREDIBILITY_OPTIONS,
  SOURCE_TYPE_OPTIONS,
  STRENGTH_OPTIONS,
  VERDICT_OPTIONS,
  type FirstCallBrief,
  type FirstCallBriefUpdate,
  type FirstCallMaterial,
  type FirstCallPoint,
  type FirstCallPointUpdate,
} from "@/api/module_coach/firstcall";

const props = defineProps<{
  /** 当前案件 ID（null = 当前不在案件详情路由上，不加载） */
  caseId: number | null;
}>();

const materials = ref<FirstCallMaterial[]>([]);
const briefs = ref<FirstCallBrief[]>([]);
const activeBriefId = ref<number | null>(null);
const loading = ref(false);
const errorMsg = ref("");
const submittingMaterial = ref(false);
const generating = ref(false);
const saving = ref(false);
const deletingId = ref<number | null>(null);

/** 材料录入表单（默认：网搜·个人 / 可信度 中） */
const materialForm = reactive({
  source_type: "web_person",
  title: "",
  url: "",
  credibility: "中",
  content: "",
});

/** 单点判定编辑态 */
interface PointEdit {
  verdict: string;
  strength: string;
  evidence: string;
}

/** 当前要点的 20 点编辑态（key = M1..R10）；与快照值比对得出「本次改动」 */
const edits = reactive<Record<string, PointEdit>>({});
/** 载入时的快照值（用于判断哪些点被改过） */
const snapshot = ref<Record<string, PointEdit>>({});

const activeBrief = computed<FirstCallBrief | null>(
  () => briefs.value.find((item) => item.id === activeBriefId.value) ?? null,
);
const activeBody = computed(() => activeBrief.value?.brief ?? null);

const pointGroups = computed(() => {
  const body = activeBody.value;
  if (!body) return [];
  return [
    { key: "motivations", title: "动力点（10）", testid: "firstcall-motivations", items: body.motivations ?? [] },
    { key: "resistances", title: "阻力点（10）", testid: "firstcall-resistances", items: body.resistances ?? [] },
  ];
});

const allPoints = computed<FirstCallPoint[]>(() => {
  const body = activeBody.value;
  if (!body) return [];
  return [...(body.motivations ?? []), ...(body.resistances ?? [])];
});

/** 把后端错误转成页面可读文案（优先后端口径 msg，其次原始错误串，不吞） */
function readableError(err: unknown, fallback: string): string {
  const respMsg = (err as { response?: { data?: { msg?: unknown } } })?.response?.data?.msg;
  if (typeof respMsg === "string" && respMsg.trim()) return respMsg;
  const raw = err instanceof Error ? err.message : String(err ?? "");
  return raw && raw !== "[object Object]" ? raw : fallback;
}

function sourceTypeLabel(value: string): string {
  return SOURCE_TYPE_OPTIONS.find((item) => item.value === value)?.label ?? value;
}

/** 取某个点的编辑态（正常由 syncEdits 建好；缺失时兜底建一份，保证 v-model 有稳定对象） */
function editFor(key: string): PointEdit {
  const existing = edits[key];
  if (existing) return existing;
  const created: PointEdit = { verdict: "待确认", strength: "", evidence: "" };
  edits[key] = created;
  return created;
}

/** 用当前要点重置 20 点编辑态与比对快照（切换版本 / 刷新后调用） */
function syncEdits(brief: FirstCallBrief | null): void {
  for (const key of Object.keys(edits)) delete edits[key];
  const base: Record<string, PointEdit> = {};
  const body = brief?.brief;
  const points = [...(body?.motivations ?? []), ...(body?.resistances ?? [])];
  for (const point of points) {
    const value: PointEdit = {
      verdict: point.verdict || "待确认",
      strength: point.strength ?? "",
      evidence: point.evidence ?? "",
    };
    edits[point.key] = { ...value };
    base[point.key] = { ...value };
  }
  snapshot.value = base;
}

/** 重新拉材料与要点列表（首屏与刷新共用） */
async function load(): Promise<void> {
  const id = props.caseId;
  if (id === null) {
    materials.value = [];
    briefs.value = [];
    activeBriefId.value = null;
    syncEdits(null);
    return;
  }
  loading.value = true;
  errorMsg.value = "";
  try {
    const [materialRes, briefRes] = await Promise.all([
      FirstCallAPI.listMaterials(id),
      FirstCallAPI.listBriefs(id),
    ]);
    materials.value = materialRes?.data?.data ?? [];
    briefs.value = briefRes?.data?.data ?? [];
    if (!briefs.value.some((item) => item.id === activeBriefId.value)) {
      activeBriefId.value = briefs.value[0]?.id ?? null;
    }
    syncEdits(activeBrief.value);
  } catch (err) {
    errorMsg.value = readableError(err, "首轮沟通加载失败");
  } finally {
    loading.value = false;
  }
}

watch(
  () => props.caseId,
  () => {
    activeBriefId.value = null;
    void load();
  },
  { immediate: true },
);

/** 只刷新材料列表（录 / 删材料后；不动正在编辑的要点判定） */
async function reloadMaterials(): Promise<void> {
  const id = props.caseId;
  if (id === null) return;
  const res = await FirstCallAPI.listMaterials(id);
  materials.value = res?.data?.data ?? [];
}

/** 提交材料表单 */
async function submitMaterial(): Promise<void> {
  const id = props.caseId;
  if (id === null) return;
  if (!materialForm.title.trim() || !materialForm.content.trim()) return;
  submittingMaterial.value = true;
  errorMsg.value = "";
  try {
    await FirstCallAPI.addMaterial({
      case_id: id,
      source_type: materialForm.source_type,
      title: materialForm.title.trim(),
      url: materialForm.url.trim() || null,
      credibility: materialForm.credibility || null,
      content: materialForm.content.trim(),
    });
    ElMessage.success("材料已添加");
    materialForm.title = "";
    materialForm.url = "";
    materialForm.content = "";
    await reloadMaterials();
  } catch (err) {
    errorMsg.value = readableError(err, "添加材料失败");
  } finally {
    submittingMaterial.value = false;
  }
}

/** 删除一条材料（已生成的要点快照不受影响） */
async function removeMaterial(material: FirstCallMaterial): Promise<void> {
  const id = props.caseId;
  if (id === null || material.id === undefined) return;
  deletingId.value = material.id;
  errorMsg.value = "";
  try {
    await FirstCallAPI.deleteMaterial(material.id);
    ElMessage.success("材料已删除");
    await reloadMaterials();
  } catch (err) {
    errorMsg.value = readableError(err, "删除材料失败");
  } finally {
    deletingId.value = null;
  }
}

/** 生成新一版首轮深度沟通要点（不幂等：每次都落新版本快照） */
async function generate(): Promise<void> {
  const id = props.caseId;
  if (id === null) return;
  generating.value = true;
  errorMsg.value = "";
  try {
    const res = await FirstCallAPI.generateBrief(id);
    const created = res?.data?.data;
    ElMessage.success("首轮深度沟通要点已生成");
    const briefRes = await FirstCallAPI.listBriefs(id);
    briefs.value = briefRes?.data?.data ?? [];
    if (created?.id && briefs.value.some((item) => item.id === created.id)) {
      activeBriefId.value = created.id;
    } else if (!briefs.value.some((item) => item.id === activeBriefId.value)) {
      activeBriefId.value = briefs.value[0]?.id ?? null;
    }
    syncEdits(activeBrief.value);
  } catch (err) {
    errorMsg.value = readableError(err, "生成首轮深度沟通要点失败");
  } finally {
    generating.value = false;
  }
}

/** 切换查看某一版要点 */
function selectVersion(brief: FirstCallBrief): void {
  if (brief.id === activeBriefId.value) return;
  activeBriefId.value = brief.id;
  syncEdits(activeBrief.value);
}

/**
 * 保存判定 / 确认定稿。
 *
 * 只把「与载入快照不同」的点放进 `point_updates` —— 没改的点不发，
 * 既避免无意义写库，也让后端的事件与审计只记录真实改动。
 */
async function saveBrief(confirm: boolean): Promise<void> {
  const brief = activeBrief.value;
  if (!brief) return;
  const updates: FirstCallPointUpdate[] = [];
  for (const point of allPoints.value) {
    const edit = edits[point.key];
    const base = snapshot.value[point.key];
    if (!edit || !base) continue;
    if (edit.verdict !== base.verdict || edit.strength !== base.strength || edit.evidence !== base.evidence) {
      updates.push({
        key: point.key,
        verdict: edit.verdict,
        strength: edit.strength,
        evidence: edit.evidence,
      });
    }
  }
  if (!updates.length && !confirm) {
    ElMessage.info("没有需要保存的判定改动");
    return;
  }
  saving.value = true;
  errorMsg.value = "";
  try {
    const body: FirstCallBriefUpdate = { point_updates: updates, confirm };
    await FirstCallAPI.updateBrief(brief.id, body);
    ElMessage.success(confirm ? "已确认定稿" : "判定已保存");
    // 保存成功后以服务端为准刷新列表与判定编辑态
    const id = props.caseId;
    if (id !== null) {
      const briefRes = await FirstCallAPI.listBriefs(id);
      briefs.value = briefRes?.data?.data ?? [];
      if (!briefs.value.some((item) => item.id === activeBriefId.value)) {
        activeBriefId.value = briefs.value[0]?.id ?? null;
      }
      syncEdits(activeBrief.value);
    }
  } catch (err) {
    // 失败时**保留本地编辑**（用户刚填的判定不能丢），只在错误区提示
    errorMsg.value = readableError(err, confirm ? "确认定稿失败" : "保存判定失败");
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <section
    class="p-4 rounded-lg bg-(--default-box-color) border border-(--default-border) flex flex-col gap-4"
    data-testid="firstcall-panel"
  >
    <header class="flex items-center justify-between gap-2 flex-wrap">
      <div>
        <h2 class="text-sm font-medium">首轮深度沟通</h2>
        <p class="text-xs text-g-600 mt-1">
          AI 只给预判，命中 / 排除由你在通话中回填；每次生成是一份新版本快照
        </p>
      </div>
      <button
        type="button"
        class="px-3 py-1 rounded text-xs bg-primary text-white disabled:opacity-50"
        :disabled="loading || generating || caseId === null"
        data-testid="firstcall-generate"
        @click="generate"
      >
        {{ generating ? "生成中…" : "生成首轮深度沟通要点" }}
      </button>
    </header>

    <p v-if="errorMsg" class="text-xs text-danger" role="alert" data-testid="firstcall-error">
      {{ errorMsg }}
    </p>

    <!-- ① 网搜 / 内线材料：顾问手工录入（不做自动网搜） -->
    <div class="flex flex-col gap-2">
      <h3 class="text-xs font-medium">网搜 / 内线材料</h3>
      <form
        class="grid grid-cols-1 lg:grid-cols-2 gap-2"
        data-testid="firstcall-material-form"
        @submit.prevent="submitMaterial"
      >
        <label class="flex flex-col gap-1 text-xs">
          <span>材料类型</span>
          <select
            v-model="materialForm.source_type"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="firstcall-material-source-type"
          >
            <option v-for="opt in SOURCE_TYPE_OPTIONS" :key="opt.value" :value="opt.value">
              {{ opt.label }}
            </option>
          </select>
        </label>
        <label class="flex flex-col gap-1 text-xs">
          <span>标题</span>
          <input
            v-model="materialForm.title"
            type="text"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="firstcall-material-title"
          />
        </label>
        <label class="flex flex-col gap-1 text-xs">
          <span>链接（可选）</span>
          <input
            v-model="materialForm.url"
            type="text"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="firstcall-material-url"
          />
        </label>
        <label class="flex flex-col gap-1 text-xs">
          <span>可信度</span>
          <select
            v-model="materialForm.credibility"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="firstcall-material-credibility"
          >
            <option v-for="item in CREDIBILITY_OPTIONS" :key="item" :value="item">{{ item }}</option>
          </select>
        </label>
        <label class="flex flex-col gap-1 text-xs lg:col-span-2">
          <span>内容</span>
          <textarea
            v-model="materialForm.content"
            rows="3"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="firstcall-material-content"
          />
        </label>
        <div class="lg:col-span-2 flex justify-end">
          <button
            type="submit"
            class="px-3 py-1 rounded text-xs bg-primary text-white disabled:opacity-50"
            :disabled="
              submittingMaterial || !materialForm.title.trim() || !materialForm.content.trim()
            "
            data-testid="firstcall-add-material"
          >
            {{ submittingMaterial ? "添加中…" : "添加材料" }}
          </button>
        </div>
      </form>

      <ul v-if="materials.length" class="flex flex-col gap-2" data-testid="firstcall-material-list">
        <li
          v-for="item in materials"
          :key="item.id"
          class="flex items-start justify-between gap-2 flex-wrap text-xs border-t border-(--default-border) pt-2"
          data-testid="firstcall-material-item"
        >
          <div class="flex flex-col gap-1">
            <p>
              <span class="text-g-600">{{ sourceTypeLabel(item.source_type) }}</span>
              · {{ item.title }}
              <span class="text-g-600">· 可信度 {{ item.credibility || "中" }}</span>
            </p>
            <p v-if="item.url" class="text-g-600 break-all">{{ item.url }}</p>
            <p class="whitespace-pre-wrap">{{ item.content }}</p>
          </div>
          <button
            type="button"
            class="px-2 py-1 rounded border border-(--default-border)"
            :disabled="deletingId === item.id"
            data-testid="firstcall-delete-material"
            @click="removeMaterial(item)"
          >
            {{ deletingId === item.id ? "删除中…" : "删除" }}
          </button>
        </li>
      </ul>
      <p v-if="!materials.length" class="text-xs text-g-600">还没有录入网搜 / 内线材料</p>
    </div>

    <!-- ② 版本切换（版本倒序；旧版判定不会被重生成改写） -->
    <div v-if="briefs.length" class="flex items-center gap-2 flex-wrap" data-testid="firstcall-versions">
      <span class="text-xs text-g-600">版本：</span>
      <button
        v-for="item in briefs"
        :key="item.id"
        type="button"
        class="px-2 py-1 rounded border text-xs"
        :class="
          item.id === activeBriefId
            ? 'bg-(--default-box-color) text-primary border-(--default-border) font-medium'
            : 'border-transparent text-g-600'
        "
        :data-testid="`firstcall-version-${item.version}`"
        :data-active="item.id === activeBriefId ? 'true' : 'false'"
        @click="selectVersion(item)"
      >
        v{{ item.version }} · {{ item.status === 1 ? "已确认" : "草稿" }}
      </button>
    </div>

    <p
      v-if="!loading && !briefs.length && !errorMsg"
      class="text-xs text-g-600"
      data-testid="firstcall-empty"
    >
      还没有首轮深度沟通要点，先录入网搜材料，再点生成
    </p>

    <!-- ③ 要点正文（原样展示后端快照） -->
    <div v-if="activeBody" class="flex flex-col gap-4 text-xs">
      <div class="grid grid-cols-1 lg:grid-cols-2 gap-3">
        <div class="flex flex-col gap-1">
          <h3 class="text-xs font-medium text-g-700">候选人速览</h3>
          <p class="whitespace-pre-wrap" data-testid="firstcall-snapshot">
            {{ activeBody.candidate_snapshot || "—" }}
          </p>
        </div>
        <div class="flex flex-col gap-1">
          <h3 class="text-xs font-medium text-g-700">职业问题类型</h3>
          <p data-testid="firstcall-career-problem">
            {{ activeBody.career_problem_type || "—" }}
            <span v-if="activeBody.career_problem_reason" class="text-g-600">
              （{{ activeBody.career_problem_reason }}）
            </span>
          </p>
        </div>
        <div class="flex flex-col gap-1">
          <h3 class="text-xs font-medium text-g-700">本次通话目标</h3>
          <p data-testid="firstcall-call-goal">
            {{ activeBody.call_goal || "—" }}
            <span v-if="activeBody.goal_reason" class="text-g-600">
              （{{ activeBody.goal_reason }}）
            </span>
          </p>
        </div>
      </div>

      <!-- 事实采集 -->
      <div class="flex flex-col gap-1">
        <h3 class="text-xs font-medium text-g-700">事实采集</h3>
        <ul v-if="activeBody.facts?.length" class="flex flex-col gap-1">
          <li
            v-for="fact in activeBody.facts"
            :key="fact.id"
            class="border-t border-(--default-border) pt-1"
            data-testid="firstcall-fact"
          >
            <p class="text-g-600">
              [{{ fact.source_id }}] {{ fact.source_type }} · {{ fact.source_ref }} · 可信度
              {{ fact.credibility }}
            </p>
            <p>{{ fact.content }}</p>
            <p v-if="fact.value" class="text-g-600">作用：{{ fact.value }}</p>
          </li>
        </ul>
        <p v-else class="text-g-600">—</p>
      </div>

      <!-- 切入点 -->
      <div class="flex flex-col gap-1">
        <h3 class="text-xs font-medium text-g-700">切入点</h3>
        <ul v-if="activeBody.entry_points?.length" class="flex flex-col gap-1">
          <li
            v-for="entry in activeBody.entry_points"
            :key="entry.priority"
            class="border-t border-(--default-border) pt-1"
            data-testid="firstcall-entry-point"
          >
            <p>
              <span class="text-g-600">优先级 {{ entry.priority }}</span>
              · {{ entry.type }}
              <span class="text-g-600">· 依据：{{ entry.basis_status }}</span>
            </p>
            <p>{{ entry.script }}</p>
          </li>
        </ul>
        <p v-else class="text-g-600">—</p>
      </div>

      <!-- 动力点 / 阻力点（20 点：判定 / 强度 / 原话由顾问回填） -->
      <div
        v-for="group in pointGroups"
        :key="group.key"
        class="flex flex-col gap-2"
        :data-testid="group.testid"
      >
        <h3 class="text-xs font-medium text-g-700">{{ group.title }}</h3>
        <div
          v-for="point in group.items"
          :key="point.key"
          class="border border-(--default-border) rounded p-2 flex flex-col gap-1"
          data-testid="firstcall-point"
          :data-key="point.key"
        >
          <p class="font-medium">
            {{ point.key }} · {{ point.name }}
            <span class="text-g-600 font-normal" :data-testid="`firstcall-basis-${point.key}`">
              依据：{{ point.basis_status }}
            </span>
          </p>
          <p v-if="point.prediction">预判：{{ point.prediction }}</p>
          <p v-if="point.basis_fact_ids?.length" class="text-g-600">
            依据事实：{{ point.basis_fact_ids.join("、") }}
          </p>
          <p v-if="point.light_question">轻问：{{ point.light_question }}</p>
          <p v-if="point.deep_question">深问：{{ point.deep_question }}</p>
          <p v-if="point.hit_signal">命中信号：{{ point.hit_signal }}</p>
          <p v-if="point.leverage">放大抓手：{{ point.leverage }}</p>
          <p v-if="point.elimination">消除方向：{{ point.elimination }}</p>
          <div class="grid grid-cols-1 lg:grid-cols-2 gap-2 mt-1">
            <label class="flex flex-col gap-1">
              <span>判定</span>
              <select
                v-model="editFor(point.key).verdict"
                class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
                :data-testid="`firstcall-verdict-${point.key}`"
              >
                <option v-for="item in VERDICT_OPTIONS" :key="item" :value="item">{{ item }}</option>
              </select>
            </label>
            <label class="flex flex-col gap-1">
              <span>强度</span>
              <select
                v-model="editFor(point.key).strength"
                class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
                :data-testid="`firstcall-strength-${point.key}`"
              >
                <option v-for="item in STRENGTH_OPTIONS" :key="item" :value="item">
                  {{ item || "—" }}
                </option>
              </select>
            </label>
            <label class="flex flex-col gap-1 lg:col-span-2">
              <span>原话 / 证据</span>
              <textarea
                v-model="editFor(point.key).evidence"
                rows="2"
                class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
                :data-testid="`firstcall-evidence-${point.key}`"
              />
            </label>
          </div>
        </div>
      </div>

      <!-- 收尾必确认四项 -->
      <div class="flex flex-col gap-1">
        <h3 class="text-xs font-medium text-g-700">收尾必确认四项</h3>
        <ul class="flex flex-col gap-1">
          <li
            v-for="check in activeBody.closing_checks"
            :key="check.key"
            class="border-t border-(--default-border) pt-1"
            data-testid="firstcall-closing-check"
          >
            <p class="font-medium">{{ check.key }} · {{ check.name }}</p>
            <p v-if="check.question">可以这么问：{{ check.question }}</p>
            <p v-if="check.answer_hint" class="text-g-600">记录提示：{{ check.answer_hint }}</p>
          </li>
        </ul>
      </div>

      <!-- 注意点 -->
      <div v-if="activeBody.notice_points?.length" class="flex flex-col gap-1">
        <h3 class="text-xs font-medium text-g-700">本次通话注意点</h3>
        <ul class="flex flex-col gap-1">
          <li
            v-for="(notice, index) in activeBody.notice_points"
            :key="index"
            data-testid="firstcall-notice-point"
          >
            · {{ notice }}
          </li>
        </ul>
      </div>

      <!-- 结构化话术 -->
      <div class="flex flex-col gap-2" data-testid="firstcall-script">
        <h3 class="text-xs font-medium text-g-700">结构化话术</h3>
        <div class="flex flex-col gap-1">
          <h4 class="text-xs font-medium text-g-600">开场（30 秒内，不卖职位）</h4>
          <p class="whitespace-pre-wrap">{{ activeBody.script?.opening_30s || "—" }}</p>
        </div>
        <div class="flex flex-col gap-1">
          <h4 class="text-xs font-medium text-g-600">切入</h4>
          <p class="whitespace-pre-wrap">{{ activeBody.script?.entry || "—" }}</p>
        </div>
        <div class="flex flex-col gap-1">
          <h4 class="text-xs font-medium text-g-600">过渡到排查</h4>
          <p class="whitespace-pre-wrap">{{ activeBody.script?.transition || "—" }}</p>
        </div>
        <div v-if="activeBody.script?.motivation_probes?.length" class="flex flex-col gap-1">
          <h4 class="text-xs font-medium text-g-600">动力试探话术</h4>
          <ul class="flex flex-col gap-1">
            <li v-for="(line, index) in activeBody.script.motivation_probes" :key="index">
              · {{ line }}
            </li>
          </ul>
        </div>
        <div v-if="activeBody.script?.resistance_reframes?.length" class="flex flex-col gap-1">
          <h4 class="text-xs font-medium text-g-600">阻力消除话术</h4>
          <ul class="flex flex-col gap-1">
            <li v-for="(line, index) in activeBody.script.resistance_reframes" :key="index">
              · {{ line }}
            </li>
          </ul>
        </div>
        <div v-if="activeBody.script?.objection_handling?.length" class="flex flex-col gap-1">
          <h4 class="text-xs font-medium text-g-600">常见异议应对</h4>
          <ul class="flex flex-col gap-1">
            <li
              v-for="(item, index) in activeBody.script.objection_handling"
              :key="index"
              class="border-t border-(--default-border) pt-1"
            >
              <p>候选人说：{{ item.candidate_says || "—" }}</p>
              <p>应对：{{ item.response || "—" }}</p>
            </li>
          </ul>
        </div>
        <div class="flex flex-col gap-1">
          <h4 class="text-xs font-medium text-g-600">收尾与下一步</h4>
          <p class="whitespace-pre-wrap">{{ activeBody.script?.closing_next_step || "—" }}</p>
        </div>
        <div class="flex flex-col gap-1">
          <h4 class="text-xs font-medium text-g-600">结构化岗位推荐话术</h4>
          <p class="whitespace-pre-wrap">{{ activeBody.script?.structured_pitch || "—" }}</p>
        </div>
      </div>

      <!-- 底部动作 -->
      <div class="flex items-center gap-2 flex-wrap">
        <button
          type="button"
          class="px-3 py-1 rounded border border-(--default-border) text-xs disabled:opacity-50"
          :disabled="saving"
          data-testid="firstcall-save"
          @click="saveBrief(false)"
        >
          {{ saving ? "保存中…" : "保存判定" }}
        </button>
        <button
          type="button"
          class="px-3 py-1 rounded text-xs bg-primary text-white disabled:opacity-50"
          :disabled="saving || activeBrief?.status === 1"
          data-testid="firstcall-confirm"
          @click="saveBrief(true)"
        >
          {{ activeBrief?.status === 1 ? "已确认定稿" : saving ? "提交中…" : "确认定稿" }}
        </button>
      </div>
    </div>
  </section>
</template>
