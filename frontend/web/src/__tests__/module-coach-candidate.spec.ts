/**
 * coach 方法论候选页 —— 前端骨架页面的行为守护
 *
 * 覆盖两件事：
 * 1. 候选页渲染候选列表，evidence_count（被否过的不同漏洞数）被正确显示；
 * 2. 裁决 P 的文案红线：`suggestion` 是系统派生的修订说明，
 *    页面不得把它渲染成「猎头的理由 / 不采纳理由」。
 */
import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  listCandidates: vi.fn(),
  listFeedback: vi.fn(),
  listCandidateEvidence: vi.fn(),
}));

vi.mock("@/api/module_coach/candidate", () => ({
  default: {
    listCandidates: mocks.listCandidates,
    listFeedback: mocks.listFeedback,
  },
}));

// 候选原话走的是 /coach/rubric 下的管理员端点（另一个 API 模块）→ 必须给桩，
// 否则真实模块会把 @utils 的整条应用配置链拉进测试环境。
vi.mock("@/api/module_coach/rubric", () => ({
  default: {
    listCandidateEvidence: mocks.listCandidateEvidence,
  },
}));

import CandidatePage from "@/views/module_coach/candidate/index.vue";

const CANDIDATES = [
  {
    id: 1,
    scene: "resume",
    dimension_key: "impact_quantification",
    source_ref: "方法论手册 3.2 成果量化",
    suggestion:
      "方法论维度「成果量化」（impact_quantification）的判断被否 3 次，需复核该维度的判定标准。",
    evidence_count: 3,
    status: 0,
  },
  {
    id: 2,
    scene: "resume",
    dimension_key: "narrative_consistency",
    source_ref: "方法论手册 4.1 叙事一致性",
    suggestion:
      "方法论维度「叙事一致性」（narrative_consistency）的判断被否 1 次，需复核该维度的判定标准。",
    evidence_count: 1,
    status: 0,
  },
];

async function mountPage() {
  const wrapper = mount(CandidatePage);
  await flushPromises();
  return wrapper;
}

describe("coach 方法论候选页", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.listCandidates.mockResolvedValue({ data: { data: CANDIDATES } });
    mocks.listFeedback.mockResolvedValue({ data: { data: [] } });
    mocks.listCandidateEvidence.mockResolvedValue({ data: { data: [] } });
  });

  it("拉取 resume 场景候选并渲染候选行", async () => {
    const wrapper = await mountPage();

    expect(mocks.listCandidates).toHaveBeenCalledWith("resume", "open");
    expect(wrapper.findAll('[data-testid="candidate-row"]')).toHaveLength(2);
    expect(wrapper.text()).toContain("impact_quantification");
    expect(wrapper.text()).toContain("方法论手册 3.2 成果量化");
  });

  it("正确显示 evidence_count（被否过的不同漏洞数）", async () => {
    const wrapper = await mountPage();

    const counts = wrapper
      .findAll('[data-testid="candidate-evidence-count"]')
      .map((node) => node.text());
    expect(counts).toEqual(["3", "1"]);
  });

  it("suggestion 渲染为系统派生的修订说明，不写成猎头的理由", async () => {
    const wrapper = await mountPage();

    expect(wrapper.text()).toContain("需复核该维度的判定标准");
    expect(wrapper.text()).not.toContain("猎头的理由");
    expect(wrapper.text()).not.toContain("不采纳理由");
  });
});

describe("coach 候选页的状态过滤（A1 余项）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.listCandidates.mockResolvedValue({ data: { data: CANDIDATES } });
    mocks.listFeedback.mockResolvedValue({ data: { data: [] } });
  });

  it("默认按 open 拉取（已驳回的不占清单）", async () => {
    const wrapper = await mountPage();

    expect(mocks.listCandidates).toHaveBeenCalledWith("resume", "open");
    expect(
      (wrapper.find('[data-testid="candidate-status-filter"]').element as HTMLSelectElement).value,
    ).toBe("open");
  });

  it("切换状态筛选后带上对应参数重新拉取", async () => {
    const wrapper = await mountPage();
    mocks.listCandidates.mockClear();

    await wrapper.find('[data-testid="candidate-status-filter"]').setValue("rejected");
    await flushPromises();

    expect(mocks.listCandidates).toHaveBeenLastCalledWith("resume", "rejected");
  });

  it("筛选下拉只有 5 个合法取值（与后端枚举一致）", async () => {
    const wrapper = await mountPage();

    const values = wrapper
      .findAll('[data-testid="candidate-status-filter"] option')
      .map((node) => (node.element as HTMLOptionElement).value);
    expect(values).toEqual(["open", "pending", "adopted", "rejected", "all"]);
  });
});

describe("coach 候选页的维度中文名（A16）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.listFeedback.mockResolvedValue({ data: { data: [] } });
  });

  it("优先显示方法论里的中文维度名，而不是内部 key", async () => {
    mocks.listCandidates.mockResolvedValue({
      data: { data: [{ ...CANDIDATES[0], dimension_name: "成果量化" }] },
    });

    const wrapper = await mountPage();

    // 精确断言维度标签本身（不能用整行文本：source_ref 里也含「成果量化」，会假绿）
    expect(wrapper.find('[data-testid="candidate-dimension"]').text()).toBe("成果量化");
  });

  it("后端没给中文名时回落成 key，页面照样可读", async () => {
    mocks.listCandidates.mockResolvedValue({
      data: { data: [{ ...CANDIDATES[0], dimension_name: "" }] },
    });

    const wrapper = await mountPage();

    expect(wrapper.find('[data-testid="candidate-dimension"]').text()).toBe("impact_quantification");
  });
});

describe("coach 候选页的猎头原话入口（A2）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.listCandidates.mockResolvedValue({ data: { data: CANDIDATES } });
    mocks.listFeedback.mockResolvedValue({ data: { data: [] } });
    mocks.listCandidateEvidence.mockResolvedValue({ data: { data: [] } });
  });

  it("每条候选都有「查看原话」入口", async () => {
    const wrapper = await mountPage();

    expect(wrapper.findAll('[data-testid="candidate-evidence-button"]')).toHaveLength(2);
  });

  it("点击后拉取该候选的原话并渲染出来", async () => {
    mocks.listCandidateEvidence.mockResolvedValue({
      data: {
        data: [
          { id: 11, case_id: 42, target_id: 9001, reason: "原话：这条标准跟我的判断不一致" },
          { id: 12, case_id: 43, target_id: 9002, reason: "原话二：证据本身不成立" },
        ],
      },
    });
    const wrapper = await mountPage();

    const [firstButton] = wrapper.findAll('[data-testid="candidate-evidence-button"]');
    expect(firstButton).toBeDefined();
    await firstButton?.trigger("click");
    await flushPromises();

    expect(mocks.listCandidateEvidence).toHaveBeenCalledWith(1);
    const panel = wrapper.find('[data-testid="candidate-evidence-panel"]');
    expect(panel.text()).toContain("原话：这条标准跟我的判断不一致");
    expect(panel.text()).toContain("原话二：证据本身不成立");
    // 证据必须带得上它来自哪个案件
    expect(panel.text()).toContain("42");
  });

  it("没有原话时明说「暂无原话证据」（不静默空白）", async () => {
    mocks.listCandidateEvidence.mockResolvedValue({ data: { data: [] } });
    const wrapper = await mountPage();

    const [firstButton] = wrapper.findAll('[data-testid="candidate-evidence-button"]');
    expect(firstButton).toBeDefined();
    await firstButton?.trigger("click");
    await flushPromises();

    expect(wrapper.find('[data-testid="candidate-evidence-panel"]').text()).toContain("暂无原话证据");
  });

  it("拉取失败时给出错误提示，不装作没有证据", async () => {
    mocks.listCandidateEvidence.mockRejectedValue(new Error("读取原话失败"));
    const wrapper = await mountPage();

    const [firstButton] = wrapper.findAll('[data-testid="candidate-evidence-button"]');
    expect(firstButton).toBeDefined();
    await firstButton?.trigger("click");
    await flushPromises();

    expect(wrapper.find('[data-testid="candidate-error"]').text()).toContain("读取原话失败");
  });
});
