/**
 * coach 档案页（案件详情升级版）—— 前端行为守护
 *
 * 背景：顾问此前只有「案件列表」能干活（新建 / 传简历 / 跑诊断），
 * 详情页是**只读**的 —— 改不了档案、录不了沟通、推不动阶段。
 * 本文件钉住档案页的五个动作区块：
 *
 * 1. **档案信息**：客户信息可编辑并保存（PUT update）；
 * 2. **材料区**：简历列表 + 上传简历 + 「AI 提取待确认」区块 + 「应用」到档案；
 * 3. **沟通区**：建轮次 / 流转轮次状态 / 录沟通记录；
 * 4. **推进区**：阶段流转（只展示后端给的合法去向）；
 * 5. **AI 抽取失败**时给出可读提示与「重抽」入口，而不是白屏。
 */
import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

const mocks = vi.hoisted(() => ({
  detailCase: vi.fn(),
  timeline: vi.fn(),
  listRounds: vi.fn(),
  listCommunications: vi.fn(),
  updateCase: vi.fn(),
  updateCaseStage: vi.fn(),
  createRound: vi.fn(),
  updateRoundStatus: vi.fn(),
  createCommunication: vi.fn(),
  applyProfile: vi.fn(),
  generateCallPrep: vi.fn(),
  listResume: vi.fn(),
  uploadResume: vi.fn(),
  extractResume: vi.fn(),
  listRecordings: vi.fn(),
  uploadRecording: vi.fn(),
  confirmRecording: vi.fn(),
}));

vi.mock("@/api/module_coach/case", () => ({
  default: {
    detailCase: mocks.detailCase,
    timeline: mocks.timeline,
    listRounds: mocks.listRounds,
    listCommunications: mocks.listCommunications,
    updateCase: mocks.updateCase,
    updateCaseStage: mocks.updateCaseStage,
    createRound: mocks.createRound,
    updateRoundStatus: mocks.updateRoundStatus,
    createCommunication: mocks.createCommunication,
    applyProfile: mocks.applyProfile,
    generateCallPrep: mocks.generateCallPrep,
  },
}));

vi.mock("@/api/module_coach/resume", () => ({
  default: {
    listResume: mocks.listResume,
    uploadResume: mocks.uploadResume,
    extractResume: mocks.extractResume,
  },
}));

// 档案页的「聊天记录材料」区块（Stage 2）
vi.mock("@/api/module_coach/recording", () => ({
  default: {
    listRecordings: mocks.listRecordings,
    uploadRecording: mocks.uploadRecording,
    confirmRecording: mocks.confirmRecording,
  },
}));

vi.mock("@/api/module_coach/diagnosis", () => ({
  default: { runDiagnosis: vi.fn(), detailDiagnosis: vi.fn(), patchFinding: vi.fn() },
}));

// 面试结果判定：详情页新增了这两个 API → 必须给桩
// （不 mock 就会加载真实模块 → 拉进 @utils 整条应用配置链 → 测试环境起不来）
vi.mock("@/api/module_coach/verdict", () => ({
  default: { judge: vi.fn(), confirm: vi.fn() },
  VERDICT_LABELS: { success: "面试成功", unsuccess: "面试未成功", uncertain: "待定" },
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

/** 档案：带客户信息 */
const CASE = {
  id: 7,
  name: "张三",
  job_title: "后端工程师",
  job_company: "某公司",
  stage: 1,
  phone: "13800001111",
  wechat: "wx_zhangsan",
  email: "zhangsan@example.com",
  source: "猎头推荐",
  current_company: "示例科技",
  current_title: "后端工程师",
  expected_salary: "30-40K",
  intention: 4,
  tags: "重点跟进",
  notes: "在职看机会",
  allowed_next_stages: [2, 5],
};

/** 一份已抽出结构化结果的简历 */
const RESUMES = [
  {
    id: 31,
    case_id: 7,
    file_name: "zhangsan.pdf",
    status: 1,
    structure_status: 1,
    structure_error: null,
    structure: {
      name: "张三",
      phone: "13999998888",
      email: "ai@example.com",
      summary: "后端工程师",
      experiences: [{ company: "示例科技", title: "后端工程师", period: "2022-至今", bullets: ["做过支付系统"] }],
      skills: ["Python"],
    },
    created_time: "2026-11-27 10:00:00",
  },
];

const ROUNDS = [{ id: 11, case_id: 7, round_no: 1, status: 0, goal: "对齐岗位画像", summary: null }];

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
 * 切到某个一级视图（阶段 / 沟通轮次 / 档案信息 / 材料）——
 * 档案页是**四个同级视图**，各自的内容在自己的视图里。
 */
async function switchView(
  wrapper: Awaited<ReturnType<typeof mountPage>>,
  key: "stage" | "rounds" | "profile" | "materials",
): Promise<void> {
  await wrapper.find(`[data-testid="case-view-tab-${key}"]`).trigger("click");
  await flushPromises();
}

describe("coach 档案页 —— 档案信息可编辑（Task 3）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.detailCase.mockResolvedValue({ data: { data: CASE } });
    mocks.timeline.mockResolvedValue({ data: { data: [] } });
    mocks.listRounds.mockResolvedValue({ data: { data: ROUNDS } });
    mocks.listCommunications.mockResolvedValue({ data: { data: [] } });
    mocks.listResume.mockResolvedValue({ data: { data: { items: RESUMES, total: 1 } } });
    mocks.listRecordings.mockResolvedValue({ data: { data: [] } });
    mocks.updateCase.mockResolvedValue({ data: { data: CASE } });
  });

  it("档案信息区块展示客户信息字段", async () => {
    const wrapper = await mountPage();
    await switchView(wrapper, "profile");

    const profile = wrapper.find('[data-testid="case-profile-section"]');
    expect(profile.exists()).toBe(true);
    // 客户信息是**表单字段** → 断言输入框的值，不是文本内容
    expect((wrapper.find('[data-testid="profile-phone"]').element as HTMLInputElement).value).toBe("13800001111");
    expect((wrapper.find('[data-testid="profile-wechat"]').element as HTMLInputElement).value).toBe("wx_zhangsan");
    expect((wrapper.find('[data-testid="profile-current-company"]').element as HTMLInputElement).value).toBe("示例科技");
    expect((wrapper.find('[data-testid="profile-name"]').element as HTMLInputElement).value).toBe("张三");
  });

  it("改档案后按后端契约提交（PUT update）", async () => {
    const wrapper = await mountPage();
    await switchView(wrapper, "profile");

    const phoneInput = wrapper.find('[data-testid="profile-phone"]');
    await phoneInput.setValue("13700002222");
    await wrapper.find('[data-testid="profile-save"]').trigger("click");
    await flushPromises();

    expect(mocks.updateCase).toHaveBeenCalledTimes(1);
    const [id, body] = mocks.updateCase.mock.calls[0] ?? [];
    expect(id).toBe(7);
    expect(body?.phone).toBe("13700002222");
    // 没改动的字段也要带上（局部更新语义：空值不能把已有信息抹掉）
    expect(body?.wechat).toBe("wx_zhangsan");
    expect(body?.name).toBe("张三");
  });
});

describe("coach 档案页 —— 材料区与 AI 待确认（Task 3）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.detailCase.mockResolvedValue({ data: { data: CASE } });
    mocks.timeline.mockResolvedValue({ data: { data: [] } });
    mocks.listRounds.mockResolvedValue({ data: { data: ROUNDS } });
    mocks.listCommunications.mockResolvedValue({ data: { data: [] } });
    mocks.listResume.mockResolvedValue({ data: { data: { items: RESUMES, total: 1 } } });
    mocks.listRecordings.mockResolvedValue({ data: { data: [] } });
    mocks.applyProfile.mockResolvedValue({ data: { data: CASE } });
  });

  it("材料区列出简历并展示 AI 提取到的内容", async () => {
    const wrapper = await mountPage();
    await switchView(wrapper, "materials");

    const material = wrapper.find('[data-testid="case-material-section"]');
    expect(material.exists()).toBe(true);
    expect(material.text()).toContain("zhangsan.pdf");
    // AI 抽到的信息原样展示（前端不解析、不改写）
    expect(material.text()).toContain("13999998888");
    expect(material.text()).toContain("做过支付系统");
  });

  it("点「应用到档案」调用 apply-profile（不直接改档案字段）", async () => {
    const wrapper = await mountPage();
    await switchView(wrapper, "materials");

    const applyBtn = wrapper.find('[data-testid="profile-apply"]');
    expect(applyBtn.exists()).toBe(true);
    await applyBtn.trigger("click");
    await flushPromises();

    expect(mocks.applyProfile).toHaveBeenCalledWith({ case_id: 7, resume_id: 31 });
    // 应用走的是专门端点，不是前端自己拼字段去 PUT
    expect(mocks.updateCase).not.toHaveBeenCalled();
  });

  it("抽取失败时给出可读提示与重抽入口", async () => {
    mocks.listResume.mockResolvedValue({
      data: {
        data: {
          items: [
            {
              id: 32,
              case_id: 7,
              file_name: "broken.pdf",
              status: 1,
              structure_status: 2,
              structure_error: "LLM 网关不可达",
              structure: null,
            },
          ],
          total: 1,
        },
      },
    });

    const wrapper = await mountPage();
    await switchView(wrapper, "materials");

    expect(wrapper.text()).toContain("LLM 网关不可达");
    expect(wrapper.find('[data-testid="resume-reextract"]').exists()).toBe(true);
  });
});

describe("coach 档案页 —— 沟通区与推进区（Task 3）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.detailCase.mockResolvedValue({ data: { data: CASE } });
    mocks.timeline.mockResolvedValue({ data: { data: [] } });
    mocks.listRounds.mockResolvedValue({ data: { data: ROUNDS } });
    mocks.listCommunications.mockResolvedValue({ data: { data: [] } });
    mocks.listResume.mockResolvedValue({ data: { data: { items: [], total: 0 } } });
    mocks.listRecordings.mockResolvedValue({ data: { data: [] } });
    mocks.createRound.mockResolvedValue({ data: { data: ROUNDS[0] } });
    mocks.updateRoundStatus.mockResolvedValue({ data: { data: { ...ROUNDS[0], status: 1 } } });
    mocks.createCommunication.mockResolvedValue({ data: { data: { id: 99 } } });
    mocks.updateCaseStage.mockResolvedValue({
      data: { data: { ...CASE, stage: 2, allowed_next_stages: [3, 5] } },
    });
  });

  it("可以新建一轮沟通", async () => {
    const wrapper = await mountPage();

    await wrapper.find('[data-testid="round-create"]').trigger("click");
    await flushPromises();

    expect(mocks.createRound).toHaveBeenCalledTimes(1);
    expect(mocks.createRound.mock.calls[0]?.[0]).toMatchObject({ case_id: 7 });
  });

  it("可以录入沟通记录", async () => {
    const wrapper = await mountPage();

    await wrapper.find('[data-testid="communication-discussed"]').setValue("候选人关心项目深度");
    await wrapper.find('[data-testid="communication-form"]').trigger("submit");
    await flushPromises();

    expect(mocks.createCommunication).toHaveBeenCalledTimes(1);
    const body = mocks.createCommunication.mock.calls[0]?.[0];
    expect(body?.case_id).toBe(7);
    expect(body?.discussed).toBe("候选人关心项目深度");
  });

  it("可以推进阶段，且只提交后端给的合法去向", async () => {
    const wrapper = await mountPage();
    await switchView(wrapper, "stage");

    const select = wrapper.find('[data-testid="case-stage-select"]');
    expect(select.exists()).toBe(true);
    const options = select.findAll("option").map((option) => option.text());
    expect(options).toEqual(["流转阶段…", "辅导中", "已流失"]);

    await select.setValue("2");
    await flushPromises();

    expect(mocks.updateCaseStage).toHaveBeenCalledWith(7, { stage: 2 });
  });
});
