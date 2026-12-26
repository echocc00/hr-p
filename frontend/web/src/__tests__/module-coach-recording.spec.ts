/**
 * coach 档案页 —— 聊天记录材料（录音 / 文字）区块
 *
 * 背景：顾问的工作台此前只能上传**简历**；通话录音与文字聊天记录无处安放
 * （用户诉求：「会上传语音的聊天记录，文字沟通也可能会有」）。
 *
 * 本文件钉住三件事：
 *
 * 1. **上传录音或文字** → 走 multipart 上传端点，带上 case_id；
 * 2. **AI 抽到的是草稿**：原样展示，**不自动落沟通记录**（N2）；
 * 3. 顾问点「确认并落沟通记录」→ 走专门的 confirm 端点（幂等）；
 * 4. 失败（转写/抽取挂了）时材料**仍在**列表里，并给出可读原因。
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

const CASE = {
  id: 7,
  name: "张三",
  job_title: "后端工程师",
  stage: 1,
  allowed_next_stages: [2, 5],
};

/** 一份已抽出草稿、还没确认的材料 */
const RECORDINGS = [
  {
    id: 51,
    case_id: 7,
    kind: 1,
    file_name: "call.wav",
    status: 2,
    error: null,
    transcript: "喂，你好，我最近在看新机会。",
    confirmed_communication_id: null,
    draft: {
      goal: "对齐岗位画像",
      discussed: "聊了团队规模",
      concerns: "担心项目深度不够",
      outcome: "约下周复盘",
      next_action: "改写项目描述",
    },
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

/** 造一个假的录音文件（vitest 的 file input 不接受真 File 列表） */
function fakeFile(name = "call.wav"): File {
  return new File([new Uint8Array([1, 2, 3])], name, { type: "audio/wav" });
}

describe("coach 档案页 —— 聊天记录材料（Stage 2）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.detailCase.mockResolvedValue({ data: { data: CASE } });
    mocks.timeline.mockResolvedValue({ data: { data: [] } });
    mocks.listRounds.mockResolvedValue({ data: { data: [] } });
    mocks.listCommunications.mockResolvedValue({ data: { data: [] } });
    mocks.listResume.mockResolvedValue({ data: { data: { items: [], total: 0 } } });
    mocks.listRecordings.mockResolvedValue({ data: { data: RECORDINGS } });
    mocks.uploadRecording.mockResolvedValue({ data: { data: RECORDINGS[0] } });
    mocks.confirmRecording.mockResolvedValue({ data: { data: { id: 99 } } });
  });

  it("沟通区有「聊天记录材料」区块，并列出已有材料", async () => {
    const wrapper = await mountPage();

    expect(wrapper.find('[data-testid="case-recording-section"]').exists()).toBe(true);
    const list = wrapper.find('[data-testid="recording-list"]');
    expect(list.exists()).toBe(true);
    expect(list.text()).toContain("call.wav");
  });

  it("AI 抽到的是草稿：原样展示，不自动落沟通记录", async () => {
    const wrapper = await mountPage();

    const section = wrapper.find('[data-testid="case-recording-section"]');
    expect(section.text()).toContain("对齐岗位画像");
    expect(section.text()).toContain("担心项目深度不够");
    // 上传/加载本身**不**产生沟通记录
    expect(mocks.createCommunication).not.toHaveBeenCalled();
    expect(mocks.confirmRecording).not.toHaveBeenCalled();
  });

  it("点「确认并落沟通记录」调用 confirm 端点（带 case_id）", async () => {
    const wrapper = await mountPage();

    const btn = wrapper.find('[data-testid="recording-confirm"]');
    expect(btn.exists()).toBe(true);
    await btn.trigger("click");
    await flushPromises();

    expect(mocks.confirmRecording).toHaveBeenCalledTimes(1);
    expect(mocks.confirmRecording).toHaveBeenCalledWith(51, { case_id: 7 });
    // 确认走后端端点，前端**不自己**拼字段去录沟通
    expect(mocks.createCommunication).not.toHaveBeenCalled();
  });

  it("选录音文件后上传走 multipart，并带上 case_id", async () => {
    const wrapper = await mountPage();

    const fileInput = wrapper.find('[data-testid="recording-file"]');
    Object.defineProperty(fileInput.element, "files", { value: [fakeFile()], configurable: true });
    await fileInput.trigger("change");
    await wrapper.find('[data-testid="recording-form"]').trigger("submit");
    await flushPromises();

    expect(mocks.uploadRecording).toHaveBeenCalledTimes(1);
    const form = mocks.uploadRecording.mock.calls[0]?.[0] as FormData;
    expect(form).toBeInstanceOf(FormData);
    expect(form.get("case_id")).toBe("7");
    expect((form.get("file") as File)?.name).toBe("call.wav");
  });

  it("没选文件时用文字内容上传", async () => {
    const wrapper = await mountPage();

    await wrapper.find('[data-testid="recording-text"]').setValue("候选人问到了团队规模。");
    await wrapper.find('[data-testid="recording-form"]').trigger("submit");
    await flushPromises();

    expect(mocks.uploadRecording).toHaveBeenCalledTimes(1);
    const form = mocks.uploadRecording.mock.calls[0]?.[0] as FormData;
    expect(form.get("text")).toBe("候选人问到了团队规模。");
    expect(form.get("file")).toBeNull();
  });

  it("失败时材料仍在列表里，并给出可读原因", async () => {
    mocks.listRecordings.mockResolvedValue({
      data: {
        data: [
          {
            id: 52,
            case_id: 7,
            kind: 1,
            file_name: "broken.wav",
            status: 3,
            error: "ASR 端点不可达",
            transcript: null,
            confirmed_communication_id: null,
            draft: null,
          },
        ],
      },
    });

    const wrapper = await mountPage();

    expect(wrapper.find('[data-testid="recording-list"]').text()).toContain("broken.wav");
    expect(wrapper.find('[data-testid="recording-error"]').text()).toContain("ASR 端点不可达");
    // 没抽到草稿 → 不给「确认」按钮
    expect(wrapper.find('[data-testid="recording-confirm"]').exists()).toBe(false);
  });

  it("已确认过的材料不再给「确认」按钮，并显示已落的沟通记录", async () => {
    mocks.listRecordings.mockResolvedValue({
      data: {
        data: [
          {
            ...RECORDINGS[0],
            confirmed_communication_id: 99,
          },
        ],
      },
    });

    const wrapper = await mountPage();

    expect(wrapper.find('[data-testid="recording-confirm"]').exists()).toBe(false);
    expect(wrapper.find('[data-testid="recording-confirmed"]').text()).toContain("99");
  });

  it("录音列表取不到时**不拖垮整页**（老会话没有新权限串 → 403）", async () => {
    // 权限是**登录那一刻的快照** → 部署前就已登录的顾问会话里没有 recording:query
    mocks.listRecordings.mockRejectedValue(new Error("无权限操作"));

    const wrapper = await mountPage();

    // 页面主体照常渲染（沟通区在默认视图里）
    expect(wrapper.find('[data-testid="case-communication-section"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="case-detail-error"]').exists()).toBe(false);
    // 录音区块降级成「没有材料」，而不是整页空白
    expect(wrapper.find('[data-testid="recording-list"]').text()).toContain("这一轮还没有上传聊天记录材料");

    // 别的视图也照常能开（录音列表取不到 ≠ 整个页面坏掉）
    await wrapper.find('[data-testid="case-view-tab-profile"]').trigger("click");
    await flushPromises();
    expect(wrapper.find('[data-testid="case-profile-section"]').exists()).toBe(true);

    await wrapper.find('[data-testid="case-view-tab-stage"]').trigger("click");
    await flushPromises();
    expect(wrapper.find('[data-testid="case-timeline"]').exists()).toBe(true);
  });
});
