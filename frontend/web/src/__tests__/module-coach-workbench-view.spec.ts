/**
 * 员工岗位工作台**页面** —— 前端行为守护
 *
 * 覆盖四件事（页面只引用底座已有组件：FaStatCard / FaEcharts / FaTimelineListCard）：
 *
 * 1. 四张待办卡（待诊断 / 待审核 / 待准备 / 待跟进）—— 标签与数值都来自后端聚合；
 * 2. 阶段分布 —— 图表拿到的是后端给的阶段计数（前端不自己算）；
 * 3. 最近事件流 —— 后端事件映射成时间轴条目（时间 + 人话摘要）；
 * 4. 案件列表入口 —— 点案件按 ID 拉案件详情（轮次 / 沟通 / 事件）。
 *
 * 单独成文件（不与角色化菜单用例放一起）：页面视图文件在实现之前不存在，
 * 字面量动态导入会在**转换期**让整个文件收集失败 —— 那样菜单用例的
 * 断言级红信号会被一起吃掉。
 */
import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  summary: vi.fn(),
  caseDetail: vi.fn(),
}));

// jsdom 没有 matchMedia —— 应用配置（src/config/setting.ts）在**模块加载期**就读它，
// 故补桩必须早于任何 import（vi.hoisted 在 import 之前执行）。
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
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }),
  });
});

/** 后端聚合结果（形状与 `api/module_coach/workbench.ts` 的契约一致） */
const SUMMARY = {
  todo: { diagnose: 3, review: 2, prep: 1, followup: 4 },
  by_stage: { "0": 1, "1": 2, "2": 0, "3": 0, "4": 0, "5": 0 },
  recent_events: [
    {
      id: 11,
      case_id: 7,
      case_name: "张三",
      event_type: "case.stage_changed",
      occurred_at: "2026-11-26 10:00:00",
    },
    {
      id: 12,
      case_id: 8,
      case_name: "李四",
      event_type: "diagnosis.completed",
      occurred_at: "2026-11-26 11:30:00",
    },
  ],
  cases: [
    { id: 7, name: "张三", stage: 1, round_count: 2 },
    { id: 8, name: "李四", stage: 2, round_count: 0 },
  ],
};

describe("员工工作台页面", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.summary.mockResolvedValue({ data: { data: SUMMARY } });
    mocks.caseDetail.mockResolvedValue({
      data: {
        data: {
          case: { id: 7, name: "张三", stage: 1 },
          events: [],
          rounds: [{ id: 21, round_no: 1, status: 1, goal: "对齐岗位画像" }],
          communications: [],
        },
      },
    });
  });

  it("渲染四张待办卡、阶段分布、最近事件流与案件列表入口", async () => {
    vi.doMock("@/api/module_coach/workbench", () => ({
      default: { summary: mocks.summary, caseDetail: mocks.caseDetail },
    }));
    // 工作台页现在会 import 案件 API（建档用）→ 真实模块会把底座 `@utils` 桶文件
    // 拉进来，触发 `config/index → fastEnter → @utils → … → config/index` 的
    // **既有循环导入**（jsdom 下 WEB_LINKS 此刻还没导出 → 读 .DOCS 报 undefined）。
    // 与本文件既有做法一致：API 模块一律给桩。
    vi.doMock("@/api/module_coach/case", () => ({
      default: { createCase: vi.fn() },
    }));
    // ECharts 在 jsdom 里没有画布尺寸 → 用桩替掉，只校验「喂给图表的数据」
    vi.doMock("@/components/charts/fa-echarts/index.vue", () => ({
      default: {
        name: "FaEcharts",
        props: ["options"],
        template: '<div data-testid="workbench-stage-chart" />',
      },
    }));

    const { default: WorkbenchView } = await import("@/views/module_coach/workbench/index.vue");
    const wrapper = mount(WorkbenchView, {
      global: {
        stubs: {
          ElScrollbar: true,
          ElTimeline: { template: "<div><slot /></div>" },
          ElTimelineItem: { template: "<div><slot /></div>" },
        },
      },
    });
    await flushPromises();

    // ① 四张待办卡：标签与数值都来自后端聚合
    expect(wrapper.find('[data-testid="workbench-todo-diagnose"]').text()).toContain("待诊断");
    expect(wrapper.find('[data-testid="workbench-todo-diagnose"]').text()).toContain("3");
    expect(wrapper.find('[data-testid="workbench-todo-review"]').text()).toContain("待审核");
    expect(wrapper.find('[data-testid="workbench-todo-prep"]').text()).toContain("待准备");
    expect(wrapper.find('[data-testid="workbench-todo-followup"]').text()).toContain("待跟进");

    // ② 阶段分布：图表拿到的是后端给的阶段计数
    const chart = wrapper.findComponent({ name: "FaEcharts" });
    expect(chart.exists()).toBe(true);
    const options = chart.props("options") as { series?: Array<{ data?: unknown[] }> };
    expect(options.series?.[0]?.data).toEqual([1, 2, 0, 0, 0, 0]);

    // ③ 最近事件流：后端事件映射成时间轴条目
    const timeline = wrapper.findComponent({ name: "FaTimelineListCard" });
    expect(timeline.exists()).toBe(true);
    const list = timeline.props("list") as Array<{ time: string; content: string }>;
    expect(list).toHaveLength(2);
    expect(list[0]?.time).toBe("2026-11-26 10:00:00");
    expect(list[0]?.content).toContain("张三");

    // ④ 案件列表入口：点案件拉详情
    const entries = wrapper.findAll('[data-testid="workbench-case-entry"]');
    expect(entries).toHaveLength(2);

    // ④-1 「沟通轮次」列：顾问在工作台上直接看得到这个人聊了几轮
    const roundCounts = wrapper.findAll('[data-testid="workbench-round-count"]');
    expect(roundCounts).toHaveLength(2);
    expect(roundCounts[0]?.text()).toContain("2 轮");
    expect(roundCounts[1]?.text()).toContain("0 轮");

    await entries[0]?.trigger("click");
    await flushPromises();

    expect(mocks.caseDetail).toHaveBeenCalledWith(7);
    expect(wrapper.find('[data-testid="workbench-case-detail"]').text()).toContain("对齐岗位画像");
  });
});
