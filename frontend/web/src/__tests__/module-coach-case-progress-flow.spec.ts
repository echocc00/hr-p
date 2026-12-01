/**
 * 案件流程图（两行流程链）—— 阶段链 + 轮次链的行为守护
 *
 * 覆盖七件事：
 * 1. 阶段链渲染全部阶段名（5 个主阶段 + 「已流失」分支），顺序与后端阶段机一致；
 * 2. **当前阶段**高亮（data-state="current"），走过的标 done，没到的标 todo；
 * 3. 「已流失」是**任意阶段可达**的终态：未流失时是 todo，流失后它才是 current，
 *    且主链节点标 terminated（链路到此为止，没走到的阶段不再走）；
 * 4. 轮次链逐轮渲染「第 N 轮 + 状态」，状态口径与后端一致；
 * 5. **当前轮** = **轮次序号最大的那一轮**（不回退指更早、还没收尾的轮次）；
 * 6. 顶部一句话结论把三件事说全：当前阶段 · 第几轮 · 该轮状态；
 * 7. 没有轮次时不白屏 —— 明确写「尚未开始沟通」。
 */
import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import CaseProgressFlow from "@/views/module_coach/case/components/CaseProgressFlow.vue";

/** 轮次：第 1 轮沟通中、第 2 轮已复盘 */
const ROUNDS = [
  { id: 11, case_id: 7, round_no: 1, status: 1, goal: "对齐岗位画像", summary: null },
  { id: 12, case_id: 7, round_no: 2, status: 2, goal: "打磨简历第 2 版", summary: "候选人认可改写方案" },
];

function stageNodes(wrapper: ReturnType<typeof mount>) {
  return wrapper.findAll('[data-testid="case-flow-stage"]');
}

function roundNodes(wrapper: ReturnType<typeof mount>) {
  return wrapper.findAll('[data-testid="case-flow-round"]');
}

describe("案件流程图 —— 阶段链", () => {
  it("渲染全部阶段名，顺序与后端阶段机一致（5 个主阶段 + 已流失分支）", () => {
    const wrapper = mount(CaseProgressFlow, { props: { stage: 2, rounds: ROUNDS } });

    const labels = stageNodes(wrapper).map((node) => node.text());
    expect(labels).toEqual(["待筛", "待沟通", "辅导中", "已面试", "已成交", "已流失"]);
  });

  it("当前阶段高亮，走过的标 done、没到的标 todo", () => {
    const wrapper = mount(CaseProgressFlow, { props: { stage: 2, rounds: ROUNDS } });

    const states = stageNodes(wrapper).map((node) => node.attributes("data-state"));
    // 0 待筛 / 1 待沟通 走过 → 2 辅导中 是当前 → 3、4 没到 → 5 流失分支还没走
    expect(states).toEqual(["done", "done", "current", "todo", "todo", "todo"]);

    const current = wrapper.find('[data-testid="case-flow-stage"][data-state="current"]');
    expect(current.text()).toBe("辅导中");
  });

  it("「已流失」是终态：流失后它才是当前，主链节点标 terminated", () => {
    const wrapper = mount(CaseProgressFlow, { props: { stage: 5, rounds: [] } });

    const states = stageNodes(wrapper).map((node) => node.attributes("data-state"));
    expect(states).toEqual(["terminated", "terminated", "terminated", "terminated", "terminated", "current"]);

    const current = wrapper.find('[data-testid="case-flow-stage"][data-state="current"]');
    expect(current.text()).toBe("已流失");
  });

  it("「已流失」画成分支（虚线连接 + 明说任意阶段可流失），不是主链的一环", () => {
    const wrapper = mount(CaseProgressFlow, { props: { stage: 1, rounds: [] } });

    // 连到「已流失」那一段是虚线，不是实线箭头
    const connectors = wrapper.findAll('[data-testid="case-flow-connector"]').map((node) => node.text());
    expect(connectors[connectors.length - 1]).toBe("┄");
    expect(connectors.slice(0, -1).every((text) => text === "→")).toBe(true);

    // 并且把「任意阶段可流失」写出来 —— 免得看成「只有成交后才会流失」
    expect(wrapper.find('[data-testid="case-flow-lost-hint"]').text()).toContain("任意阶段可流失");
  });
});

describe("案件流程图 —— 轮次链", () => {
  it("逐轮渲染「第 N 轮 + 状态」，状态口径与后端一致", () => {
    const wrapper = mount(CaseProgressFlow, { props: { stage: 2, rounds: ROUNDS } });

    const texts = roundNodes(wrapper).map((node) => node.text());
    expect(texts[0]).toContain("第 1 轮");
    expect(texts[0]).toContain("沟通中");
    expect(texts[1]).toContain("第 2 轮");
    expect(texts[1]).toContain("已复盘");
  });

  it("当前轮 = 轮次序号最大的那一轮", () => {
    const wrapper = mount(CaseProgressFlow, {
      props: {
        stage: 2,
        rounds: [
          { id: 11, round_no: 1, status: 2 },
          { id: 12, round_no: 2, status: 1 },
          { id: 13, round_no: 3, status: 0 },
        ],
      },
    });

    const current = wrapper.find('[data-testid="case-flow-round"][data-current="true"]');
    expect(current.text()).toContain("第 3 轮");
  });

  it("即使有更早的轮次没收尾，也不回退指它（实测踩过：第1轮挂在准备中、第2轮已复盘）", () => {
    const wrapper = mount(CaseProgressFlow, {
      props: {
        stage: 3,
        rounds: [
          { id: 11, round_no: 1, status: 0 },
          { id: 12, round_no: 2, status: 2 },
        ],
      },
    });

    // 案件在第 2 轮（已复盘），不是回到还挂着「准备中」的第 1 轮
    const current = wrapper.find('[data-testid="case-flow-round"][data-current="true"]');
    expect(current.text()).toContain("第 2 轮");
    expect(wrapper.find('[data-testid="case-flow-summary"]').text()).toBe("当前：已面试 · 第 2 轮（已复盘）");
  });

  it("全部轮次都结束时，当前轮 = 最后一轮", () => {
    const wrapper = mount(CaseProgressFlow, {
      props: {
        stage: 2,
        rounds: [
          { id: 11, round_no: 1, status: 2 },
          { id: 12, round_no: 2, status: 3 },
        ],
      },
    });

    const current = wrapper.find('[data-testid="case-flow-round"][data-current="true"]');
    expect(current.text()).toContain("第 2 轮");
  });

  it("轮次按序号升序画链，不依赖接口返回顺序；缺 id 的轮次也能标出当前轮", () => {
    const wrapper = mount(CaseProgressFlow, {
      props: {
        stage: 2,
        rounds: [
          { round_no: 2, status: 1 }, // 故意乱序，且缺 id
          { id: 11, round_no: 1, status: 2 },
        ],
      },
    });

    const texts = roundNodes(wrapper).map((node) => node.text());
    expect(texts[0]).toContain("第 1 轮");
    expect(texts[1]).toContain("第 2 轮");
    expect(wrapper.find('[data-testid="case-flow-round"][data-current="true"]').text()).toContain("第 2 轮");
  });

  it("轮次状态视觉状态区分开（准备中/沟通中/已复盘/已放弃）", () => {
    const wrapper = mount(CaseProgressFlow, {
      props: {
        stage: 2,
        rounds: [
          { id: 11, round_no: 1, status: 0 },
          { id: 12, round_no: 2, status: 1 },
          { id: 13, round_no: 3, status: 2 },
          { id: 14, round_no: 4, status: 3 },
        ],
      },
    });

    const states = roundNodes(wrapper).map((node) => node.attributes("data-state"));
    expect(states).toEqual(["pending", "active", "done", "dropped"]);
  });

  it("status=4 显示「已结束」（被下一轮接替的那一轮）", () => {
    const wrapper = mount(CaseProgressFlow, {
      props: {
        stage: 2,
        rounds: [
          { id: 11, round_no: 1, status: 4 },
          { id: 12, round_no: 2, status: 1 },
        ],
      },
    });

    expect(roundNodes(wrapper)[0]?.text()).toContain("已结束");
  });

  it("「已结束」画成 done（这一轮过去了），不是 dropped（不是被放弃）", () => {
    const wrapper = mount(CaseProgressFlow, {
      props: {
        stage: 2,
        rounds: [
          { id: 11, round_no: 1, status: 4 },
          { id: 12, round_no: 2, status: 1 },
        ],
      },
    });

    const states = roundNodes(wrapper).map((node) => node.attributes("data-state"));
    expect(states).toEqual(["done", "active"]);
  });
});

describe("案件流程图 —— 一句话结论与空态", () => {
  it("结论把三件事说全：当前阶段 · 第几轮 · 该轮状态", () => {
    const wrapper = mount(CaseProgressFlow, {
      props: {
        stage: 2,
        rounds: [
          { id: 11, round_no: 1, status: 2 },
          { id: 12, round_no: 2, status: 1 },
        ],
      },
    });

    expect(wrapper.find('[data-testid="case-flow-summary"]').text()).toBe("当前：辅导中 · 第 2 轮（沟通中）");
  });

  it("没有轮次时明确写「尚未开始沟通」，不留白屏", () => {
    const wrapper = mount(CaseProgressFlow, { props: { stage: 0, rounds: [] } });

    expect(wrapper.find('[data-testid="case-flow-summary"]').text()).toBe("当前：待筛 · 尚未开始沟通");
    expect(roundNodes(wrapper)).toHaveLength(0);
    expect(wrapper.find('[data-testid="case-flow-rounds-empty"]').exists()).toBe(true);
  });
});
