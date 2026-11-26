<!--
  案件详情 —— 案件基本信息 + **事件时间轴**

  语义要点：
  - 时间轴是「这个案件上发生过什么」的唯一落点（后端事件表只追加）；
  - 事件类型给中文名，阶段变更给**人话**摘要（「待筛 → 待沟通」），
    其余事件给键值摘要 —— 猎头看的是事实，不是 JSON；
  - 载荷只展示后端给的事实字段，页面不做二次加工（不推测、不补写）。
-->
<template>
  <div class="p-4 flex flex-col gap-4">
    <header class="flex items-start justify-between gap-2 flex-wrap">
      <div>
        <h1 class="text-sm font-medium">案件详情</h1>
        <p v-if="caseInfo" class="text-xs text-g-600 mt-1" data-testid="case-summary">
          {{ caseInfo.name || "—" }}
          <span v-if="caseInfo.job_title"> · {{ caseInfo.job_title }}</span>
          <span v-if="caseInfo.job_company"> · {{ caseInfo.job_company }}</span>
          <span> · {{ stageText(caseInfo.stage) }}</span>
        </p>
      </div>
      <button
        type="button"
        class="px-3 py-1 rounded border border-(--default-border) text-xs"
        :disabled="loading"
        @click="loadDetail"
      >
        刷新
      </button>
    </header>

    <p v-if="errorMsg" class="text-xs text-danger" role="alert" data-testid="case-detail-error">
      {{ errorMsg }}
    </p>

    <section class="p-4 rounded-lg bg-(--default-box-color) border border-(--default-border)">
      <h2 class="text-sm font-medium mb-2">事件时间轴</h2>
      <table class="w-full text-xs" data-testid="case-timeline">
        <thead>
          <tr class="text-left text-g-600">
            <th class="py-1">发生时间</th>
            <th class="py-1">事件类型</th>
            <th class="py-1">摘要</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="event in events"
            :key="event.id"
            class="border-t border-(--default-border)"
            data-testid="case-event-row"
          >
            <td class="py-1">{{ event.occurred_at || "—" }}</td>
            <td class="py-1">
              {{ eventTypeLabel(event.event_type) }}
              <span class="text-g-600">{{ eventTypeRaw(event.event_type) }}</span>
            </td>
            <td class="py-1" data-testid="case-event-summary">{{ payloadSummary(event) }}</td>
          </tr>
          <tr v-if="!events.length">
            <td colspan="3" class="py-3 text-g-600" data-testid="case-timeline-empty">
              暂无事件
            </td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>

<script setup lang="ts">
import CaseAPI, { type CaseEvent, type CaseTable } from "@/api/module_coach/case";

/** 案件阶段（与后端 coach_case.stage 注释一致） */
const STAGE_TEXT: string[] = ["待筛", "待沟通", "辅导中", "已面试", "已成交", "已流失"];

/** 事件类型中文名（后端字面量 → 人话；未登记的类型原样显示，不吞） */
const EVENT_TYPE_TEXT: Record<string, string> = {
  "case.stage_changed": "阶段变更",
  "diagnosis.completed": "诊断完成",
};

const route = useRoute();

const caseInfo = ref<CaseTable | null>(null);
const events = ref<CaseEvent[]>([]);
const loading = ref(false);
const errorMsg = ref("");

const caseId = computed(() => {
  const raw = route.query.id;
  const value = Array.isArray(raw) ? raw[0] : raw;
  const parsed = Number(value);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
});

function stageText(stage?: number): string {
  return STAGE_TEXT[stage ?? 0] ?? "未知";
}

function eventTypeText(eventType?: string): string {
  if (!eventType) return "—";
  return EVENT_TYPE_TEXT[eventType] ?? eventType;
}

/** 事件类型中文名（未登记的类型原样显示，不吞） */
function eventTypeLabel(eventType?: string): string {
  return eventTypeText(eventType);
}

/** 事件类型字面量（有中文名时并列显示，便于与后端契约对照） */
function eventTypeRaw(eventType?: string): string {
  if (!eventType) return "";
  return EVENT_TYPE_TEXT[eventType] ? `（${eventType}）` : "";
}

/** 载荷摘要：阶段变更给人话，其余给键值对 */
function payloadSummary(event: CaseEvent): string {
  const payload = event.payload ?? {};
  if (event.event_type === "case.stage_changed" && "from" in payload && "to" in payload) {
    const from = Number(payload.from);
    const to = Number(payload.to);
    return `${stageText(from)} → ${stageText(to)}`;
  }
  const entries = Object.entries(payload);
  if (!entries.length) return "—";
  return entries.map(([key, value]) => `${key}=${String(value)}`).join(" · ");
}

function readableError(err: unknown, fallback: string): string {
  const raw = err instanceof Error ? err.message : String(err ?? "");
  return raw || fallback;
}

async function loadDetail(): Promise<void> {
  const id = caseId.value;
  if (id === null) {
    errorMsg.value = "缺少案件 ID";
    return;
  }
  loading.value = true;
  errorMsg.value = "";
  try {
    const [detail, timeline] = await Promise.all([
      CaseAPI.detailCase(id),
      CaseAPI.timeline(id),
    ]);
    caseInfo.value = detail.data.data;
    events.value = timeline.data.data ?? [];
  } catch (err) {
    errorMsg.value = readableError(err, "案件详情加载失败");
  } finally {
    loading.value = false;
  }
}

onMounted(() => {
  void loadDetail();
});
</script>
