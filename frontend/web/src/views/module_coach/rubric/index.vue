<!--
  方法论查看 —— 当前生效快照（只读）+ 版本列表

  语义要点：
  - 维度带权重与出处（AI 的每条判断都要能回引到方法论原文出处）。
  - 发布方法论是管理员专属动作，本页只读，不提供发布入口。
-->
<template>
  <div class="p-4 flex flex-col gap-4">
    <header class="flex items-start justify-between gap-2 flex-wrap">
      <div>
        <h1 class="text-sm font-medium">方法论查看</h1>
        <p v-if="snapshot" class="mt-1 text-xs text-g-600" data-testid="rubric-summary">
          场景 {{ snapshot.scene ?? "—" }} · 版本 v{{ snapshot.version ?? "—" }} · 指纹
          {{ snapshot.checksum || "—" }}
        </p>
      </div>
      <div class="flex gap-2 items-center">
        <label class="flex items-center gap-1 text-xs">
          <span>场景</span>
          <select
            v-model="scene"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="rubric-scene"
          >
            <option value="resume">resume</option>
            <option value="call">call</option>
          </select>
        </label>
        <button
          type="button"
          class="px-3 py-1 rounded border border-(--default-border) text-xs"
          :disabled="loading"
          @click="loadAll"
        >
          刷新
        </button>
      </div>
    </header>

    <p v-if="errorMsg" class="text-xs text-danger" role="alert" data-testid="rubric-error">
      {{ errorMsg }}
    </p>
    <p v-if="loading" class="text-xs text-g-600">正在加载方法论…</p>

    <section class="p-4 rounded-lg bg-(--default-box-color) border border-(--default-border)">
      <h2 class="text-sm font-medium mb-2">当前生效维度</h2>
      <table class="w-full text-xs" data-testid="rubric-dimension-table">
        <thead>
          <tr class="text-left text-g-600">
            <th class="py-1">维度标识</th>
            <th class="py-1">维度名称</th>
            <th class="py-1">权重</th>
            <th class="py-1">评判标准</th>
            <th class="py-1">方法论出处</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="dim in snapshot?.dimensions ?? []"
            :key="dim.key"
            class="border-t border-(--default-border)"
            data-testid="rubric-dimension-row"
          >
            <td class="py-1">{{ dim.key }}</td>
            <td class="py-1">{{ dim.name }}</td>
            <td class="py-1">{{ dim.weight }}</td>
            <td class="py-1">
              <ul class="flex flex-col gap-1">
                <li v-for="criterion in dim.criteria ?? []" :key="criterion.level">
                  {{ criterion.level }} 分 · {{ criterion.desc }}
                </li>
              </ul>
            </td>
            <td class="py-1">{{ dim.source_ref }}</td>
          </tr>
          <tr v-if="!snapshot && !loading">
            <td colspan="5" class="py-3 text-g-600">该场景暂无可用的方法论</td>
          </tr>
        </tbody>
      </table>
    </section>

    <section class="p-4 rounded-lg bg-(--default-box-color) border border-(--default-border)">
      <h2 class="text-sm font-medium mb-2">版本列表</h2>
      <table class="w-full text-xs" data-testid="rubric-version-table">
        <thead>
          <tr class="text-left text-g-600">
            <th class="py-1">版本</th>
            <th class="py-1">状态</th>
            <th class="py-1">文件</th>
            <th class="py-1">指纹</th>
            <th class="py-1">发布时间</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in versions"
            :key="`${row.scene ?? ''}-${row.version ?? 0}`"
            class="border-t border-(--default-border)"
          >
            <td class="py-1">v{{ row.version }}</td>
            <td class="py-1">{{ row.status === 1 ? "生效" : "历史" }}</td>
            <td class="py-1">{{ row.file_path || "—" }}</td>
            <td class="py-1">{{ row.checksum || "—" }}</td>
            <td class="py-1">{{ row.published_at || "—" }}</td>
          </tr>
          <tr v-if="!versions.length && !loading">
            <td colspan="5" class="py-3 text-g-600">暂无版本记录</td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>

<script setup lang="ts">
import RubricAPI, {
  type RubricSnapshotTable,
  type RubricVersionTable,
} from "@/api/module_coach/rubric";

const scene = ref("resume");
const snapshot = ref<RubricSnapshotTable | null>(null);
const versions = ref<RubricVersionTable[]>([]);
const loading = ref(false);
const errorMsg = ref("");

function readableError(err: unknown, fallback: string): string {
  const raw = err instanceof Error ? err.message : String(err ?? "");
  return raw || fallback;
}

async function loadAll(): Promise<void> {
  loading.value = true;
  errorMsg.value = "";
  try {
    const [current, list] = await Promise.all([
      RubricAPI.currentRubric(scene.value),
      RubricAPI.listRubric({ page_no: 1, page_size: 50, scene: scene.value }),
    ]);
    snapshot.value = current.data.data;
    versions.value = list.data.data.items ?? [];
  } catch (err) {
    errorMsg.value = readableError(err, "方法论加载失败");
  } finally {
    loading.value = false;
  }
}

watch(scene, () => {
  void loadAll();
});

onMounted(() => {
  void loadAll();
});
</script>
