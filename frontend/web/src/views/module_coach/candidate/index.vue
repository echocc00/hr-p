<!--
  方法论修订候选 —— 展示系统根据历史审核结果派生的修订建议

  语义要点（裁决 P）：
  `suggestion` 是**系统派生的修订说明**（零用户输入），**不是**猎头写的审核备注 ——
  所以页面文案不得写成「猎头的理由 / 不采纳理由」。猎头的原话在工作台里
  （GET /coach/feedback/list）。
-->
<template>
  <div class="p-4 flex flex-col gap-4">
    <header class="flex items-start justify-between gap-2 flex-wrap">
      <div>
        <h1 class="text-sm font-medium">方法论修订候选</h1>
        <p class="mt-1 text-xs text-g-600">
          候选由系统根据历史审核结果自动派生，仅作提示；是否修订方法论由管理员决定。
        </p>
      </div>
      <button
        type="button"
        class="px-3 py-1 rounded border border-(--default-border) text-xs"
        :disabled="loading"
        @click="loadCandidates"
      >
        刷新
      </button>
    </header>

    <p v-if="errorMsg" class="text-xs text-danger" role="alert" data-testid="candidate-error">
      {{ errorMsg }}
    </p>
    <p v-if="loading" class="text-xs text-g-600">正在加载候选…</p>

    <section class="p-4 rounded-lg bg-(--default-box-color) border border-(--default-border)">
      <table class="w-full text-xs" data-testid="candidate-table">
        <thead>
          <tr class="text-left text-g-600">
            <th class="py-1">方法论维度</th>
            <th class="py-1">方法论出处</th>
            <th class="py-1">被否漏洞数</th>
            <th class="py-1">状态</th>
            <th class="py-1">系统派生的修订说明</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in candidates"
            :key="`${row.scene ?? ''}-${row.dimension_key ?? ''}`"
            class="border-t border-(--default-border)"
            data-testid="candidate-row"
          >
            <td class="py-1" data-testid="candidate-dimension">
              {{ row.dimension_name || row.dimension_key }}
            </td>
            <td class="py-1">{{ row.source_ref || "—" }}</td>
            <td class="py-1" data-testid="candidate-evidence-count">
              {{ row.evidence_count ?? 0 }}
            </td>
            <td class="py-1">{{ statusText(row.status) }}</td>
            <td class="py-1">{{ row.suggestion || "—" }}</td>
          </tr>
          <tr v-if="!candidates.length && !loading">
            <td colspan="5" class="py-3 text-g-600">暂无修订候选</td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>

<script setup lang="ts">
import CandidateAPI, { type CandidateTable } from "@/api/module_coach/candidate";

/** 候选状态：0 待审 1 已采纳 2 已驳回 */
const STATUS_TEXT: string[] = ["待审", "已采纳", "已驳回"];

const candidates = ref<CandidateTable[]>([]);
const loading = ref(false);
const errorMsg = ref("");

function statusText(status?: number): string {
  return STATUS_TEXT[status ?? 0] ?? "未知";
}

function readableError(err: unknown, fallback: string): string {
  const raw = err instanceof Error ? err.message : String(err ?? "");
  return raw || fallback;
}

async function loadCandidates(): Promise<void> {
  loading.value = true;
  errorMsg.value = "";
  try {
    const res = await CandidateAPI.listCandidates("resume");
    candidates.value = res.data.data ?? [];
  } catch (err) {
    errorMsg.value = readableError(err, "候选列表加载失败");
  } finally {
    loading.value = false;
  }
}

onMounted(() => {
  void loadCandidates();
});
</script>
