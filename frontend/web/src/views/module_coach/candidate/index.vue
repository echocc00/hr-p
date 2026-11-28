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
          <br />
          默认只列「待审与已采纳」；已驳回的不再占清单（可在筛选里查回）。
        </p>
      </div>
      <div class="flex gap-2 items-center">
        <label class="flex items-center gap-1 text-xs">
          <span>状态</span>
          <select
            v-model="statusFilter"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="candidate-status-filter"
            @change="loadCandidates"
          >
            <option v-for="option in STATUS_OPTIONS" :key="option.value" :value="option.value">
              {{ option.label }}
            </option>
          </select>
        </label>
        <button
          type="button"
          class="px-3 py-1 rounded border border-(--default-border) text-xs"
          :disabled="loading"
          @click="loadCandidates"
        >
          刷新
        </button>
      </div>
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
            <th class="py-1">猎头原话</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in candidates"
            :key="row.id ?? `${row.scene ?? ''}-${row.dimension_key ?? ''}`"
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
            <td class="py-1">
              <button
                type="button"
                class="px-2 py-1 rounded border border-(--default-border) text-xs"
                :disabled="row.id === undefined || row.id === null"
                data-testid="candidate-evidence-button"
                @click="toggleEvidence(row)"
              >
                查看
              </button>
            </td>
          </tr>
          <tr v-if="!candidates.length && !loading">
            <td colspan="6" class="py-3 text-g-600">暂无修订候选</td>
          </tr>
        </tbody>
      </table>

      <!-- 猎头原话（A2）：原话只留在案件维度的反馈里，候选清单不载用户自由文本（裁决 P） -->
      <div
        v-if="evidenceCandidateId !== null"
        class="mt-3 p-3 rounded border border-(--default-border)"
        data-testid="candidate-evidence-panel"
      >
        <div class="flex items-center justify-between gap-2">
          <h3 class="text-xs font-medium">猎头原话（该候选的证据）</h3>
          <button
            type="button"
            class="px-2 py-1 rounded border border-(--default-border) text-xs"
            data-testid="candidate-evidence-close"
            @click="closeEvidence"
          >
            关闭
          </button>
        </div>
        <p v-if="evidenceLoading" class="mt-2 text-xs text-g-600">正在加载原话…</p>
        <p v-else-if="evidenceError" class="mt-2 text-xs text-danger" data-testid="candidate-evidence-error">
          {{ evidenceError }}
        </p>
        <p v-else-if="!evidenceRows.length" class="mt-2 text-xs text-g-600">暂无原话证据</p>
        <ul v-else class="mt-2 space-y-1 text-xs">
          <li
            v-for="item in evidenceRows"
            :key="item.id ?? item.target_id"
            data-testid="candidate-evidence-item"
          >
            <span class="text-g-600">案件 {{ item.case_id ?? "—" }} · 漏洞 #{{ item.target_id }}：</span>
            <span>{{ item.reason || "（未填写理由）" }}</span>
          </li>
        </ul>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import CandidateAPI, { type CandidateStatusFilter, type CandidateTable } from "@/api/module_coach/candidate";
import RubricAPI, { type CandidateEvidenceTable } from "@/api/module_coach/rubric";

/** 候选状态：0 待审 1 已采纳 2 已驳回 */
const STATUS_TEXT: string[] = ["待审", "已采纳", "已驳回"];

/** 清单状态过滤（与后端 CandidateStatusFilter 逐字一致） */
const STATUS_OPTIONS: { value: CandidateStatusFilter; label: string }[] = [
  { value: "open", label: "默认（待审 + 已采纳）" },
  { value: "pending", label: "只看待审" },
  { value: "adopted", label: "只看已采纳" },
  { value: "rejected", label: "只看已驳回" },
  { value: "all", label: "全部" },
];

const candidates = ref<CandidateTable[]>([]);
const loading = ref(false);
const errorMsg = ref("");
const statusFilter = ref<CandidateStatusFilter>("open");

// 猎头原话（A2）：按需拉取，默认不展开
const evidenceRows = ref<CandidateEvidenceTable[]>([]);
const evidenceCandidateId = ref<number | null>(null);
const evidenceLoading = ref(false);
const evidenceError = ref("");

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
    const res = await CandidateAPI.listCandidates("resume", statusFilter.value);
    candidates.value = res.data.data ?? [];
  } catch (err) {
    errorMsg.value = readableError(err, "候选列表加载失败");
  } finally {
    loading.value = false;
  }
}

/**
 * 展开/收起某条候选的**猎头原话**（A2）
 *
 * 原话不在候选清单里（候选表不套 data_scope → 不载用户自由文本，裁决 P），
 * 这里**按需**去取：点一次取一次，再点一次收起。
 */
async function toggleEvidence(row: CandidateTable): Promise<void> {
  const id = row.id;
  if (id === undefined || id === null) return;
  if (evidenceCandidateId.value === id) {
    closeEvidence();
    return;
  }
  evidenceCandidateId.value = id;
  evidenceRows.value = [];
  evidenceError.value = "";
  evidenceLoading.value = true;
  errorMsg.value = "";
  try {
    const res = await RubricAPI.listCandidateEvidence(id);
    evidenceRows.value = res.data.data ?? [];
  } catch (err) {
    // 失败**不装作没有证据**：页面顶部给错误，面板里也给一句说明
    errorMsg.value = readableError(err, "读取原话失败");
    evidenceError.value = "原话读取失败，请稍后重试";
  } finally {
    evidenceLoading.value = false;
  }
}

function closeEvidence(): void {
  evidenceCandidateId.value = null;
  evidenceRows.value = [];
  evidenceError.value = "";
}

onMounted(() => {
  void loadCandidates();
});
</script>
