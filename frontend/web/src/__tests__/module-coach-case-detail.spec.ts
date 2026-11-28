/**
 * coach 案件详情（时间轴 + 沟通轮次）+ 案件列表入口 —— 前端页面的行为守护
 *
 * 覆盖六件事：
 * 1. 页面按路由里的案件 ID 拉时间轴，事件按「时间 + 类型 + payload 摘要」渲染；
 * 2. 阶段变更事件给出**人能看懂**的摘要（「待筛 → 待沟通」而不是 from=0, to=1）；
 * 3. 空时间轴给出明确提示（不是白屏）；
 * 4. **案件列表存在指向详情的入口**（修复轮 1 · D-2：动态路由由后端菜单驱动，
 *    没有入口 → 详情页在真实应用里打不开）；
 * 5. **列表只展示后端给的合法去向**（修复轮 1 · D-3：前端不再用 `(stage + 1) % 6`
 *    猜下一步 —— 猜法在「已流失」这种终态上会发出必然被拒的请求）；
 * 6. **沟通轮次区块**：每轮展开显示该轮目标、状态与该轮的沟通记录（Task 2）。
 */
import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

const mocks = vi.hoisted(() => ({
  detailCase: vi.fn(),
  timeline: vi.fn(),
  listCase: vi.fn(),
  updateCaseStage: vi.fn(),
  listRounds: vi.fn(),
  listCommunications: vi.fn(),
  listRecordings: vi.fn(),
}));

vi.mock("@/api/module_coach/case", () => ({
  default: {
    detailCase: mocks.detailCase,
    timeline: mocks.timeline,
    listCase: mocks.listCase,
    updateCaseStage: mocks.updateCaseStage,
    listRounds: mocks.listRounds,
    listCommunications: mocks.listCommunications,
  },
}));

// 案件列表页还会 import 这两个模块（即使本用例不触发它们，也得给桩）
vi.mock("@/api/module_coach/diagnosis", () => ({
  default: { runDiagnosis: vi.fn() },
}));

vi.mock("@/api/module_coach/resume", () => ({
  default: { listResume: vi.fn(), uploadResume: vi.fn() },
}));

// 档案页现在还有「聊天记录材料」区块（Stage 2）—— 也要给桩
vi.mock("@/api/module_coach/recording", () => ({
  default: {
    listRecordings: mocks.listRecordings,
    uploadRecording: vi.fn(),
    confirmRecording: vi.fn(),
  },
}));

import CaseDetail from "@/views/module_coach/case/detail.vue";
import CaseList from "@/views/module_coach/case/index.vue";

const CASE = {
  id: 7,
  name: "张三",
  job_title: "后端工程师",
  job_company: "某公司",
  stage: 1,
};

const EVENTS = [
  {
    id: 1,
    case_id: 7,
    event_type: "case.stage_changed",
    payload: { from: 0, to: 1 },
    actor_id: 3,
    occurred_at: "2026-11-26 10:00:00",
  },
  {
    id: 2,
    case_id: 7,
    event_type: "diagnosis.completed",
    payload: { report_id: 42, rubric_version: 3 },
    actor_id: 3,
    occurred_at: "2026-11-26 11:30:00",
  },
];

/** 案件列表：一条有合法去向、一条已流失（终态）；「沟通轮次」列取后端的 round_count */
const CASES = [
  { id: 7, name: "张三", stage: 0, allowed_next_stages: [1, 5], round_count: 2 },
  { id: 8, name: "李四", stage: 5, allowed_next_stages: [], round_count: 0 },
];

/** 沟通轮次：第 1 轮沟通中、第 2 轮已复盘 */
const ROUNDS = [
  {
    id: 11,
    case_id: 7,
    round_no: 1,
    status: 1,
    goal: "对齐岗位画像",
    summary: null,
    started_at: "2026-11-26 10:00:00",
    ended_at: null,
  },
  {
    id: 12,
    case_id: 7,
    round_no: 2,
    status: 2,
    goal: "打磨简历第 2 版",
    summary: "候选人认可改写方案",
    started_at: "2026-11-26 14:00:00",
    ended_at: "2026-11-26 15:00:00",
  },
];

/** 沟通记录：两条分别挂在两轮上 */
const COMMUNICATIONS = [
  {
    id: 21,
    case_id: 7,
    round_id: 11,
    kind: 0,
    goal: "对齐岗位画像",
    discussed: "候选人关注面试官提问方式",
    concerns: "担心项目深度不够",
    outcome: "约下周复盘",
    next_action: "改写项目描述",
  },
  {
    id: 22,
    case_id: 7,
    round_id: 12,
    kind: 0,
    goal: "打磨简历第 2 版",
    discussed: "认可改写方案",
    concerns: null,
    outcome: null,
    next_action: null,
  },
];

async function mountPage() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/coach/case/detail", component: { template: "<div />" } }],
  });
  await router.push("/coach/case/detail?id=7");
  await router.isReady();

  const wrapper = mount(CaseDetail, { global: { plugins: [router] } });
  await flushPromises();
  return wrapper;
}

async function mountList() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/coach/case", component: { template: "<div />" } },
      { path: "/coach/detail", component: { template: "<div />" } },
    ],
  });
  await router.push("/coach/case");
  await router.isReady();

  const wrapper = mount(CaseList, { global: { plugins: [router] } });
  await flushPromises();
  return { wrapper, router };
}

describe("coach 案件详情（时间轴）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.detailCase.mockResolvedValue({ data: { data: CASE } });
    mocks.timeline.mockResolvedValue({ data: { data: EVENTS } });
    mocks.listRounds.mockResolvedValue({ data: { data: ROUNDS } });
    mocks.listCommunications.mockResolvedValue({ data: { data: COMMUNICATIONS } });
    mocks.listRecordings.mockResolvedValue({ data: { data: [] } });
  });

  it("按案件 ID 拉时间轴并渲染事件行", async () => {
    const wrapper = await mountPage();

    expect(mocks.timeline).toHaveBeenCalledWith(7);
    expect(mocks.detailCase).toHaveBeenCalledWith(7);
    expect(wrapper.findAll('[data-testid="case-event-row"]')).toHaveLength(2);
    expect(wrapper.text()).toContain("case.stage_changed");
    expect(wrapper.text()).toContain("diagnosis.completed");
    // 案件本身的信息也在页面上
    expect(wrapper.text()).toContain("张三");
  });

  it("事件行显示发生时间与可读的 payload 摘要", async () => {
    const wrapper = await mountPage();

    const texts = wrapper.findAll('[data-testid="case-event-row"]').map((row) => row.text());
    expect(texts[0] ?? "").toContain("2026-11-26 10:00:00");
    // 阶段变更 → 人话（「待筛 → 待沟通」），不是 from=0 / to=1
    expect(texts[0] ?? "").toContain("待筛 → 待沟通");
    // 其余事件 → 键值摘要
    expect(texts[1] ?? "").toContain("report_id=42");
    expect(texts[1] ?? "").toContain("rubric_version=3");
  });

  it("空时间轴给出明确提示，不留白屏", async () => {
    mocks.timeline.mockResolvedValue({ data: { data: [] } });

    const wrapper = await mountPage();

    expect(wrapper.find('[data-testid="case-timeline-empty"]').exists()).toBe(true);
    expect(wrapper.findAll('[data-testid="case-event-row"]')).toHaveLength(0);
  });
});

describe("coach 案件详情 —— 沟通轮次区块（Task 2）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.detailCase.mockResolvedValue({ data: { data: CASE } });
    mocks.timeline.mockResolvedValue({ data: { data: EVENTS } });
    mocks.listRounds.mockResolvedValue({ data: { data: ROUNDS } });
    mocks.listCommunications.mockResolvedValue({ data: { data: COMMUNICATIONS } });
    mocks.listRecordings.mockResolvedValue({ data: { data: [] } });
  });

  it("按案件 ID 拉轮次与沟通记录，每轮显示目标、状态与该轮沟通内容", async () => {
    const wrapper = await mountPage();

    expect(mocks.listRounds).toHaveBeenCalledWith(7);
    expect(mocks.listCommunications).toHaveBeenCalledWith(7);

    const items = wrapper.findAll('[data-testid="case-round-item"]');
    expect(items).toHaveLength(2);

    // 第 1 轮：轮次序号、状态、目标 + 该轮的沟通记录
    expect(items[0]?.text()).toContain("第 1 轮");
    expect(items[0]?.text()).toContain("沟通中");
    expect(items[0]?.text()).toContain("对齐岗位画像");
    expect(items[0]?.text()).toContain("候选人关注面试官提问方式");
    expect(items[0]?.text()).toContain("担心项目深度不够");

    // 第 2 轮：状态与小结
    expect(items[1]?.text()).toContain("第 2 轮");
    expect(items[1]?.text()).toContain("已复盘");
    expect(items[1]?.text()).toContain("候选人认可改写方案");
  });

  it("没有轮次时给出明确提示，不留白屏", async () => {
    mocks.listRounds.mockResolvedValue({ data: { data: [] } });
    mocks.listCommunications.mockResolvedValue({ data: { data: [] } });

    const wrapper = await mountPage();

    expect(wrapper.find('[data-testid="case-rounds-empty"]').exists()).toBe(true);
    expect(wrapper.findAll('[data-testid="case-round-item"]')).toHaveLength(0);
  });

  it("轮次数显式写出来：使用者一眼知道已经聊了几轮", async () => {
    const wrapper = await mountPage();
    expect(wrapper.find('[data-testid="case-round-count"]').text()).toContain("2 轮");

    mocks.listRounds.mockResolvedValue({ data: { data: [] } });
    const empty = await mountPage();
    expect(empty.find('[data-testid="case-round-count"]').text()).toContain("0 轮");
  });
});

describe("coach 案件列表 —— 详情入口与阶段流转（D-2 / D-3）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.listCase.mockResolvedValue({
      data: { data: { items: CASES, total: CASES.length, page_no: 1, page_size: 10 } },
    });
    mocks.updateCaseStage.mockResolvedValue({
      data: { data: { ...CASES[0], stage: 1, allowed_next_stages: [2, 5] } },
    });
  });

  it("每行都有指向详情的入口，点击跳到 /coach/detail?id=<caseId>", async () => {
    const { wrapper, router } = await mountList();

    const entries = wrapper.findAll('[data-testid="case-detail-entry"]');
    expect(entries.length).toBe(CASES.length);

    await entries[0]?.trigger("click");
    await flushPromises();

    expect(router.currentRoute.value.path).toBe("/coach/detail");
    expect(router.currentRoute.value.query.id).toBe("7");
  });

  it("只展示后端给的合法去向，不自己猜下一步", async () => {
    const { wrapper } = await mountList();

    // 只有「有合法去向」的那一行渲染流转控件；已流失（终态）那行没有
    const selects = wrapper.findAll('[data-testid="case-stage-select"]');
    expect(selects).toHaveLength(1);

    const options = selects[0]?.findAll("option").map((option) => option.text()) ?? [];
    expect(options).toEqual(["流转阶段…", "待沟通", "已流失"]);
  });

  it("选择合法去向时按后端给的目标阶段提交", async () => {
    const { wrapper } = await mountList();

    const select = wrapper.find('[data-testid="case-stage-select"]');
    await select.setValue("5");
    await flushPromises();

    expect(mocks.updateCaseStage).toHaveBeenCalledTimes(1);
    expect(mocks.updateCaseStage).toHaveBeenCalledWith(7, { stage: 5 });
  });

  it("列表上直接看得到「沟通轮次」（猎头不用点进详情才知道聊了几轮）", async () => {
    const { wrapper } = await mountList();

    const counts = wrapper.findAll('[data-testid="case-round-count"]');
    expect(counts).toHaveLength(CASES.length);
    expect(counts[0]?.text()).toContain("2 轮");
    expect(counts[1]?.text()).toContain("0 轮");
  });
});

describe("coach 案件详情 —— 案件 ID 变化时必须重新加载（KeepAlive 复用实例）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.detailCase.mockResolvedValue({ data: { data: CASE } });
    mocks.timeline.mockResolvedValue({ data: { data: EVENTS } });
    mocks.listRounds.mockResolvedValue({ data: { data: ROUNDS } });
    mocks.listCommunications.mockResolvedValue({ data: { data: COMMUNICATIONS } });
    mocks.listRecordings.mockResolvedValue({ data: { data: [] } });
  });

  it("路由里的案件 ID 变了就重新拉数据，不显示上一个案件的内容", async () => {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: "/coach/detail", component: { template: "<div />" } }],
    });
    await router.push("/coach/detail?id=7");
    await router.isReady();

    const wrapper = mount(CaseDetail, { global: { plugins: [router] } });
    await flushPromises();
    expect(mocks.detailCase).toHaveBeenCalledWith(7);
    expect(wrapper.text()).toContain("张三");

    // 切到另一个案件：KeepAlive 的缓存键是**叶子 path**（`detail`），
    // query 变化**不新建实例** → 组件不会重新挂载 → `onMounted` 里的加载不会再跑。
    mocks.detailCase.mockResolvedValue({ data: { data: { ...CASE, id: 8, name: "李四" } } });
    await router.push("/coach/detail?id=8");
    await flushPromises();

    expect(mocks.detailCase).toHaveBeenCalledWith(8);
    expect(wrapper.text()).toContain("李四");
    expect(wrapper.text()).not.toContain("张三");
  });
});
