/**
 * coach 案件详情 —— 「首轮沟通」页签（材料 / 生成 / 20 点判定 / 话术）行为守护
 *
 * 覆盖六件事：
 * 1. 切到「首轮沟通」页签 → 按案件 ID 拉材料与要点列表；空态有提示，材料表单 5 个控件齐备；
 * 2. 提交材料表单 → 请求体带 case_id / source_type / title / credibility / content，成功后刷新列表；
 * 3. 点「生成首轮深度沟通要点」→ 调生成接口；渲染 10 动力 + 10 阻力（共 20 点）、4 项必确认与话术；
 * 4. 回填 M1 判定（命中/强/原话）→ 保存只提交变更点且 confirm=false；点确认定稿 → confirm=true；
 * 5. 生成报错（缺料）→ 错误区显示后端可读文案（role="alert"）；
 * 6. 响应式 / 可及性审计：源码无固定像素宽度且含 flex-wrap；每个 input/select/textarea 都在 label 内。
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

const mocks = vi.hoisted(() => ({
  detailCase: vi.fn(),
  timeline: vi.fn(),
  listRounds: vi.fn(),
  listCommunications: vi.fn(),
  createCommunication: vi.fn(),
  createRound: vi.fn(),
  updateCaseStage: vi.fn(),
  generateCallPrep: vi.fn(),
  listRecordings: vi.fn(),
  uploadRecording: vi.fn(),
  confirmRecording: vi.fn(),
  listResume: vi.fn(),
  listMaterials: vi.fn(),
  addMaterial: vi.fn(),
  deleteMaterial: vi.fn(),
  generateBrief: vi.fn(),
  listBriefs: vi.fn(),
  getBrief: vi.fn(),
  updateBrief: vi.fn(),
}));

vi.mock("@/api/module_coach/case", () => ({
  default: {
    detailCase: mocks.detailCase,
    timeline: mocks.timeline,
    listCase: vi.fn(),
    updateCaseStage: mocks.updateCaseStage,
    listRounds: mocks.listRounds,
    listCommunications: mocks.listCommunications,
    createCommunication: mocks.createCommunication,
    createRound: mocks.createRound,
    generateCallPrep: mocks.generateCallPrep,
  },
}));

vi.mock("@/api/module_coach/diagnosis", () => ({
  default: { runDiagnosis: vi.fn(), diagnoseChat: vi.fn() },
}));

vi.mock("@/api/module_coach/verdict", () => ({
  default: { judge: vi.fn(), confirm: vi.fn() },
  VERDICT_LABELS: { success: "面试成功", unsuccess: "面试未成功", uncertain: "待定" },
}));

vi.mock("@/api/module_coach/resume", () => ({
  default: { listResume: mocks.listResume, uploadResume: vi.fn() },
}));

vi.mock("@/api/module_coach/recording", () => ({
  default: {
    listRecordings: mocks.listRecordings,
    uploadRecording: mocks.uploadRecording,
    confirmRecording: mocks.confirmRecording,
  },
}));

// ⚠️ 选项常量在这里内联（不能用 importOriginal —— 真实模块会拉进 @utils 整条应用配置链，
// 测试环境起不来）。**必须与第一轮沟通 firstcall.ts 的导出逐字一致**（后端真值见
// backend/app/plugin/module_coach/firstcall/constants.py）。
vi.mock("@/api/module_coach/firstcall", () => ({
  default: {
    listMaterials: mocks.listMaterials,
    addMaterial: mocks.addMaterial,
    deleteMaterial: mocks.deleteMaterial,
    generateBrief: mocks.generateBrief,
    listBriefs: mocks.listBriefs,
    getBrief: mocks.getBrief,
    updateBrief: mocks.updateBrief,
  },
  SOURCE_TYPE_OPTIONS: [
    { value: "web_person", label: "网搜·个人" },
    { value: "web_company", label: "网搜·公司" },
    { value: "market", label: "市场反馈" },
    { value: "internal", label: "内线·转介绍" },
    { value: "other", label: "其他" },
  ],
  CREDIBILITY_OPTIONS: ["高", "中", "低"],
  VERDICT_OPTIONS: ["待确认", "命中", "排除"],
  STRENGTH_OPTIONS: ["", "强", "中", "弱"],
}));

import CaseDetail from "@/views/module_coach/case/detail.vue";

const CASE = {
  id: 7,
  name: "张三",
  job_title: "后端工程师",
  job_company: "某公司",
  stage: 1,
};

const MATERIAL = {
  id: 3,
  case_id: 7,
  source_type: "web_person",
  title: "研究员公开访谈",
  url: "https://example.com/interview",
  content: "候选人提到研究方向与团队情况",
  credibility: "高",
  collected_at: null,
};

function buildPoints(prefix: "M" | "R", count: number) {
  return Array.from({ length: count }, (_, index) => {
    const key = `${prefix}${index + 1}`;
    return {
      key,
      name: `模板点 ${key}`,
      prediction: `${key} 的预判`,
      basis_fact_ids: ["F1"],
      light_question: `${key} 轻问`,
      deep_question: `${key} 深问`,
      hit_signal: `${key} 命中信号`,
      leverage: prefix === "M" ? `${key} 放大抓手` : "",
      elimination: prefix === "R" ? `${key} 消除方向` : "",
      basis_status: "有依据",
      verdict: "待确认",
      strength: "",
      evidence: "",
    };
  });
}

function makeBrief() {
  return {
    id: 1,
    case_id: 7,
    version: 1,
    status: 0,
    created_time: "2026-12-26 10:00:00",
    brief: {
      candidate_snapshot: "研究员，3 年期货研究经验，关注团队与方向",
      career_problem_type: "正常看机会",
      career_problem_reason: "暂无强推力",
      call_goal: "先建深度链接",
      goal_reason: "先了解真实诉求",
      facts: [
        {
          id: "F1",
          source_id: "S1",
          source_type: "网搜·个人",
          source_ref: "研究员公开访谈",
          content: "候选人提到研究方向与团队情况",
          value: "支撑切入点",
          credibility: "高",
        },
      ],
      entry_points: [
        {
          priority: 1,
          type: "市场动态",
          basis_fact_ids: ["F1"],
          script: "先聊行业动态，再问他怎么看现在团队",
          basis_status: "有依据",
        },
      ],
      motivations: buildPoints("M", 10),
      resistances: buildPoints("R", 10),
      closing_checks: [
        { key: "C1", name: "可入职时间点", question: "如果机会合适，最快什么时候能到岗？", answer_hint: "记下明确时间" },
        { key: "C2", name: "决策人 / 决策链", question: "这件事最后谁拍板？", answer_hint: "写下决策人" },
        { key: "C3", name: "在面机会（含优先级与时间表）", question: "现在面了哪些？到哪一步？", answer_hint: "记录进程" },
        { key: "C4", name: "薪酬：当前值 / 期望区间 / 让步边界", question: "现在总包多少？期望多少？", answer_hint: "记数字" },
      ],
      notice_points: ["先建链接，别急着推岗位"],
      script: {
        opening_30s: "开场三十秒：先自我介绍，不卖职位。",
        entry: "切入：从行业动态聊起。",
        transition: "过渡：聊聊你现在团队的情况。",
        motivation_probes: ["最近有在看机会吗？"],
        resistance_reframes: ["担心降级可以聊聊平台怎么选。"],
        objection_handling: [{ candidate_says: "现在不想动", response: "先接住：理解，我们只聊聊行业。" }],
        closing_next_step: "约下一次沟通时间。",
        structured_pitch: "结构化推荐话术：先讲平台升级，再讲职级空间。",
      },
    },
  };
}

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

async function switchFirstcall(wrapper: Awaited<ReturnType<typeof mountPage>>): Promise<void> {
  await wrapper.find('[data-testid="case-view-tab-firstcall"]').trigger("click");
  await flushPromises();
}

describe("coach 案件详情 —— 「首轮沟通」页签", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.detailCase.mockResolvedValue({ data: { data: CASE } });
    mocks.timeline.mockResolvedValue({ data: { data: [] } });
    mocks.listRounds.mockResolvedValue({ data: { data: [] } });
    mocks.listCommunications.mockResolvedValue({ data: { data: [] } });
    mocks.listRecordings.mockResolvedValue({ data: { data: [] } });
    mocks.listResume.mockResolvedValue({ data: { data: { items: [] } } });
    mocks.listMaterials.mockResolvedValue({ data: { data: [] } });
    mocks.listBriefs.mockResolvedValue({ data: { data: [] } });
  });

  it("切到首轮沟通页签：拉材料与要点列表；空态有提示，表单 5 个控件与添加按钮齐备", async () => {
    const wrapper = await mountPage();
    expect(wrapper.find('[data-testid="case-view-tab-firstcall"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="case-view-tab-firstcall"]').text()).toContain("首轮沟通");

    await switchFirstcall(wrapper);

    expect(mocks.listMaterials).toHaveBeenCalledWith(7);
    expect(mocks.listBriefs).toHaveBeenCalledWith(7);
    expect(wrapper.find('[data-testid="firstcall-empty"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="firstcall-empty"]').text()).toContain("还没有首轮深度沟通要点");

    const form = wrapper.find('[data-testid="firstcall-material-form"]');
    expect(form.exists()).toBe(true);
    expect(form.findAll("label")).toHaveLength(5);
    for (const testid of [
      "firstcall-material-source-type",
      "firstcall-material-title",
      "firstcall-material-url",
      "firstcall-material-credibility",
      "firstcall-material-content",
    ]) {
      expect(wrapper.find(`[data-testid="${testid}"]`).exists()).toBe(true);
    }
    expect(wrapper.find('[data-testid="firstcall-add-material"]').text()).toContain("添加材料");
  });

  it("提交材料表单：请求体带 case_id / source_type / title / credibility / content，随后刷新列表", async () => {
    mocks.addMaterial.mockResolvedValue({ data: { data: MATERIAL } });
    const wrapper = await mountPage();
    await switchFirstcall(wrapper);

    await wrapper.find('[data-testid="firstcall-material-source-type"]').setValue("web_person");
    await wrapper.find('[data-testid="firstcall-material-title"]').setValue("研究员公开访谈");
    await wrapper.find('[data-testid="firstcall-material-url"]').setValue("https://example.com/interview");
    await wrapper.find('[data-testid="firstcall-material-credibility"]').setValue("高");
    await wrapper
      .find('[data-testid="firstcall-material-content"]')
      .setValue("候选人提到研究方向与团队情况");

    await wrapper.find('[data-testid="firstcall-material-form"]').trigger("submit");
    await flushPromises();

    expect(mocks.addMaterial).toHaveBeenCalledTimes(1);
    expect(mocks.addMaterial.mock.calls[0]?.[0]).toMatchObject({
      case_id: 7,
      source_type: "web_person",
      title: "研究员公开访谈",
      url: "https://example.com/interview",
      credibility: "高",
      content: "候选人提到研究方向与团队情况",
    });
    // 提交成功后应再次拉材料列表（首屏 1 次 + 刷新 1 次）
    expect(mocks.listMaterials.mock.calls.length).toBeGreaterThanOrEqual(2);
  });

  it("点生成：调 generateBrief(7)；渲染 20 个点、4 个必确认项与结构化话术", async () => {
    const brief = makeBrief();
    mocks.listMaterials.mockResolvedValue({ data: { data: [MATERIAL] } });
    mocks.listBriefs.mockResolvedValueOnce({ data: { data: [] } }).mockResolvedValue({ data: { data: [brief] } });
    mocks.generateBrief.mockResolvedValue({ data: { data: brief } });

    const wrapper = await mountPage();
    await switchFirstcall(wrapper);
    expect(wrapper.find('[data-testid="firstcall-empty"]').exists()).toBe(true);

    await wrapper.find('[data-testid="firstcall-generate"]').trigger("click");
    await flushPromises();

    expect(mocks.generateBrief).toHaveBeenCalledWith(7);
    const points = wrapper.findAll('[data-testid="firstcall-point"]');
    expect(points).toHaveLength(20);
    expect(points.filter((p) => (p.attributes("data-key") ?? "").startsWith("M"))).toHaveLength(10);
    expect(points.filter((p) => (p.attributes("data-key") ?? "").startsWith("R"))).toHaveLength(10);
    expect(wrapper.findAll('[data-testid="firstcall-closing-check"]')).toHaveLength(4);

    const script = wrapper.find('[data-testid="firstcall-script"]');
    expect(script.exists()).toBe(true);
    expect(script.text()).toContain("开场三十秒：先自我介绍，不卖职位。");
    expect(script.text()).toContain("结构化推荐话术：先讲平台升级，再讲职级空间。");
    expect(wrapper.find('[data-testid="firstcall-snapshot"]').text()).toContain("研究员，3 年期货研究经验");
  });

  it("保存判定只提交变更点（confirm=false）；确认定稿发 confirm=true", async () => {
    let briefState = makeBrief();
    mocks.listBriefs.mockImplementation(async () => ({
      data: { data: [JSON.parse(JSON.stringify(briefState))] },
    }));
    mocks.updateBrief.mockImplementation(async (id: number, payload: any) => {
      expect(id).toBe(1);
      briefState = JSON.parse(JSON.stringify(briefState));
      for (const update of payload.point_updates ?? []) {
        const point = [...briefState.brief.motivations, ...briefState.brief.resistances].find(
          (p: any) => p.key === update.key,
        );
        if (point) {
          point.verdict = update.verdict;
          point.strength = update.strength ?? "";
          point.evidence = update.evidence ?? "";
        }
      }
      if (payload.confirm) briefState.status = 1;
      return { data: { data: JSON.parse(JSON.stringify(briefState)) } };
    });

    const wrapper = await mountPage();
    await switchFirstcall(wrapper);

    await wrapper.find('[data-testid="firstcall-verdict-M1"]').setValue("命中");
    await wrapper.find('[data-testid="firstcall-strength-M1"]').setValue("强");
    await wrapper.find('[data-testid="firstcall-evidence-M1"]').setValue("候选人说：到顶了");

    await wrapper.find('[data-testid="firstcall-save"]').trigger("click");
    await flushPromises();

    expect(mocks.updateBrief).toHaveBeenCalledTimes(1);
    expect(mocks.updateBrief.mock.calls[0]?.[1]).toEqual({
      point_updates: [{ key: "M1", verdict: "命中", strength: "强", evidence: "候选人说：到顶了" }],
      confirm: false,
    });

    await wrapper.find('[data-testid="firstcall-confirm"]').trigger("click");
    await flushPromises();

    expect(mocks.updateBrief).toHaveBeenCalledTimes(2);
    expect(mocks.updateBrief.mock.calls[1]?.[1]).toMatchObject({ confirm: true });
  });

  it("生成报错：错误区展示后端可读文案（role=alert）", async () => {
    mocks.listMaterials.mockResolvedValue({ data: { data: [MATERIAL] } });
    mocks.generateBrief.mockRejectedValue({
      response: { data: { msg: "请先上传简历或录入至少一条网搜材料" } },
    });

    const wrapper = await mountPage();
    await switchFirstcall(wrapper);
    await wrapper.find('[data-testid="firstcall-generate"]').trigger("click");
    await flushPromises();

    const err = wrapper.find('[data-testid="firstcall-error"]');
    expect(err.exists()).toBe(true);
    expect(err.attributes("role")).toBe("alert");
    expect(err.text()).toContain("请先上传简历或录入至少一条网搜材料");
  });

  it("源码与 DOM 审计：无固定像素宽度、含 flex-wrap；每个输入控件都在 label 内", async () => {
    const source = readFileSync(
      resolve(process.cwd(), "src/views/module_coach/case/components/FirstCallPanel.vue"),
      "utf-8",
    );
    expect(source).toContain("flex-wrap");
    expect(source).not.toMatch(/width:\s*\d+px/);
    expect(source).not.toMatch(/w-\[\d+px\]/);
    expect(source).not.toMatch(/min-w-\[\d+px\]/);

    const brief = makeBrief();
    mocks.listMaterials.mockResolvedValue({ data: { data: [MATERIAL] } });
    mocks.listBriefs.mockResolvedValue({ data: { data: [brief] } });

    const wrapper = await mountPage();
    await switchFirstcall(wrapper);

    const controls = wrapper.findAll("input, select, textarea");
    expect(controls.length).toBeGreaterThan(0);
    for (const control of controls) {
      const el = control.element as HTMLElement;
      const insideLabel = el.closest("label") !== null;
      const hasAriaLabel = Boolean(control.attributes("aria-label"));
      expect(insideLabel || hasAriaLabel).toBe(true);
    }
  });
});
