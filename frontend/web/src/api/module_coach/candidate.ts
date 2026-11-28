/**
 * coach 模块 —— 反馈与「方法论修订候选」接口（后端路由前缀 /coach/feedback）
 *
 * 契约来源：backend/app/plugin/module_coach/feedback/controller.py
 * 权限串：module_coach:feedback:{query,create}
 *
 * 语义要点（裁决 P）：
 * - `GET /coach/feedback/candidates` 返回的 `suggestion` 是**系统派生的修订说明**，
 *   **不是**猎头写的审核备注 —— 前端不得把它渲染成「猎头的理由 / 不采纳理由」。
 * - 猎头自己写下的原话只能通过 `GET /coach/feedback/list` 读到（案件维度，
 *   只返回当前用户可见案件的反馈，含 `reason` 原话）。
 */
import { request } from "@utils";

const API_PATH = "/coach/feedback";

const CandidateAPI = {
  /** 方法论修订候选（scene=resume|call）；status 过滤见 CandidateStatusFilter */
  listCandidates(scene: string, status: CandidateStatusFilter = "open") {
    return request<ApiResponse<CandidateTable[]>>({
      url: `${API_PATH}/candidates`,
      method: "get",
      params: { scene, status },
    });
  },

  /** 案件维度的审核反馈（含猎头原话 reason）；不传 case_id 则返回全部可见案件 */
  listFeedback(query?: FeedbackListQuery) {
    return request<ApiResponse<FeedbackTable[]>>({
      url: `${API_PATH}/list`,
      method: "get",
      params: query,
    });
  },

  /** 记录一条审核反馈 */
  createFeedback(body: FeedbackForm) {
    return request<ApiResponse<FeedbackTable>>({
      url: API_PATH,
      method: "post",
      data: body,
    });
  },
};

export default CandidateAPI;

/**
 * 候选清单的状态过滤（与后端 `CandidateStatusFilter` 逐字一致）
 *
 * - `open`（默认）：待审 + 已采纳 —— **已驳回的不占清单**（A1：清单要能消解）；
 * - `pending` / `adopted` / `rejected`：只看待审 / 已采纳 / 已驳回；
 * - `all`：三种状态全列（**过滤不吞信息**，已驳回查得到）。
 */
export type CandidateStatusFilter = "open" | "pending" | "adopted" | "rejected" | "all";

/** 反馈列表查询参数 */
export interface FeedbackListQuery {
  case_id?: number;
}

/** 记录反馈的请求体 */
export interface FeedbackForm {
  /** 目标类型：1 诊断 2 沟通 */
  target_type: number;
  target_id: number;
  /** 决策：1 采纳 2 不采纳 3 改写 */
  decision: number;
  reason?: string | null;
  rubric_dim?: string | null;
}

/** 反馈记录（猎头原话在 reason 里） */
export interface FeedbackTable extends BaseType {
  case_id?: number | null;
  target_type?: number;
  target_id?: number;
  decision?: number;
  reason?: string | null;
  rubric_dim?: string | null;
}

/** 方法论修订候选 */
export interface CandidateTable extends BaseType {
  scene?: string;
  dimension_key?: string;
  /** 方法论维度中文名（后端按当前生效方法论解析，缺名时回落成 dimension_key） */
  dimension_name?: string;
  /** 方法论出处 */
  source_ref?: string;
  /** 系统派生的修订说明（零用户输入） */
  suggestion?: string;
  /** 证据计数：该维度被否过的不同漏洞数 */
  evidence_count?: number;
  /** 状态：0 待审 1 已采纳 2 已驳回 */
  status?: number;
}
