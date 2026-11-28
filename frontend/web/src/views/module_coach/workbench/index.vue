<!--
  员工岗位工作台 —— 顾问的「今天该干什么」**兼开工入口**

  语义要点：
  - 四张待办卡（待诊断 / 待审核 / 待准备 / 待跟进）**全部由后端聚合**，
    前端不自己数 —— 数出来的口径一旦与后端分叉，两边就会给出两个答案；
  - **待办卡可点**：点卡片跳到案件列表并带上**后端给的那批案件 id**
    （哪些案件算待诊断是后端口径，前端不自己推断）；
  - **可直接新建档案**：顾问拿到一份简历，第一个动作就是建档 → 建完落到档案页；
  - 阶段分布恒含 0~5 六个阶段（后端补齐缺失的 0），前端只负责画；
  - 最近事件流只含**自己可见**案件的事件（后端按案件可见性过滤）；
  - 案件列表入口：点案件按 ID 拉详情（轮次 / 沟通 / 事件）——
    **不跳路由**，避免「跳到一个没注册过的页面 = 空白页」。
-->
<template>
  <div class="p-4 flex flex-col gap-4">
    <header class="flex items-start justify-between gap-2 flex-wrap">
      <div>
        <h1 class="text-sm font-medium">我的工作台</h1>
        <p class="text-xs text-g-600 mt-1">
          {{ loading ? "正在汇总…" : `可见档案 ${summary.total_cases ?? 0} 个` }}
        </p>
      </div>
      <div class="flex gap-2">
        <button
          type="button"
          class="px-3 py-1 rounded text-xs bg-primary text-white"
          data-testid="workbench-new-case"
          @click="showCreate = !showCreate"
        >
          {{ showCreate ? "收起" : "新建档案" }}
        </button>
        <button
          type="button"
          class="px-3 py-1 rounded border border-(--default-border) text-xs"
          :disabled="loading"
          data-testid="workbench-refresh"
          @click="loadSummary"
        >
          刷新
        </button>
      </div>
    </header>

    <p v-if="errorMsg" class="text-xs text-danger" role="alert" data-testid="workbench-error">
      {{ errorMsg }}
    </p>

    <!-- 新建档案 -->
    <section
      v-if="showCreate"
      class="p-4 rounded-lg bg-(--default-box-color) border border-(--default-border)"
      data-testid="workbench-new-case-panel"
    >
      <h2 class="text-sm font-medium mb-2">新建档案</h2>
      <form class="flex gap-3 items-end flex-wrap" data-testid="new-case-form" @submit.prevent="submitCreate">
        <label class="flex flex-col gap-1 text-xs">
          <span>姓名</span>
          <input
            v-model="createForm.name"
            type="text"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            placeholder="必填"
            data-testid="new-case-name"
          />
        </label>
        <label class="flex flex-col gap-1 text-xs">
          <span>目标岗位</span>
          <input
            v-model="createForm.job_title"
            type="text"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="new-case-job-title"
          />
        </label>
        <label class="flex flex-col gap-1 text-xs">
          <span>目标公司</span>
          <input
            v-model="createForm.job_company"
            type="text"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="new-case-job-company"
          />
        </label>
        <label class="flex flex-col gap-1 text-xs">
          <span>手机号</span>
          <input
            v-model="createForm.phone"
            type="text"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="new-case-phone"
          />
        </label>
        <button
          type="submit"
          class="px-3 py-1 rounded text-xs bg-primary text-white disabled:opacity-50"
          :disabled="submitting"
          data-testid="new-case-submit"
        >
          {{ submitting ? "创建中…" : "建档" }}
        </button>
      </form>
    </section>

    <!-- ① 四张待办卡（可点下钻） -->
    <section class="grid grid-cols-2 lg:grid-cols-4 gap-3">
      <div
        data-testid="workbench-todo-diagnose"
        class="cursor-pointer"
        role="button"
        title="点击查看这批待诊断的档案"
        @click="openTodoBucket('diagnose')"
      >
        <FaStatCard label="待诊断" :value="todo.diagnose ?? 0" hint="还没诊断过的档案" />
      </div>
      <div
        data-testid="workbench-todo-review"
        class="cursor-pointer"
        role="button"
        title="点击查看这批待审核的档案"
        @click="openTodoBucket('review')"
      >
        <FaStatCard label="待审核" :value="todo.review ?? 0" hint="有等你裁决的诊断漏洞" />
      </div>
      <div
        data-testid="workbench-todo-prep"
        class="cursor-pointer"
        role="button"
        title="点击查看这批待准备的档案"
        @click="openTodoBucket('prep')"
      >
        <FaStatCard label="待准备" :value="todo.prep ?? 0" hint="轮次还在准备中" />
      </div>
      <div
        data-testid="workbench-todo-followup"
        class="cursor-pointer"
        role="button"
        title="点击查看这批待跟进的档案"
        @click="openTodoBucket('followup')"
      >
        <FaStatCard label="待跟进" :value="todo.followup ?? 0" hint="轮次沟通中，等结果" />
      </div>
    </section>

    <section class="grid grid-cols-1 lg:grid-cols-2 gap-4">
      <!-- ② 阶段分布 -->
      <div class="p-4 rounded-lg bg-(--default-box-color) border border-(--default-border)">
        <h2 class="text-sm font-medium mb-2">阶段分布</h2>
        <div class="h-64">
          <FaEcharts :options="chartOptions" />
        </div>
      </div>

      <!-- ③ 最近事件流 -->
      <div>
        <FaTimelineListCard :list="timelineItems" title="最近事件" subtitle="只含你可见的档案" />
      </div>
    </section>

    <!-- ④ 我的档案（入口） -->
    <section class="p-4 rounded-lg bg-(--default-box-color) border border-(--default-border)">
      <h2 class="text-sm font-medium mb-2">我的档案</h2>
      <table class="w-full text-xs" data-testid="workbench-case-table">
        <thead>
          <tr class="text-left text-g-600">
            <th class="py-1">候选人姓名</th>
            <th class="py-1">目标岗位</th>
            <th class="py-1">阶段</th>
            <th class="py-1">沟通轮次</th>
            <th class="py-1">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in cases" :key="row.id" class="border-t border-(--default-border)">
            <td class="py-1">{{ row.name || "—" }}</td>
            <td class="py-1">{{ row.job_title || "—" }}</td>
            <td class="py-1">{{ stageText(row.stage) }}</td>
            <td class="py-1" data-testid="workbench-round-count">{{ row.round_count ?? 0 }} 轮</td>
            <td class="py-1">
              <div class="flex gap-2 items-center">
                <button
                  type="button"
                  class="px-2 py-1 rounded text-xs bg-primary text-white disabled:opacity-50"
                  :disabled="row.id === undefined"
                  data-testid="workbench-open-case"
                  @click="openCasePage(row)"
                >
                  查看档案
                </button>
                <button
                  type="button"
                  class="px-2 py-1 rounded border border-(--default-border)"
                  :disabled="row.id === undefined"
                  data-testid="workbench-case-entry"
                  @click="openCase(row)"
                >
                  摘要
                </button>
              </div>
            </td>
          </tr>
          <tr v-if="!cases.length">
            <td colspan="4" class="py-3 text-g-600">还没有档案 —— 点右上角「新建档案」开始</td>
          </tr>
        </tbody>
      </table>

      <!-- 案件摘要（点「摘要」后展开） -->
      <div
        v-if="activeDetail"
        class="mt-3 p-3 rounded-lg border border-(--default-border) text-xs"
        data-testid="workbench-case-detail"
      >
        <h3 class="text-sm font-medium mb-2">
          {{ activeDetail.case?.name || "档案摘要" }} —— {{ stageText(activeDetail.case?.stage) }}
        </h3>
        <p v-if="!activeDetail.rounds?.length && !activeDetail.events?.length" class="text-g-600">
          该档案还没有轮次与事件
        </p>
        <ul v-if="activeDetail.rounds?.length" class="flex flex-col gap-1">
          <li v-for="round in activeDetail.rounds" :key="round.id" data-testid="workbench-round-item">
            第 {{ round.round_no }} 轮 · {{ roundStatusText(round.status) }} · {{ round.goal || "—" }}
          </li>
        </ul>
        <ul v-if="activeDetail.events?.length" class="flex flex-col gap-1 mt-1">
          <li v-for="event in activeDetail.events" :key="event.id" data-testid="workbench-detail-event">
            {{ event.occurred_at || "—" }} · {{ eventText(event.event_type) }}
          </li>
        </ul>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import type { EChartsCoreOption } from "echarts/core";

import FaStatCard from "@/components/cards/fa-stat-card/index.vue";
import FaEcharts from "@/components/charts/fa-echarts/index.vue";
import FaTimelineListCard from "@/components/cards/fa-timeline-list-card/index.vue";

import CaseAPI from "@/api/module_coach/case";
import WorkbenchAPI, {
  type WorkbenchCase,
  type WorkbenchCaseDetail,
  type WorkbenchEvent,
  type WorkbenchSummary as WorkbenchSummaryData,
  type WorkbenchTodo as WorkbenchTodoData,
} from "@/api/module_coach/workbench";

/** 案件阶段（与后端 coach_case.stage 注释一致） */
const STAGE_TEXT: string[] = ["待筛", "待沟通", "辅导中", "已面试", "已成交", "已流失"];

/** 沟通轮次状态（与后端 coach_case_round.status 注释一致） */
const ROUND_STATUS_TEXT: string[] = ["准备中", "沟通中", "已复盘", "已放弃"];

/** 事件类型 → 人话（与案件详情页同一口径） */
const EVENT_TEXT: Record<string, string> = {
  "case.stage_changed": "案件阶段变更",
  "diagnosis.completed": "诊断完成",
  "communication.created": "录入沟通记录",
};

const router = useRouter();

const summary = ref<WorkbenchSummaryData>({});
const activeDetail = ref<WorkbenchCaseDetail | null>(null);
const loading = ref(false);
const errorMsg = ref("");
const submitting = ref(false);
const showCreate = ref(false);

const createForm = reactive<{
  name: string;
  job_title: string;
  job_company: string;
  phone: string;
}>({
  name: "",
  job_title: "",
  job_company: "",
  phone: "",
});

const todo = computed<WorkbenchTodoData>(() => summary.value.todo ?? {});
const cases = computed<WorkbenchCase[]>(() => summary.value.cases ?? []);

/** 阶段分布：恒按 0~5 的顺序取（后端补齐缺失的 0） */
const stageData = computed(() =>
  STAGE_TEXT.map((label, stage) => ({
    label,
    count: Number(summary.value.by_stage?.[String(stage)] ?? 0),
  }))
);

const chartOptions = computed<EChartsCoreOption>(() => ({
  tooltip: { trigger: "axis" },
  grid: { left: 40, right: 20, top: 20, bottom: 30 },
  xAxis: { type: "category", data: stageData.value.map((item) => item.label) },
  yAxis: { type: "value", minInterval: 1 },
  series: [
    {
      name: "案件数",
      type: "bar",
      data: stageData.value.map((item) => item.count),
    },
  ],
}));

/** 最近事件流 → 时间轴条目 */
const timelineItems = computed(() =>
  (summary.value.recent_events ?? []).map((event: WorkbenchEvent) => ({
    time: event.occurred_at || "",
    status: "primary",
    content: `${event.case_name || "案件"} · ${eventText(event.event_type)}`,
    code: event.event_type,
  }))
);

function stageText(stage?: number): string {
  return STAGE_TEXT[stage ?? 0] ?? "未知";
}

function roundStatusText(status?: number): string {
  return ROUND_STATUS_TEXT[status ?? 0] ?? "未知";
}

function eventText(eventType?: string): string {
  return (eventType && EVENT_TEXT[eventType]) || eventType || "事件";
}

async function loadSummary(): Promise<void> {
  loading.value = true;
  errorMsg.value = "";
  try {
    const res = await WorkbenchAPI.summary();
    summary.value = res.data.data ?? {};
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : "工作台加载失败";
  } finally {
    loading.value = false;
  }
}

/**
 * 新建档案
 *
 * 建完**直接落到档案页** —— 顾问的下一个动作就是往档案里传简历、
 * 录沟通，不该再回列表页找一次。
 */
async function submitCreate(): Promise<void> {
  if (!createForm.name.trim()) {
    errorMsg.value = "候选人姓名不能为空";
    return;
  }
  submitting.value = true;
  errorMsg.value = "";
  try {
    const res = await CaseAPI.createCase({
      name: createForm.name.trim(),
      job_title: createForm.job_title.trim() || undefined,
      job_company: createForm.job_company.trim() || undefined,
      phone: createForm.phone.trim() || undefined,
    });
    const newId = res.data.data.id;
    createForm.name = "";
    createForm.job_title = "";
    createForm.job_company = "";
    createForm.phone = "";
    showCreate.value = false;
    if (newId !== undefined) {
      await router.push({ path: "/coach/detail", query: { id: String(newId) } });
    }
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : "档案创建失败";
  } finally {
    submitting.value = false;
  }
}

/**
 * 点待办卡 → 跳到案件列表，并带上**后端给的**这批案件 id
 *
 * id 列表由后端给出（哪些案件算待诊断是后端口径），
 * 前端只负责把 id 传下去。
 */
async function openTodoBucket(bucket: string): Promise<void> {
  const ids = todo.value.case_ids?.[bucket] ?? [];
  if (!ids.length) {
    errorMsg.value = "这一类待办暂时没有档案";
    return;
  }
  await router.push({ path: "/coach/case", query: { ids: ids.join(",") } });
}

/** 点案件行 → 跳档案页（干活的地方） */
async function openCasePage(row: WorkbenchCase): Promise<void> {
  if (row.id === undefined) return;
  await router.push({ path: "/coach/detail", query: { id: String(row.id) } });
}

/** 点案件 → 拉摘要（不跳路由：员工未必有那个页面的菜单） */
async function openCase(row: WorkbenchCase): Promise<void> {
  if (row.id === undefined) return;
  errorMsg.value = "";
  try {
    const res = await WorkbenchAPI.caseDetail(row.id);
    activeDetail.value = res.data.data ?? null;
  } catch (err) {
    activeDetail.value = null;
    errorMsg.value = err instanceof Error ? err.message : "案件详情加载失败";
  }
}

onMounted(() => {
  void loadSummary();
});
</script>
