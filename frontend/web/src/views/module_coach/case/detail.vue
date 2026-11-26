<!--
  案件详情 —— 案件基本信息 + **事件时间轴** + **沟通轮次**

  语义要点：
  - 时间轴是「这个案件上发生过什么」的唯一落点（后端事件表只追加）；
  - 事件类型给中文名，阶段变更给**人话**摘要（「待筛 → 待沟通」），
    其余事件给键值摘要 —— 猎头看的是事实，不是 JSON；
  - 载荷只展示后端给的事实字段，页面不做二次加工（不推测、不补写）；
  - 沟通轮次是「多轮迭代」的**容器**：每轮显示序号、状态、目标、小结，
    以及**挂在该轮上的沟通记录**；没归轮的沟通单独列一栏（不藏起来）。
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

    <section class="p-4 rounded-lg bg-(--default-box-color) border border-(--default-border)">
      <h2 class="text-sm font-medium mb-2">沟通轮次</h2>
      <div
        v-for="round in rounds"
        :key="round.id"
        class="py-2 border-t border-(--default-border)"
        data-testid="case-round-item"
      >
        <div class="flex items-center gap-2 text-xs flex-wrap">
          <span class="font-medium">第 {{ round.round_no }} 轮</span>
          <span class="text-g-600">{{ roundStatusText(round.status) }}</span>
          <span v-if="round.started_at" class="text-g-600">{{ round.started_at }}</span>
        </div>
        <p v-if="round.goal" class="text-xs mt-1">目标：{{ round.goal }}</p>
        <p v-if="round.summary" class="text-xs mt-1">小结：{{ round.summary }}</p>
        <ul class="mt-1 flex flex-col gap-1">
          <li
            v-for="item in communicationsOf(round.id)"
            :key="item.id"
            class="text-xs"
            data-testid="case-communication-item"
          >
            <p v-if="item.goal">目标：{{ item.goal }}</p>
            <p v-if="item.discussed">聊到：{{ item.discussed }}</p>
            <p v-if="item.concerns">顾虑：{{ item.concerns }}</p>
            <p v-if="item.outcome">结论：{{ item.outcome }}</p>
            <p v-if="item.next_action">下一步：{{ item.next_action }}</p>
          </li>
        </ul>
      </div>
      <p v-if="!rounds.length" class="py-3 text-g-600 text-xs" data-testid="case-rounds-empty">
        暂无沟通轮次
      </p>

      <div v-if="looseCommunications.length" class="mt-2 pt-2 border-t border-(--default-border)">
        <h3 class="text-xs font-medium">未归轮次的沟通</h3>
        <ul class="mt-1 flex flex-col gap-1">
          <li
            v-for="item in looseCommunications"
            :key="item.id"
            class="text-xs"
            data-testid="case-communication-item"
          >
            <p v-if="item.discussed">聊到：{{ item.discussed }}</p>
            <p v-if="item.outcome">结论：{{ item.outcome }}</p>
          </li>
        </ul>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import CaseAPI, {
  type CaseCommunication,
  type CaseEvent,
  type CaseRound,
  type CaseTable,
} from "@/api/module_coach/case";

/** 案件阶段（与后端 coach_case.stage 注释一致） */
const STAGE_TEXT: string[] = ["待筛", "待沟通", "辅导中", "已面试", "已成交", "已流失"];

/** 轮次状态（与后端 coach_case_round.status 注释一致） */
const ROUND_STATUS_TEXT: string[] = ["准备中", "沟通中", "已复盘", "已放弃"];

/** 事件类型中文名（后端字面量 → 人话；未登记的类型原样显示，不吞） */
const EVENT_TYPE_TEXT: Record<string, string> = {
  "case.stage_changed": "阶段变更",
  "diagnosis.completed": "诊断完成",
  "communication.created": "录入沟通",
};

const route = useRoute();

const caseInfo = ref<CaseTable | null>(null);
const events = ref<CaseEvent[]>([]);
const rounds = ref<CaseRound[]>([]);
const communications = ref<CaseCommunication[]>([]);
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

/** 轮次状态中文名 */
function roundStatusText(status?: number): string {
  return ROUND_STATUS_TEXT[status ?? 0] ?? "未知";
}

/** 挂在某一轮上的沟通记录 */
function communicationsOf(roundId?: number): CaseCommunication[] {
  if (roundId === undefined || roundId === null) return [];
  return communications.value.filter((item) => item.round_id === roundId);
}

/** 没归到任何一轮的沟通（不藏起来 —— 单列一栏） */
const looseCommunications = computed(() => communications.value.filter((item) => !item.round_id));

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
    const [detail, timeline, roundList, communicationList] = await Promise.all([
      CaseAPI.detailCase(id),
      CaseAPI.timeline(id),
      CaseAPI.listRounds(id),
      CaseAPI.listCommunications(id),
    ]);
    caseInfo.value = detail.data.data;
    events.value = timeline.data.data ?? [];
    rounds.value = roundList.data.data ?? [];
    communications.value = communicationList.data.data ?? [];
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
