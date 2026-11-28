/**
 * coach 模块 —— 面试结果判定（verdict）接口
 *
 * 契约来源：backend/app/plugin/module_coach/verdict/controller.py
 * 权限串：judge → module_coach:diagnosis:run；confirm → module_coach:case:patch
 *
 * **两步不可合并**（N2：AI 不直接写事实数据）：
 * - `judge` 只给**建议**，**一条都不落库**（不写小结、不改阶段、不写事件）；
 * - `confirm` 才是顾问确认落库的那一步（写轮次小结 + 轮次转「已复盘」+ 阶段流转 + 判定事件）。
 *
 * 所以前端也必须如实呈现这两步：**不能**做成「一键判定并落库」。
 */
import { request } from "@utils";

const API_PATH = "/coach/verdict";

const VerdictAPI = {
  /** AI 判定：只给建议，**不落库** */
  judge(body: VerdictJudgeForm) {
    return request<ApiResponse<VerdictTable>>({
      url: `${API_PATH}/judge`,
      method: "post",
      data: body,
    });
  },

  /** 顾问确认：落库 + 流转（reason 必填且不许纯空白） */
  confirm(body: VerdictConfirmForm) {
    return request<ApiResponse<VerdictConfirmTable>>({
      url: `${API_PATH}/confirm`,
      method: "post",
      data: body,
    });
  },
};

export default VerdictAPI;

/** 判定的取值域（唯一事实来源，与后端 VERDICTS 一致） */
export type VerdictValue = "success" | "unsuccess" | "uncertain";

/** 判定取值的中文名（与后端 VERDICT_LABELS 一致；前端只展示，不另编一套） */
export const VERDICT_LABELS: Record<VerdictValue, string> = {
  success: "面试成功",
  unsuccess: "面试未成功",
  uncertain: "待定",
};

/** AI 判定的请求体（round_id 不给时取最新一轮） */
export interface VerdictJudgeForm {
  case_id: number;
  round_id?: number | null;
}

/** 顾问确认的请求体 */
export interface VerdictConfirmForm {
  case_id: number;
  round_id?: number | null;
  verdict: VerdictValue;
  reason: string;
}

/** AI 判定的响应（**建议**，未落库） */
export interface VerdictTable extends BaseType {
  case_id?: number;
  round_id?: number | null;
  verdict?: VerdictValue;
  verdict_label?: string;
  reason?: string;
  evidence?: string;
  scene?: string;
  rubric_version?: number;
}

/** 顾问确认后的响应（**已落库的事实**） */
export interface VerdictConfirmTable extends BaseType {
  case_id?: number;
  round_id?: number | null;
  verdict?: VerdictValue;
  verdict_label?: string;
  reason?: string;
  stage?: number;
  round_status?: number;
  round_summary?: string;
}
