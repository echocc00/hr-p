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
  createCommunication: vi.fn(),
  createRound: vi.fn(),
  listRecordings: vi.fn(),
  uploadRecording: vi.fn(),
  diagnoseChat: vi.fn(),
  judgeVerdict: vi.fn(),
  confirmVerdict: vi.fn(),
}));

vi.mock("@/api/module_coach/case", () => ({
  default: {
    detailCase: mocks.detailCase,
    timeline: mocks.timeline,
    listCase: mocks.listCase,
    updateCaseStage: mocks.updateCaseStage,
    listRounds: mocks.listRounds,
    listCommunications: mocks.listCommunications,
    createCommunication: mocks.createCommunication,
    createRound: mocks.createRound,
  },
}));

// 案件列表页还会 import 这两个模块（即使本用例不触发它们，也得给桩）
vi.mock("@/api/module_coach/diagnosis", () => ({
  default: { runDiagnosis: vi.fn(), diagnoseChat: mocks.diagnoseChat },
}));

// 面试结果判定：AI 判定（只给建议）+ 顾问确认（落库）—— 两步分开
// ⚠️ VERDICT_LABELS 在这里内联（不能用 importOriginal —— 真实模块会拉进 @utils 整条应用配置链，
// 测试环境起不来）。**必须与后端 VERDICT_LABELS 逐字一致**（后端那边的真值由 E2E 脚本守着）。
vi.mock("@/api/module_coach/verdict", () => ({
  default: { judge: mocks.judgeVerdict, confirm: mocks.confirmVerdict },
  VERDICT_LABELS: { success: "面试成功", unsuccess: "面试未成功", uncertain: "待定" },
}));

vi.mock("@/api/module_coach/resume", () => ({
  default: { listResume: vi.fn(), uploadResume: vi.fn() },
}));

// 档案页现在还有「聊天记录材料」区块（Stage 2）—— 也要给桩
vi.mock("@/api/module_coach/recording", () => ({
  default: {
    listRecordings: mocks.listRecordings,
    uploadRecording: mocks.uploadRecording,
    confirmRecording: vi.fn(),
  },
}));

// 首轮沟通面板（档案页新增页签）：同样给桩 —— 不 mock 会加载真实模块 → 拉进 @utils → 测试环境起不来
// （面板只在切到「首轮沟通」页签时才挂载，本文件不触发它的请求）
vi.mock("@/api/module_coach/firstcall", () => ({
  default: {
    listMaterials: vi.fn(),
    addMaterial: vi.fn(),
    deleteMaterial: vi.fn(),
    generateBrief: vi.fn(),
    listBriefs: vi.fn(),
    getBrief: vi.fn(),
    updateBrief: vi.fn(),
  },
  SOURCE_TYPE_OPTIONS: [],
  CREDIBILITY_OPTIONS: [],
  VERDICT_OPTIONS: [],
  STRENGTH_OPTIONS: [],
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

/**
 * 切到某个一级视图（阶段 / 沟通轮次 / 档案信息 / 材料）。
 *
 * 档案页现在是**四个同级视图**（用户 2026-12-01 决策）——
 * 跨轮次的东西各自独立成视图，属于某一轮的东西只在选中的那一轮里。
 */
async function switchView(
  wrapper: Awaited<ReturnType<typeof mountPage>>,
  key: "stage" | "rounds" | "profile" | "materials",
): Promise<void> {
  await wrapper.find(`[data-testid="case-view-tab-${key}"]`).trigger("click");
  await flushPromises();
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
    await switchView(wrapper, "stage");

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
    await switchView(wrapper, "stage");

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
    await switchView(wrapper, "stage");

    expect(wrapper.find('[data-testid="case-timeline-empty"]').exists()).toBe(true);
    expect(wrapper.findAll('[data-testid="case-event-row"]')).toHaveLength(0);
  });
});

describe("coach 案件详情 —— 案件流程图（两行流程链）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.detailCase.mockResolvedValue({ data: { data: CASE } });
    mocks.timeline.mockResolvedValue({ data: { data: EVENTS } });
    mocks.listRounds.mockResolvedValue({ data: { data: ROUNDS } });
    mocks.listCommunications.mockResolvedValue({ data: { data: COMMUNICATIONS } });
    mocks.listRecordings.mockResolvedValue({ data: { data: [] } });
  });

  it("页面顶部有流程图：阶段链 + 轮次链，一句话说清当前阶段与当前轮次", async () => {
    const wrapper = await mountPage();
    await switchView(wrapper, "stage");

    const flow = wrapper.find('[data-testid="case-progress-flow"]');
    expect(flow.exists()).toBe(true);

    // 阶段链：全部阶段名都在（后端口径 0–5）
    const stages = flow.findAll('[data-testid="case-flow-stage"]').map((node) => node.text());
    expect(stages).toEqual(["待筛", "待沟通", "辅导中", "已面试", "已成交", "已流失"]);

    // 当前阶段高亮（CASE.stage = 1 → 待沟通）
    const currentStage = flow.find('[data-testid="case-flow-stage"][data-state="current"]');
    expect(currentStage.text()).toBe("待沟通");

    // 轮次链：两轮都在，当前轮 = 轮次序号最大的那一轮（第 2 轮）
    const rounds = flow.findAll('[data-testid="case-flow-round"]');
    expect(rounds).toHaveLength(2);
    expect(rounds[0]?.text()).toContain("第 1 轮");
    expect(rounds[1]?.text()).toContain("第 2 轮");
    expect(flow.find('[data-testid="case-flow-round"][data-current="true"]').text()).toContain("第 2 轮");

    // 一句话结论
    expect(flow.find('[data-testid="case-flow-summary"]').text()).toBe("当前：待沟通 · 第 2 轮（已复盘）");
  });

  it("案件还没加载出来时不显示流程图（免得先闪一个假的「待筛」）", async () => {
    // 详情请求挂住 → 案件信息还没到
    mocks.detailCase.mockReturnValue(new Promise(() => {}));

    const wrapper = await mountPage();
    await switchView(wrapper, "stage");
    expect(wrapper.find('[data-testid="case-progress-flow"]').exists()).toBe(false);
  });

  it("案件还没开始沟通时，流程图明确写「尚未开始沟通」，不留白屏", async () => {
    mocks.listRounds.mockResolvedValue({ data: { data: [] } });
    mocks.listCommunications.mockResolvedValue({ data: { data: [] } });

    const wrapper = await mountPage();
    await switchView(wrapper, "stage");
    const flow = wrapper.find('[data-testid="case-progress-flow"]');

    expect(flow.find('[data-testid="case-flow-rounds-empty"]').exists()).toBe(true);
    expect(flow.find('[data-testid="case-flow-summary"]').text()).toBe("当前：待沟通 · 尚未开始沟通");
  });
});

describe("coach 案件详情 —— 轮次目标与记录目标重复", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.detailCase.mockResolvedValue({ data: { data: CASE } });
    mocks.timeline.mockResolvedValue({ data: { data: EVENTS } });
    mocks.listRounds.mockResolvedValue({ data: { data: ROUNDS } });
    mocks.listCommunications.mockResolvedValue({ data: { data: COMMUNICATIONS } });
    mocks.listRecordings.mockResolvedValue({ data: { data: [] } });
  });

  it("轮次目标与该轮记录目标重复时，只显示一次（保留轮次目标）", async () => {
    // 夹具里第 1 轮的 goal 与它那条沟通记录的 goal 是同一句「对齐岗位画像」
    const wrapper = await mountPage();
    await wrapper.find('[data-testid="case-round-tab-1"]').trigger("click");
    await flushPromises();

    const round = wrapper.find('[data-testid="case-active-round"]');
    const text = round?.text() ?? "";

    const occurrences = text.split("目标：").length - 1;
    expect(occurrences).toBe(1);
    expect(text).toContain("目标：对齐岗位画像");
  });

  it("轮次本身没有目标时，记录级目标照常显示（不吞信息）", async () => {
    mocks.listRounds.mockResolvedValue({ data: { data: [{ ...ROUNDS[0], goal: null }] } });

    const wrapper = await mountPage();
    const round = wrapper.find('[data-testid="case-active-round"]');

    expect(round?.text()).toContain("目标：对齐岗位画像");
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

  it("按案件 ID 拉轮次与沟通记录；当前轮显示自己的目标、状态与沟通内容", async () => {
    const wrapper = await mountPage();

    expect(mocks.listRounds).toHaveBeenCalledWith(7);
    expect(mocks.listCommunications).toHaveBeenCalledWith(7);

    // 轮次切换条：一轮一个入口
    const tabs = wrapper.findAll('[data-testid="case-round-tab-1"], [data-testid="case-round-tab-2"]');
    expect(tabs).toHaveLength(2);

    // 默认选中**最新一轮**（第 2 轮）—— 案件当前所在的位置
    expect(wrapper.find('[data-testid="case-round-tab-2"]').attributes("data-active")).toBe("true");
    const active = wrapper.find('[data-testid="case-active-round"]');
    expect(active.text()).toContain("第 2 轮");
    expect(active.text()).toContain("已复盘");
    expect(active.text()).toContain("候选人认可改写方案");
  });

  it("点第 1 轮 → 只显示第 1 轮的内容（第 2 轮的不出现）", async () => {
    const wrapper = await mountPage();

    await wrapper.find('[data-testid="case-round-tab-1"]').trigger("click");
    await flushPromises();

    const active = wrapper.find('[data-testid="case-active-round"]');
    expect(active.text()).toContain("第 1 轮");
    expect(active.text()).toContain("沟通中");
    expect(active.text()).toContain("对齐岗位画像");
    expect(active.text()).toContain("候选人关注面试官提问方式");
    expect(active.text()).toContain("担心项目深度不够");
    // 第 2 轮的内容**不出现**（点哪轮看哪轮）
    expect(active.text()).not.toContain("候选人认可改写方案");

    // 沟通记录条目也只有这一轮的
    const items = wrapper.findAll('[data-testid="case-communication-item"]');
    expect(items).toHaveLength(1);
    expect(items[0]?.text()).toContain("候选人关注面试官提问方式");
  });

  it("没有轮次时给出明确提示，不留白屏", async () => {
    mocks.listRounds.mockResolvedValue({ data: { data: [] } });
    mocks.listCommunications.mockResolvedValue({ data: { data: [] } });

    const wrapper = await mountPage();

    expect(wrapper.find('[data-testid="case-rounds-empty"]').exists()).toBe(true);
    expect(wrapper.findAll('[data-testid="case-round-tab-1"]')).toHaveLength(0);
  });

  it("轮次数显式写出来：使用者一眼知道已经聊了几轮", async () => {
    const wrapper = await mountPage();
    expect(wrapper.find('[data-testid="case-round-count"]').text()).toContain("2 轮");

    mocks.listRounds.mockResolvedValue({ data: { data: [] } });
    const empty = await mountPage();
    expect(empty.find('[data-testid="case-round-count"]').text()).toContain("0 轮");
  });
});

/**
 * 档案页的**一级视图**（用户 2026-12-01 决策）。
 *
 * 问题（实测）：整页是一条竖直长卷 —— 档案信息（11 个字段）+ 材料表格 +
 * AI 提取区 + 三轮沟通 + 录音材料 + 判定 + 阶段 + 时间轴全堆在一起，
 * 「看第 1 轮聊了什么」要往下滚两屏，滚过了都看不见。
 *
 * 口径：**阶段 / 沟通轮次 / 档案信息 / 材料（简历）四个同级视图**；
 * 跨轮次的东西各自独立成视图，属于某一轮的东西（沟通记录 / 录音材料 / 提纲 / 判定）
 * **只出现在选中的那一轮里**。
 */
describe("coach 案件详情 —— 一级视图（阶段 / 沟通轮次 / 档案信息 / 材料）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.detailCase.mockResolvedValue({ data: { data: CASE } });
    mocks.timeline.mockResolvedValue({ data: { data: EVENTS } });
    mocks.listRounds.mockResolvedValue({ data: { data: ROUNDS } });
    mocks.listCommunications.mockResolvedValue({ data: { data: COMMUNICATIONS } });
    mocks.listRecordings.mockResolvedValue({ data: { data: [] } });
  });

  it("默认落在「沟通轮次」视图：档案信息与简历材料不在这一屏", async () => {
    const wrapper = await mountPage();

    expect(wrapper.find('[data-testid="case-communication-section"]').exists()).toBe(true);
    // 跨轮次的东西**不跟轮次混在一屏**
    expect(wrapper.find('[data-testid="case-profile-section"]').exists()).toBe(false);
    expect(wrapper.find('[data-testid="case-material-section"]').exists()).toBe(false);
  });

  it("四个视图各自只显示自己的内容（点哪开哪）", async () => {
    const wrapper = await mountPage();

    await switchView(wrapper, "profile");
    expect(wrapper.find('[data-testid="case-profile-section"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="case-communication-section"]').exists()).toBe(false);
    expect(wrapper.find('[data-testid="case-material-section"]').exists()).toBe(false);

    await switchView(wrapper, "materials");
    expect(wrapper.find('[data-testid="case-material-section"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="case-profile-section"]').exists()).toBe(false);
    expect(wrapper.find('[data-testid="case-communication-section"]').exists()).toBe(false);

    await switchView(wrapper, "stage");
    expect(wrapper.find('[data-testid="case-stage-section"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="case-timeline"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="case-communication-section"]').exists()).toBe(false);

    await switchView(wrapper, "rounds");
    expect(wrapper.find('[data-testid="case-communication-section"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="case-stage-section"]').exists()).toBe(false);
  });

  it("切到别的轮次后，录入沟通记录的默认归属跟着走（不会录到别的轮次去）", async () => {
    const wrapper = await mountPage();

    // 默认 = 最新一轮（第 2 轮，id=12）
    const select = wrapper.find('[data-testid="communication-round-select"]');
    expect((select.element as HTMLSelectElement).value).toBe("12");

    await wrapper.find('[data-testid="case-round-tab-1"]').trigger("click");
    await flushPromises();

    const after = wrapper.find('[data-testid="communication-round-select"]');
    expect((after.element as HTMLSelectElement).value).toBe("11");
  });

  it("轮次状态 4 显示「已结束」（被下一轮接替的那一轮）", async () => {
    mocks.listRounds.mockResolvedValue({
      data: { data: [{ ...ROUNDS[0], status: 4 }, ROUNDS[1]] },
    });

    const wrapper = await mountPage();

    expect(wrapper.find('[data-testid="case-round-tab-1"]').text()).toContain("已结束");
  });
});

describe("coach 案件详情 —— 上一轮复盘衔接（复盘是下一轮沟通的材料）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.detailCase.mockResolvedValue({ data: { data: CASE } });
    mocks.timeline.mockResolvedValue({ data: { data: EVENTS } });
    mocks.listRounds.mockResolvedValue({ data: { data: ROUNDS } });
    mocks.listCommunications.mockResolvedValue({ data: { data: COMMUNICATIONS } });
    mocks.listRecordings.mockResolvedValue({ data: { data: [] } });
  });

  it("第 2 轮里能看到第 1 轮的复盘小结与结论/下一步", async () => {
    // 给第 1 轮补一条复盘小结（复盘 = 小结 + 结论/下一步）
    mocks.listRounds.mockResolvedValue({
      data: { data: [{ ...ROUNDS[0], summary: "候选人只关心薪资带" }, ROUNDS[1]] },
    });

    const wrapper = await mountPage();
    await wrapper.find('[data-testid="case-round-tab-2"]').trigger("click");
    await flushPromises();

    const panel = wrapper.find('[data-testid="case-previous-round-review"]');
    expect(panel.exists()).toBe(true);
    expect(panel.text()).toContain("第 1 轮");
    expect(panel.text()).toContain("候选人只关心薪资带");
    expect(panel.text()).toContain("约下周复盘");
    expect(panel.text()).toContain("改写项目描述");
  });

  it("第 1 轮没有上一轮 → 不显示复盘面板（不给一个空的框）", async () => {
    const wrapper = await mountPage();
    await wrapper.find('[data-testid="case-round-tab-1"]').trigger("click");
    await flushPromises();

    expect(wrapper.find('[data-testid="case-previous-round-review"]').exists()).toBe(false);
  });

  it("上一轮的复盘只跟着轮次走：切到第 1 轮就换成第 0 轮（不存在）→ 面板消失", async () => {
    const wrapper = await mountPage();

    // 默认落在最新一轮（第 2 轮）→ 有上一轮（第 1 轮）
    expect(wrapper.find('[data-testid="case-previous-round-review"]').exists()).toBe(true);

    await wrapper.find('[data-testid="case-round-tab-1"]').trigger("click");
    await flushPromises();

    expect(wrapper.find('[data-testid="case-previous-round-review"]').exists()).toBe(false);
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

describe("coach 案件详情 —— 聊天记录诊断与面试结果判定入口", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.detailCase.mockResolvedValue({ data: { data: CASE } });
    mocks.timeline.mockResolvedValue({ data: { data: EVENTS } });
    mocks.listRounds.mockResolvedValue({ data: { data: ROUNDS } });
    mocks.listCommunications.mockResolvedValue({ data: { data: COMMUNICATIONS } });
    mocks.listRecordings.mockResolvedValue({ data: { data: [] } });
    mocks.diagnoseChat.mockResolvedValue({
      data: { data: { id: 301, case_id: 7, scene: "call", round_id: 11 } },
    });
    mocks.judgeVerdict.mockResolvedValue({
      data: {
        data: {
          case_id: 7,
          round_id: 11,
          verdict: "success",
          verdict_label: "面试成功",
          reason: "候选人给出可验证的到岗时间",
          evidence: "下周到岗可以入职",
          scene: "call",
          rubric_version: 1,
        },
      },
    });
    mocks.confirmVerdict.mockResolvedValue({
      data: {
        data: {
          case_id: 7,
          round_id: 11,
          verdict: "success",
          verdict_label: "面试成功",
          reason: "顾问确认",
          stage: 3,
          round_status: 2,
          round_summary: "面试结果：面试成功（顾问已确认）。理由：顾问确认",
        },
      },
    });
  });

  /** 挂详情页，并把路由交给用例（判定/诊断会跳转到诊断工作台） */
  async function mountWithRouter() {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: "/coach/detail", component: { template: "<div />" } },
        { path: "/coach/diagnosis", component: { template: "<div />" } },
      ],
    });
    await router.push("/coach/detail?id=7");
    await router.isReady();
    const wrapper = mount(CaseDetail, { global: { plugins: [router] } });
    await flushPromises();
    return { wrapper, router };
  }

  it("当前轮有「诊断本轮聊天记录」入口，诊断后跳到该报告的诊断工作台", async () => {
    const { wrapper, router } = await mountWithRouter();

    // 诊断入口属于**当前选中的那一轮**（页面只显示一轮 → 入口就一个）
    const buttons = wrapper.findAll('[data-testid="round-chat-diagnose"]');
    expect(buttons).toHaveLength(1);

    await buttons[0]?.trigger("click");
    await flushPromises();

    expect(mocks.diagnoseChat).toHaveBeenCalledWith({ case_id: 7, round_id: 12 });
    expect(router.currentRoute.value.path).toBe("/coach/diagnosis");
    expect(router.currentRoute.value.query.id).toBe("301");
  });

  /**
   * 回归（修复轮 · 诊断跳转误报）：
   *
   * 跳去诊断工作台时，`?id=` 承载的是**报告 id**，而案件详情页的 `?id=` 承载**案件 id** ——
   * 两个页面共用同一个 query 参数名。KeepAlive 的缓存键是叶子 path（query 变化不新建实例），
   * 于是跳走后案件详情页**还在缓存里**，`route.query.id` 变了 → 若不判路由，
   * 就会拿**报告 id** 去查案件 → 一片「案件不存在或无权查看」。
   */
  it("跳到诊断工作台后，不把报告 id 当成案件 id 去重载", async () => {
    const { wrapper, router } = await mountWithRouter();

    await wrapper.find('[data-testid="round-chat-diagnose"]').trigger("click");
    await flushPromises();

    expect(router.currentRoute.value.path).toBe("/coach/diagnosis");
    expect(router.currentRoute.value.query.id).toBe("301");

    // 报告 id 不是案件 id → 详情页不得拿它去查案件（否则 5 个接口全部 400）
    expect(mocks.detailCase).not.toHaveBeenCalledWith(301);
    expect(mocks.timeline).not.toHaveBeenCalledWith(301);
    expect(mocks.listRounds).not.toHaveBeenCalledWith(301);
    expect(mocks.listCommunications).not.toHaveBeenCalledWith(301);
    expect(mocks.listRecordings).not.toHaveBeenCalledWith(301);
    // 且不能因此把本案件的数据清空（错加载的 400 会让 Promise.all 整块不赋值）
    expect(mocks.detailCase).toHaveBeenCalledWith(7);
  });

  it("当前轮没有沟通记录时不给「诊断本轮聊天记录」入口（点了必然被后端拒）", async () => {
    // 第 2 轮换成一条**没有沟通记录**的轮次（id=99）
    mocks.listRounds.mockResolvedValue({ data: { data: [ROUNDS[0], { ...ROUNDS[1], id: 99 }] } });
    mocks.listCommunications.mockResolvedValue({ data: { data: [COMMUNICATIONS[0]] } });

    const { wrapper } = await mountWithRouter();

    // 当前轮 = 最新一轮（id=99），它没有沟通记录 → 不给入口
    expect(wrapper.findAll('[data-testid="round-chat-diagnose"]')).toHaveLength(0);

    // 切到**有沟通记录**的第 1 轮 → 入口出现
    await wrapper.find('[data-testid="case-round-tab-1"]').trigger("click");
    await flushPromises();
    expect(wrapper.findAll('[data-testid="round-chat-diagnose"]')).toHaveLength(1);
  });

  it("「判定面试结果」先只拿建议：显示判定中文名与理由，且**不**直接落库", async () => {
    const { wrapper } = await mountWithRouter();

    await wrapper.find('[data-testid="verdict-judge"]').trigger("click");
    await flushPromises();

    // 默认判定「最新一轮有沟通记录的轮次」（与后端同口径）→ 第 2 轮（id=12）
    expect(mocks.judgeVerdict).toHaveBeenCalledWith({ case_id: 7, round_id: 12 });
    // AI 判定**一条都不落库** → 前端也绝不能在这一步调 confirm
    expect(mocks.confirmVerdict).not.toHaveBeenCalled();

    const panel = wrapper.find('[data-testid="verdict-panel"]');
    expect(panel.exists()).toBe(true);
    expect(panel.text()).toContain("面试成功");
    expect(panel.text()).toContain("候选人给出可验证的到岗时间");
  });

  it("确认理由为空时不发确认请求；填了理由才落库", async () => {
    const { wrapper } = await mountWithRouter();

    await wrapper.find('[data-testid="verdict-judge"]').trigger("click");
    await flushPromises();

    // 理由被清空 → 拦住（后端也要求 reason 非空白）
    await wrapper.find('[data-testid="verdict-reason"]').setValue("   ");
    await wrapper.find('[data-testid="verdict-confirm"]').trigger("click");
    await flushPromises();
    expect(mocks.confirmVerdict).not.toHaveBeenCalled();

    await wrapper.find('[data-testid="verdict-reason"]').setValue("顾问确认：候选人已给到岗时间");
    await wrapper.find('[data-testid="verdict-confirm"]').trigger("click");
    await flushPromises();

    expect(mocks.confirmVerdict).toHaveBeenCalledWith({
      case_id: 7,
      round_id: 12,
      verdict: "success",
      reason: "顾问确认：候选人已给到岗时间",
    });
  });

  it("顾问可以改判定取值：确认时带上改后的判定", async () => {
    const { wrapper } = await mountWithRouter();

    await wrapper.find('[data-testid="verdict-judge"]').trigger("click");
    await flushPromises();

    await wrapper.find('[data-testid="verdict-value"]').setValue("uncertain");
    await wrapper.find('[data-testid="verdict-reason"]').setValue("证据不足，先待定");
    await wrapper.find('[data-testid="verdict-confirm"]').trigger("click");
    await flushPromises();

    expect(mocks.confirmVerdict).toHaveBeenCalledWith({
      case_id: 7,
      round_id: 12,
      verdict: "uncertain",
      reason: "证据不足，先待定",
    });
  });
});

describe("coach 案件详情 —— 沟通记录归属哪一轮（实测缺陷：每轮下面都是空的）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.detailCase.mockResolvedValue({ data: { data: CASE } });
    mocks.timeline.mockResolvedValue({ data: { data: EVENTS } });
    mocks.listRounds.mockResolvedValue({ data: { data: ROUNDS } });
    mocks.listCommunications.mockResolvedValue({ data: { data: COMMUNICATIONS } });
    mocks.listRecordings.mockResolvedValue({ data: { data: [] } });
    mocks.createCommunication.mockResolvedValue({
      data: { data: { id: 31, case_id: 7, round_id: 12, kind: 0, discussed: "候选人关心团队规模" } },
    });
    mocks.uploadRecording.mockResolvedValue({ data: { data: { id: 41, case_id: 7 } } });
  });

  it("录入沟通记录默认归属**最新一轮**，提交时带上 round_id", async () => {
    const wrapper = await mountPage();

    const select = wrapper.find('[data-testid="communication-round-select"]');
    expect(select.exists()).toBe(true);
    // 默认选中第 2 轮（轮次序号最大的那轮）
    expect((select.element as HTMLSelectElement).value).toBe("12");

    await wrapper.find('[data-testid="communication-discussed"]').setValue("候选人关心团队规模");
    await wrapper.find('[data-testid="communication-form"]').trigger("submit");
    await flushPromises();

    expect(mocks.createCommunication).toHaveBeenCalledTimes(1);
    expect(mocks.createCommunication).toHaveBeenCalledWith(
      expect.objectContaining({ case_id: 7, round_id: 12 }),
    );
  });

  it("用户可以改选第 1 轮 → 提交时带第 1 轮（默认不得覆盖显式选择）", async () => {
    const wrapper = await mountPage();

    await wrapper.find('[data-testid="communication-round-select"]').setValue("11");
    await wrapper.find('[data-testid="communication-discussed"]').setValue("第 1 轮补录");
    await wrapper.find('[data-testid="communication-form"]').trigger("submit");
    await flushPromises();

    expect(mocks.createCommunication).toHaveBeenCalledWith(
      expect.objectContaining({ round_id: 11 }),
    );
  });

  it("上传聊天记录材料也带上轮次（确认落沟通记录时沿用它）", async () => {
    const wrapper = await mountPage();

    const select = wrapper.find('[data-testid="recording-round-select"]');
    expect((select.element as HTMLSelectElement).value).toBe("12");

    await wrapper.find('[data-testid="recording-text"]').setValue("候选人：我想了解业务线的技术栈");
    await wrapper.find('[data-testid="recording-form"]').trigger("submit");
    await flushPromises();

    expect(mocks.uploadRecording).toHaveBeenCalledTimes(1);
    const form = mocks.uploadRecording.mock.calls[0]?.[0] as FormData;
    expect(form.get("round_id")).toBe("12");
    expect(form.get("case_id")).toBe("7");
  });

  it("还没有轮次时给出明确提示（别让人以为记录丢了）", async () => {
    mocks.listRounds.mockResolvedValue({ data: { data: [] } });

    const wrapper = await mountPage();

    expect(wrapper.text()).toContain("还没有沟通轮次");
  });
});
