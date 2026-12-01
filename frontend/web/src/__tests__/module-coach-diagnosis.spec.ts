/**
 * coach 诊断工作台 —— 前端骨架页面的行为守护
 *
 * 覆盖三件事：
 * 1. 工作台渲染：报告详情拉回来后，finding 列表按卡片渲染；
 * 2. 审核参数：三态审核按钮提交的是正确的 adopt_state / adopt_note；
 * 3. 页面文件与后端菜单 component_path 严格对应（前端 route-loader 靠它匹配组件）。
 */
import { existsSync } from "node:fs";
import path from "node:path";

import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

const mocks = vi.hoisted(() => ({
  detailDiagnosis: vi.fn(),
  patchFinding: vi.fn(),
  runDiagnosis: vi.fn(),
  listFeedback: vi.fn(),
}));

vi.mock("@/api/module_coach/diagnosis", () => ({
  default: {
    detailDiagnosis: mocks.detailDiagnosis,
    patchFinding: mocks.patchFinding,
    runDiagnosis: mocks.runDiagnosis,
  },
}));

vi.mock("@/api/module_coach/candidate", () => ({
  default: {
    listFeedback: mocks.listFeedback,
  },
}));

import DiagnosisWorkbench from "@/views/module_coach/diagnosis/index.vue";

const REPORT = {
  id: 42,
  case_id: 7,
  resume_id: 9,
  rubric_version: 3,
  model_name: "fake-model",
  overall_score: 72,
  findings: [
    {
      id: 101,
      dimension_key: "impact_quantification",
      severity: 2,
      evidence: "负责项目交付",
      suggestion: "补充量化结果",
      before_text: "负责项目交付",
      after_text: "负责 3 个项目交付，交付周期缩短 20%",
      source_ref: "方法论手册 3.2 成果量化",
      adopt_state: 0,
      adopt_note: null,
    },
    {
      id: 102,
      dimension_key: "narrative_consistency",
      severity: 3,
      evidence: "熟悉后端开发",
      suggestion: "写清技术栈与规模",
      before_text: "熟悉后端开发",
      after_text: "熟悉 Python / FastAPI，服务日均 10 万次请求",
      source_ref: "方法论手册 4.1 叙事一致性",
      adopt_state: 0,
      adopt_note: null,
    },
    {
      id: 103,
      dimension_key: "job_alignment",
      severity: 1,
      evidence: "三段公司经历",
      suggestion: "说明跳槽动机",
      before_text: "三段公司经历",
      after_text: "三段公司经历，每段因业务规模扩大而晋升",
      source_ref: "方法论手册 5.3 岗位对齐",
      adopt_state: 0,
      adopt_note: null,
    },
  ],
};

async function mountWorkbench() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/coach/diagnosis", component: { template: "<div />" } }],
  });
  await router.push("/coach/diagnosis?id=42");
  await router.isReady();

  const wrapper = mount(DiagnosisWorkbench, { global: { plugins: [router] } });
  await flushPromises();
  return wrapper;
}

describe("coach 诊断工作台", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.detailDiagnosis.mockResolvedValue({ data: { data: REPORT } });
    mocks.listFeedback.mockResolvedValue({ data: { data: [] } });
    mocks.patchFinding.mockResolvedValue({
      data: { data: { id: 101, adopt_state: 2, adopt_note: "证据不足" } },
    });
  });

  it("按报告详情渲染 finding 卡片，并带上维度与出处", async () => {
    const wrapper = await mountWorkbench();

    expect(mocks.detailDiagnosis).toHaveBeenCalledWith(42);
    expect(wrapper.findAll('[data-testid="finding-card"]')).toHaveLength(3);
    expect(wrapper.text()).toContain("impact_quantification");
    expect(wrapper.text()).toContain("方法论手册 4.1 叙事一致性");
    // 顶部摘要带方法论版本与采纳率
    expect(wrapper.find('[data-testid="report-summary"]').text()).toContain("v3");
  });

  it("摘要显示诊断场景：简历诊断 / 聊天记录诊断（call）", async () => {
    // 老报告没有 scene 字段 → 按 resume 回落（后端 schema 的默认值）
    const resumeWrapper = await mountWorkbench();
    expect(resumeWrapper.find('[data-testid="report-summary"]').text()).toContain("简历诊断");

    mocks.detailDiagnosis.mockResolvedValue({ data: { data: { ...REPORT, scene: "call" } } });
    const callWrapper = await mountWorkbench();
    expect(callWrapper.find('[data-testid="report-summary"]').text()).toContain("聊天记录诊断");
  });

  it("不采纳时提交 adopt_state=2 与填写的审核理由", async () => {
    const wrapper = await mountWorkbench();

    const note = wrapper.find('[data-testid="finding-note"]');
    await note.setValue("证据不足，不采纳");
    await wrapper.find('[data-testid="finding-reject"]').trigger("click");
    await flushPromises();

    expect(mocks.patchFinding).toHaveBeenCalledTimes(1);
    expect(mocks.patchFinding).toHaveBeenCalledWith(101, {
      adopt_state: 2,
      adopt_note: "证据不足，不采纳",
    });
  });

  it("采纳时不需要理由，提交 adopt_state=1", async () => {
    const wrapper = await mountWorkbench();

    await wrapper.find('[data-testid="finding-adopt"]').trigger("click");
    await flushPromises();

    expect(mocks.patchFinding).toHaveBeenCalledWith(101, {
      adopt_state: 1,
      adopt_note: null,
    });
  });
});

describe("coach 诊断页的维度中文名（A16）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.listFeedback.mockResolvedValue({ data: { data: [] } });
  });

  /** 只保留一条 finding，方便断言文案 */
  function reportWith(finding: Record<string, unknown>) {
    return {
      ...REPORT,
      findings: [{ ...REPORT.findings[0], ...finding }],
    };
  }

  it("优先显示方法论里的中文维度名，而不是内部 key", async () => {
    mocks.detailDiagnosis.mockResolvedValue({
      data: { data: reportWith({ dimension_name: "成果量化" }) },
    });

    const wrapper = await mountWorkbench();

    // 精确断言维度标签本身（不能用整卡文本：source_ref 里也含「成果量化」，会假绿）
    expect(wrapper.find('[data-testid="finding-dimension"]').text()).toBe("成果量化");
  });

  it("后端没给中文名时回落成 key，页面照样可读", async () => {
    mocks.detailDiagnosis.mockResolvedValue({
      data: { data: reportWith({ dimension_name: "" }) },
    });

    const wrapper = await mountWorkbench();

    expect(wrapper.find('[data-testid="finding-dimension"]').text()).toBe("impact_quantification");
  });
});

describe("coach 诊断页的反馈列表容错（A18）", () => {
  /**
   * 构造「无权限」错误：与 `utils/http` 的响应拦截器产出的形状一致
   * （403 分支里 `new HttpError(msg, ApiStatus.forbidden)` → name="HttpError"、code=403）。
   */
  function forbiddenError(): Error & { code: number } {
    const err = new Error("无权限操作") as Error & { code: number };
    err.name = "HttpError";
    err.code = 403;
    return err;
  }

  beforeEach(() => {
    vi.clearAllMocks();
    mocks.detailDiagnosis.mockResolvedValue({ data: { data: REPORT } });
  });

  it("反馈列表 403 时不弹页面级红色横幅，诊断主作业面照常可用", async () => {
    mocks.listFeedback.mockRejectedValue(forbiddenError());

    const wrapper = await mountWorkbench();

    // 页面级错误横幅不得出现（页面像是「坏了」）
    expect(wrapper.find('[data-testid="diagnosis-error"]').exists()).toBe(false);
    // 主作业面照常：报告 + 逐条审核卡片都在
    expect(wrapper.findAll('[data-testid="finding-card"]')).toHaveLength(3);
    // 但要**如实**告知这一块读不到（不能装作「没有反馈」）
    expect(wrapper.find('[data-testid="feedback-notice"]').text()).toContain("权限");
  });

  it("反馈列表是别的错误时仍然要报出来（容错不能吞掉真故障）", async () => {
    mocks.listFeedback.mockRejectedValue(new Error("服务端开小差了"));

    const wrapper = await mountWorkbench();

    expect(wrapper.find('[data-testid="diagnosis-error"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="feedback-notice"]').exists()).toBe(false);
  });
});

describe("coach 诊断工作台的报告 id 跟随路由变化（修复轮 · 诊断跳转）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.detailDiagnosis.mockResolvedValue({ data: { data: REPORT } });
    mocks.listFeedback.mockResolvedValue({ data: { data: [] } });
  });

  /**
   * KeepAlive 的缓存键是叶子 path（见 layouts/fa-page-content/index.vue::routeViewCacheKey），
   * **query 变化不新建实例** → `onMounted` 里的加载不会重跑 →
   * 换一份报告却还看着上一份（顾问以为看的是新报告）。
   */
  it("报告 id 变了就重新拉那份报告（不留在上一份报告上）", async () => {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: "/coach/diagnosis", component: { template: "<div />" } },
        { path: "/coach/detail", component: { template: "<div />" } },
      ],
    });
    await router.push("/coach/diagnosis?id=42");
    await router.isReady();
    const wrapper = mount(DiagnosisWorkbench, { global: { plugins: [router] } });
    await flushPromises();
    expect(mocks.detailDiagnosis).toHaveBeenCalledWith(42);

    // 换一份报告（同路由、只换 query）
    mocks.detailDiagnosis.mockResolvedValue({
      data: { data: { ...REPORT, id: 43, findings: [] } },
    });
    await router.push("/coach/diagnosis?id=43");
    await flushPromises();

    expect(mocks.detailDiagnosis).toHaveBeenCalledWith(43);
    // 旧报告的漏洞卡不能还在屏幕上
    expect(wrapper.findAll('[data-testid="finding-card"]')).toHaveLength(0);
  });

  it("离开工作台后，不把别的页面的 id 当报告 id 去拉", async () => {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: "/coach/diagnosis", component: { template: "<div />" } },
        { path: "/coach/detail", component: { template: "<div />" } },
      ],
    });
    await router.push("/coach/diagnosis?id=42");
    await router.isReady();
    mount(DiagnosisWorkbench, { global: { plugins: [router] } });
    await flushPromises();

    // 案件详情页也用 ?id= 承载**案件 id** → 跳过去后不得拿它当报告 id
    await router.push("/coach/detail?id=7");
    await flushPromises();

    expect(mocks.detailDiagnosis).not.toHaveBeenCalledWith(7);
  });
});

describe("coach 页面文件与后端菜单 component_path 对应", () => {
  // 前端 route-loader 用 /src/views/{component_path}.vue 匹配组件，
  // 文件名对不上 = 页面在侧边栏点开是「找不到组件」。
  const PAGE_COMPONENT_PATHS = [
    "module_coach/case/index",
    "module_coach/diagnosis/index",
    "module_coach/candidate/index",
    "module_coach/rubric/index",
  ];

  it.each(PAGE_COMPONENT_PATHS)("%s 有对应的视图文件", (componentPath) => {
    const file = path.resolve(process.cwd(), `src/views/${componentPath}.vue`);
    expect(existsSync(file), `缺少视图文件 ${file}`).toBe(true);
  });
});
