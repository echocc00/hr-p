<script setup lang="ts">
/**
 * 案件流程图（两行流程链）
 *
 * 上行 = **阶段链**（待筛 → 待沟通 → 辅导中 → 已面试 → 已成交，另有「已流失」终态分支）；
 * 下行 = **轮次链**（第 1 轮 → 第 2 轮 …，每轮带自己的状态）。
 *
 * 回答使用者一句话就能问出口的三个问题：**现在在哪个阶段？聊到第几轮了？这一轮什么状态？**
 *
 * 两条口径纪律（页面不做二次推理，只把后端给的事实画出来）：
 * 1. **阶段名与阶段机的合法去向**是后端 `backend/app/plugin/module_coach/case/stage.py`
 *    的唯一事实来源（`STAGE_LABELS` / `STAGE_TRANSITIONS`）。前端这份 `STAGE_TEXT`
 *    与详情页已有的常量同源同字面；「已流失」是**任意阶段可达**的终态，
 *    所以它画成**分支**（虚线）而不是主链上的最后一环。
 * 2. **轮次状态**口径与后端 `coach_case_round.status` 一致：0 准备中 / 1 沟通中 /
 *    2 已复盘 / 3 已放弃 / 4 已结束（「已结束」= 这一轮被下一轮接替了，
 *    不代表顾问复盘过 —— 复盘是顾问的判断，系统不替他说）。
 *    **当前轮** = 轮次**序号最大**的那一轮（见下方 `currentRoundNo` 的说明）。
 */
import { computed } from "vue";

import type { CaseRound } from "@/api/module_coach/case";

const props = withDefaults(
  defineProps<{
    /** 当前阶段（后端口径 0–5）；缺省按 0 处理 */
    stage?: number | null;
    /** 该案件的沟通轮次（按 round_no 升序） */
    rounds?: CaseRound[];
  }>(),
  { stage: null, rounds: () => [] },
);

/** 阶段中文名（与后端 stage.py::STAGE_LABELS 逐字一致） */
const STAGE_TEXT: string[] = ["待筛", "待沟通", "辅导中", "已面试", "已成交", "已流失"];

/** 轮次状态中文名（与后端 coach_case_round.status 注释一致） */
const ROUND_STATUS_TEXT: string[] = ["准备中", "沟通中", "已复盘", "已放弃", "已结束"];

/** 主链阶段（已成交为止）；「已流失」是分支，单独画 */
const MAIN_STAGES = [0, 1, 2, 3, 4];
const LOST_STAGE = 5;

const currentStage = computed(() => props.stage ?? 0);
const lost = computed(() => currentStage.value === LOST_STAGE);

/** 节点视觉状态 */
type StageState = "done" | "current" | "todo" | "terminated";
type RoundState = "pending" | "active" | "done" | "dropped";

const STAGE_CLASS: Record<StageState, string> = {
  done: "text-primary border-primary/40 bg-primary/5",
  current: "bg-primary text-white border-primary",
  todo: "text-g-600 border-(--default-border)",
  terminated: "text-g-600 border-(--default-border) border-dashed opacity-60",
};

const ROUND_CLASS: Record<RoundState, string> = {
  pending: "text-g-600 border-(--default-border)",
  active: "bg-primary text-white border-primary",
  done: "text-primary border-primary/40 bg-primary/5",
  dropped: "text-g-600 border-(--default-border) border-dashed opacity-60",
};

interface StageNode {
  key: number;
  label: string;
  state: StageState;
  classes: string;
  /** 流失节点用警示色 */
  danger: boolean;
}

interface RoundNode {
  key: number;
  roundNo: number;
  statusText: string;
  state: RoundState;
  isCurrent: boolean;
  classes: string;
}

const stageNodes = computed<StageNode[]>(() => {
  const current = currentStage.value;
  const main = MAIN_STAGES.map<StageNode>((stage) => {
    const state: StageState = lost.value ? "terminated" : stage < current ? "done" : stage === current ? "current" : "todo";
    return {
      key: stage,
      label: STAGE_TEXT[stage] ?? "未知",
      state,
      classes: STAGE_CLASS[state],
      danger: false,
    };
  });
  // 「已流失」是任意阶段可达的终态 → 单独一个分支节点
  main.push({
    key: LOST_STAGE,
    label: STAGE_TEXT[LOST_STAGE] ?? "未知",
    state: lost.value ? "current" : "todo",
    classes: lost.value ? "bg-danger text-white border-danger" : STAGE_CLASS.todo,
    danger: true,
  });
  return main;
});

/**
 * 轮次按**序号升序**排一份副本再画链 —— 不依赖接口的返回顺序。
 */
const orderedRounds = computed(() =>
  [...(props.rounds ?? [])].sort((a, b) => (a.round_no ?? 0) - (b.round_no ?? 0)),
);

/**
 * 当前轮 = **轮次序号最大的那一轮**。
 *
 * 为什么不取「最后一个没结束的轮次」：现实里轮次是顺序开的，最多只有一轮开着；
 * 但历史数据可能留下「更早的轮次没收尾」（例如第 1 轮一直挂在「准备中」，
 * 第 2 轮却已经复盘）—— 那时若按「最后一个没结束的」去指，会**回退指到更早的
 * 轮次**，把「这个案子聊到第几轮」说错。序号最大的一轮才是案件当前所在的位置，
 * 它自己有没有收尾由节点上的状态徽标如实显示。
 */
const currentRoundNo = computed<number | undefined>(() => {
  const list = orderedRounds.value;
  if (!list.length) return undefined;
  return list[list.length - 1]?.round_no ?? undefined;
});

const roundNodes = computed<RoundNode[]>(() =>
  orderedRounds.value.map((round, index) => {
    const status = round.status ?? 0;
    // 「已结束」(4) = 这一轮被下一轮接替了 → 画成 done（走过的），不是 dropped（被放弃）
    const state: RoundState =
      status === 0 ? "pending" : status === 1 ? "active" : status === 3 ? "dropped" : "done";
    const roundNo = round.round_no ?? index + 1;
    return {
      key: round.id ?? index,
      roundNo,
      statusText: ROUND_STATUS_TEXT[status] ?? "未知",
      state,
      isCurrent: roundNo === currentRoundNo.value,
      classes: ROUND_CLASS[state],
    };
  }),
);

/** 一句话结论：阶段 · 第几轮 · 该轮状态 */
const summary = computed(() => {
  const stageLabel = STAGE_TEXT[currentStage.value] ?? "未知";
  const current = roundNodes.value.find((node) => node.isCurrent);
  if (!current) return `当前：${stageLabel} · 尚未开始沟通`;
  return `当前：${stageLabel} · 第 ${current.roundNo} 轮（${current.statusText}）`;
});

/** 连接线：走过的段用主色，未到的段用灰 */
function connectorClass(index: number): string {
  const current = currentStage.value;
  if (!lost.value && index < current) return "text-primary";
  return "text-g-600";
}
</script>

<template>
  <section
    class="p-4 rounded-lg bg-(--default-box-color) border border-(--default-border)"
    data-testid="case-progress-flow"
  >
    <div class="flex items-center justify-between gap-2 flex-wrap">
      <h2 class="text-sm font-medium">案件流程</h2>
      <p class="text-xs text-g-600" data-testid="case-flow-summary">{{ summary }}</p>
    </div>

    <!-- 上行：阶段链 -->
    <div class="mt-3">
      <h3 class="text-xs text-g-600">阶段</h3>
      <ol class="mt-1 flex items-center gap-1 flex-wrap" data-testid="case-flow-stages">
        <template v-for="(node, index) in stageNodes" :key="node.key">
          <li
            v-if="node.danger"
            class="text-xs px-2 py-1 rounded border border-dashed"
            :class="node.classes"
            data-testid="case-flow-stage"
            :data-stage="node.key"
            :data-state="node.state"
            title="任意阶段都可能流失"
          >
            {{ node.label }}
          </li>
          <li
            v-else
            class="text-xs px-2 py-1 rounded border"
            :class="node.classes"
            data-testid="case-flow-stage"
            :data-stage="node.key"
            :data-state="node.state"
          >
            {{ node.label }}
          </li>
          <!-- 连接线：走到「已流失」这一段是**分支**（虚线），不是主链的一环 -->
          <li
            v-if="index < stageNodes.length - 1"
            class="text-xs px-0.5 select-none"
            :class="[connectorClass(index), stageNodes[index + 1]?.danger ? 'opacity-60' : '']"
            data-testid="case-flow-connector"
            aria-hidden="true"
          >
            {{ stageNodes[index + 1]?.danger ? "┄" : "→" }}
          </li>
        </template>
        <!-- 「已流失」是任意阶段可达的终态 → 说清楚，别让人以为只有成交后才会流失 -->
        <li class="text-xs text-g-600" data-testid="case-flow-lost-hint">（任意阶段可流失）</li>
      </ol>
    </div>

    <!-- 下行：轮次链 -->
    <div class="mt-3">
      <h3 class="text-xs text-g-600">沟通轮次</h3>
      <ol v-if="roundNodes.length" class="mt-1 flex items-center gap-1 flex-wrap" data-testid="case-flow-rounds">
        <template v-for="(node, index) in roundNodes" :key="node.key">
          <li
            class="text-xs px-2 py-1 rounded border flex items-center gap-1"
            :class="node.classes"
            data-testid="case-flow-round"
            :data-round-no="node.roundNo"
            :data-state="node.state"
            :data-current="node.isCurrent ? 'true' : undefined"
          >
            <span>第 {{ node.roundNo }} 轮</span>
            <span class="opacity-80">{{ node.statusText }}</span>
            <span v-if="node.isCurrent" class="text-[10px] px-1 rounded bg-white/25">当前</span>
          </li>
          <li
            v-if="index < roundNodes.length - 1"
            class="text-xs px-0.5 select-none text-g-600"
            data-testid="case-flow-connector"
            aria-hidden="true"
          >
            →
          </li>
        </template>
      </ol>
      <p v-else class="mt-1 text-xs text-g-600" data-testid="case-flow-rounds-empty">尚未开始沟通</p>
    </div>
  </section>
</template>
