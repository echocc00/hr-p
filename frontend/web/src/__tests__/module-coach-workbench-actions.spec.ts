/**
 * 员工岗位工作台 —— **能开工**的行为守护（Task 4）
 *
 * 背景：顾问的落地页此前是**纯看板** —— 四张待办卡不可点、没有建档入口、
 * 案件行只能拉一份只读详情。结果就是「页面打开了，但没法干活」。
 *
 * 本文件钉住三件事：
 *
 * 1. **新建档案**：工作台上直接建档（建完落到档案页）；
 * 2. **待办卡可下钻**：点「待诊断」等卡片 → 跳到案件列表并**带上这批案件的 id**
 *    （id 由后端给出，前端不自己推断哪些案件算待诊断）；
 * 3. **案件行直达档案**：点「查看档案」→ 跳 /coach/detail?id=<caseId>。
 */
import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

const mocks = vi.hoisted(() => ({
  summary: vi.fn(),
  caseDetail: vi.fn(),
  createCase: vi.fn(),
}));

vi.mock("@/api/module_coach/workbench", () => ({
  default: { summary: mocks.summary, caseDetail: mocks.caseDetail },
}));

vi.mock("@/api/module_coach/case", () => ({
  default: { createCase: mocks.createCase },
}));

// ECharts 在 jsdom 里没有画布尺寸 → 用桩替掉（与既有工作台用例同一做法）
vi.mock("@/components/charts/fa-echarts/index.vue", () => ({
  default: {
    name: "FaEcharts",
    props: ["options"],
    template: '<div data-testid="workbench-stage-chart" />',
  },
}));

// jsdom 没有 matchMedia —— 应用配置在模块加载期就读它，补桩必须早于 import
vi.hoisted(() => {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: (query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }),
  });
});

import WorkbenchView from "@/views/module_coach/workbench/index.vue";

/** 后端聚合结果（含待办的案件 id 列表 —— Task 4 新增） */
const SUMMARY = {
  todo: {
    diagnose: 2,
    review: 1,
    prep: 0,
    followup: 0,
    case_ids: {
      diagnose: [7, 8],
      review: [9],
      prep: [],
      followup: [],
    },
  },
  by_stage: { "0": 2, "1": 1, "2": 0, "3": 0, "4": 0, "5": 0 },
  recent_events: [],
  cases: [
    { id: 7, name: "张三", stage: 0 },
    { id: 9, name: "李四", stage: 1 },
  ],
  total_cases: 2,
};

async function mountPage() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/coach/case", component: { template: "<div />" } },
      { path: "/coach/detail", component: { template: "<div />" } },
    ],
  });
  await router.push("/coach/workbench");
  await router.isReady();

  const wrapper = mount(WorkbenchView, {
    global: {
      plugins: [router],
      stubs: {
        ElScrollbar: true,
        ElTimeline: { template: "<div><slot /></div>" },
        ElTimelineItem: { template: "<div><slot /></div>" },
      },
    },
  });
  await flushPromises();
  return { wrapper, router };
}

describe("工作台 —— 新建档案入口", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.summary.mockResolvedValue({ data: { data: SUMMARY } });
    mocks.createCase.mockResolvedValue({ data: { data: { id: 99, name: "新客户" } } });
  });

  it("工作台上能直接新建档案，建完落到档案页", async () => {
    const { wrapper, router } = await mountPage();

    await wrapper.find('[data-testid="workbench-new-case"]').trigger("click");
    await flushPromises();

    const nameInput = wrapper.find('[data-testid="new-case-name"]');
    expect(nameInput.exists()).toBe(true);
    await nameInput.setValue("新客户");

    await wrapper.find('[data-testid="new-case-form"]').trigger("submit");
    await flushPromises();

    expect(mocks.createCase).toHaveBeenCalledTimes(1);
    const body = mocks.createCase.mock.calls[0]?.[0];
    expect(body?.name).toBe("新客户");

    expect(router.currentRoute.value.path).toBe("/coach/detail");
    expect(router.currentRoute.value.query.id).toBe("99");
  });

  it("姓名为空时不发请求", async () => {
    const { wrapper } = await mountPage();

    await wrapper.find('[data-testid="workbench-new-case"]').trigger("click");
    await flushPromises();
    await wrapper.find('[data-testid="new-case-form"]').trigger("submit");
    await flushPromises();

    expect(mocks.createCase).not.toHaveBeenCalled();
    expect(wrapper.find('[data-testid="workbench-error"]').exists()).toBe(true);
  });
});

describe("工作台 —— 待办卡可下钻、案件行可直达档案", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.summary.mockResolvedValue({ data: { data: SUMMARY } });
  });

  it("点待办卡跳到案件列表，并带上后端给的那批案件 id", async () => {
    const { wrapper, router } = await mountPage();

    await wrapper.find('[data-testid="workbench-todo-diagnose"]').trigger("click");
    await flushPromises();

    expect(router.currentRoute.value.path).toBe("/coach/case");
    expect(router.currentRoute.value.query.ids).toBe("7,8");
  });

  it("案件行有「查看档案」入口，跳到档案页", async () => {
    const { wrapper, router } = await mountPage();

    const entries = wrapper.findAll('[data-testid="workbench-open-case"]');
    expect(entries.length).toBeGreaterThan(0);

    await entries[0]?.trigger("click");
    await flushPromises();

    expect(router.currentRoute.value.path).toBe("/coach/detail");
    expect(router.currentRoute.value.query.id).toBe("7");
  });
});
