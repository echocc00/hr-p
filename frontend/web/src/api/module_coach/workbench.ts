/**
 * coach 模块 —— 员工岗位工作台（workbench）接口
 *
 * 契约来源：backend/app/plugin/module_coach/case/workbench_controller.py
 * 权限串：module_coach:case:query（与「我的工作台」菜单行同一个串，不新增权限串）
 *
 * 两个端点都按**案件可见性**过滤（后端口径：底座条件 OR 归属人是本人）。
 */
import { request } from "@utils";

const API_PATH = "/coach/workbench";

const WorkbenchAPI = {
  /** 工作台聚合：四类待办 + 阶段分布 + 最近事件流 + 我的案件 */
  summary() {
    return request<ApiResponse<WorkbenchSummary>>({
      url: `${API_PATH}/summary`,
      method: "get",
    });
  },

  /** 某个案件在工作台里的详情（案件 + 事件 + 轮次 + 沟通记录） */
  caseDetail(id: number) {
    return request<ApiResponse<WorkbenchCaseDetail>>({
      url: `${API_PATH}/case/${id}`,
      method: "get",
    });
  },
};

export default WorkbenchAPI;

/** 四类待办计数（按**案件**计数，不是按条目计数） */
export interface WorkbenchTodo {
  /** 待诊断：还没诊断过、且流程仍在进行中的案件 */
  diagnose?: number;
  /** 待审核：有未审诊断漏洞的案件 */
  review?: number;
  /** 待准备：有「准备中」沟通轮次的案件 */
  prep?: number;
  /** 待跟进：有「沟通中」沟通轮次的案件 */
  followup?: number;
  /**
   * 每类待办对应的**案件 id 列表**（点待办卡下钻用）
   *
   * id 由**后端**给出 —— 「哪些案件算待诊断」是后端口径，
   * 前端自己推断就会与后端分叉。
   */
  case_ids?: Record<string, number[]>;
}

/** 工作台里的案件摘要 */
export interface WorkbenchCase extends BaseType {
  name?: string;
  /** 阶段：0 待筛 1 待沟通 2 辅导中 3 已面试 4 已成交 5 已流失 */
  stage?: number;
  job_title?: string | null;
  job_company?: string | null;
  owner_id?: number | null;
  /** 已沟通轮次数（0 = 还没聊过）—— 工作台上一眼看出这个人聊了几轮 */
  round_count?: number;
}

/** 案件事件（只追加） */
export interface WorkbenchEvent {
  id?: number;
  case_id?: number;
  /** 案件候选人姓名（聚合时带出来，省得前端再查一次） */
  case_name?: string;
  event_type?: string;
  occurred_at?: string | null;
  actor_id?: number | null;
}

/** 沟通轮次摘要 */
export interface WorkbenchRound {
  id?: number;
  case_id?: number;
  round_no?: number;
  /** 轮次状态：0 准备中 1 沟通中 2 已复盘 3 已放弃 */
  status?: number;
  goal?: string | null;
  summary?: string | null;
  started_at?: string | null;
  ended_at?: string | null;
}

/** 沟通记录摘要（内容是用户自由文本：只经接口读出） */
export interface WorkbenchCommunication {
  id?: number;
  case_id?: number;
  round_id?: number | null;
  kind?: number;
  goal?: string | null;
  discussed?: string | null;
  concerns?: string | null;
  outcome?: string | null;
  next_action?: string | null;
}

/** 工作台聚合结果 */
export interface WorkbenchSummary {
  todo?: WorkbenchTodo;
  /** 阶段 → 计数（恒含 0~5 六个阶段，缺失的给 0） */
  by_stage?: Record<string, number>;
  recent_events?: WorkbenchEvent[];
  /** 我的案件（可见范围内的） */
  cases?: WorkbenchCase[];
  /** 可见案件总数 */
  total_cases?: number;
}

/** 工作台案件详情 */
export interface WorkbenchCaseDetail {
  case?: WorkbenchCase;
  events?: WorkbenchEvent[];
  rounds?: WorkbenchRound[];
  communications?: WorkbenchCommunication[];
}
