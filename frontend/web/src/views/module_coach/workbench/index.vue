<!--
  员工岗位工作台 —— 顾问的「今天该干什么」

  语义要点：
  - 四张待办卡（待诊断 / 待审核 / 待准备 / 待跟进）**全部由后端聚合**，
    前端不自己数 —— 数出来的口径一旦与后端分叉，两边就会给出两个答案；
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
          {{ loading ? "正在汇总…" : `可见案件 ${summary.total_cases ?? 0} 个` }}
        </p>
      </div>
      <button
        type="button"
        class="px-3 py-1 rounded border border-(--default-border) text-xs"
        :disabled="loading"
        data-testid="workbench-refresh"
        @click="loadSummary"
      >
        刷新
      </button>
    </header>

    <p v-if="errorMsg" class="text-xs text-danger" role="alert" data-testid="workbench-error">
      {{ errorMsg }}
    </p>

    <!-- ① 四张待办卡 -->
    <section class="grid grid-cols-2 lg:grid-cols-4 gap-3">
      <div data-testid="workbench-todo-diagnose">
        <FaStatCard label="待诊断" :value="todo.diagnose ?? 0" hint="还没诊断过的案件" />
      </div>
      <div data-testid="workbench-todo-review">
        <FaStatCard label="待审核" :value="todo.review ?? 0" hint="有等你裁决的诊断漏洞" />
      </div>
      <div data-testid="workbench-todo-prep">
        <FaStatCard label="待准备" :value="todo.prep ?? 0" hint="轮次还在准备中" />
      </div>
      <div data-testid="workbench-todo-followup">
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
        <FaTimelineListCard :list="timelineItems" title="最近事件" subtitle="只含你可见的案件" />
      </div>
    </section>

    <!-- ④ 我的案件（入口） -->
    <section class="p-4 rounded-lg bg-(--default-box-color) border border-(--default-border)">
      <h2 class="text-sm font-medium mb-2">我的案件</h2>
      <table class="w-full text-xs" data-testid="workbench-case-table">
        <thead>
          <tr class="text-left text-g-600">
            <th class="py-1">候选人姓名</th>
            <th class="py-1">目标岗位</th>
            <th class="py-1">阶段</th>
            <th class="py-1">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in cases" :key="row.id" class="border-t border-(--default-border)">
            <td class="py-1">{{ row.name || "—" }}</td>
            <td class="py-1">{{ row.job_title || "—" }}</td>
            <td class="py-1">{{ stageText(row.stage) }}</td>
            <td class="py-1">
              <button
                type="button"
                class="px-2 py-1 rounded border border-(--default-border)"
                :disabled="row.id === undefined"
                data-testid="workbench-case-entry"
                @click="openCase(row)"
              >
                查看
              </button>
            </td>
          </tr>
          <tr v-if="!cases.length">
            <td colspan="4" class="py-3 text-g-600">暂无可见的案件</td>
          </tr>
        </tbody>
      </table>

      <!-- 案件详情（点案件后展开） -->
      <div
        v-if="activeDetail"
        class="mt-3 p-3 rounded-lg border border-(--default-border) text-xs"
        data-testid="workbench-case-detail"
      >
        <h3 class="text-sm font-medium mb-2">
          {{ activeDetail.case?.name || "案件详情" }} —— {{ stageText(activeDetail.case?.stage) }}
        </h3>
        <p v-if="!activeDetail.rounds?.length && !activeDetail.events?.length" class="text-g-600">
          该案件还没有轮次与事件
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

const summary = ref<WorkbenchSummaryData>({});
const activeDetail = ref<WorkbenchCaseDetail | null>(null);
const loading = ref(false);
const errorMsg = ref("");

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

/** 点案件 → 拉详情（不跳路由：员工未必有那个页面的菜单） */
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
