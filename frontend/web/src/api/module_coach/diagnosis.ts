/**
 * coach 模块 —— 简历诊断（diagnosis）接口
 *
 * 契约来源：backend/app/plugin/module_coach/diagnosis/controller.py
 * 权限串：module_coach:diagnosis:{run,detail,patch}
 *
 * 幂等键是 (case_id, resume_id, rubric_version) —— 诊断必须针对某一份简历，
 * 不能只对着案件。
 */
import { request } from "@utils";

const API_PATH = "/coach/diagnosis";

const DiagnosisAPI = {
  /** 执行诊断：必须同时给出案件与简历 */
  runDiagnosis(body: DiagnosisRunForm) {
    return request<ApiResponse<DiagnosisTable>>({
      url: `${API_PATH}/run`,
      method: "post",
      data: body,
    });
  },

  /**
   * 执行**聊天记录**诊断（call 场景）：针对某一轮沟通，不针对简历。
   *
   * 幂等键是 (case_id, round_id, rubric_version) —— 同一轮同一版方法论重复诊断
   * 返回同一份报告（轮次不明时**不做幂等**：宁可多一份，也不返回可能过期的旧报告）。
   */
  diagnoseChat(body: DiagnosisChatRunForm) {
    return request<ApiResponse<DiagnosisTable>>({
      url: `${API_PATH}/chat`,
      method: "post",
      data: body,
    });
  },

  detailDiagnosis(id: number) {
    return request<ApiResponse<DiagnosisTable>>({
      url: `${API_PATH}/detail/${id}`,
      method: "get",
    });
  },

  /** 逐条审核漏洞：adopt_state 0 未审 / 1 采纳 / 2 不采纳 / 3 改写 */
  patchFinding(id: number, body: FindingStateForm) {
    return request<ApiResponse<FindingTable>>({
      url: `${API_PATH}/finding/${id}`,
      method: "patch",
      data: body,
    });
  },
};

export default DiagnosisAPI;

/** 执行诊断的请求体 */
export interface DiagnosisRunForm {
  case_id: number;
  resume_id: number;
}

/** 聊天记录诊断的请求体（round_id 不给时取最新一轮） */
export interface DiagnosisChatRunForm {
  case_id: number;
  round_id?: number | null;
}

/** 逐条审核的请求体 */
export interface FindingStateForm {
  adopt_state: number;
  adopt_note?: string | null;
}

/** 诊断报告响应 */
export interface DiagnosisTable extends BaseType {
  case_id?: number;
  /** 诊断场景：resume 简历 / call 聊天记录 —— 页面据此区分「诊断的是简历还是这一轮沟通」 */
  scene?: string;
  resume_id?: number;
  /** 被诊断的沟通轮次（call 场景有值） */
  round_id?: number | null;
  rubric_version?: number;
  rubric_checksum?: string;
  model_name?: string;
  findings_json?: string | null;
  overall_score?: number | null;
  findings?: FindingTable[];
}

/** 单条漏洞 */
export interface FindingTable extends BaseType {
  case_id?: number;
  report_id?: number;
  dimension_key?: string;
  /** 方法论维度中文名（后端按报告那一版方法论解析，缺名时回落成 dimension_key） */
  dimension_name?: string;
  /** 严重度 1 轻微 2 一般 3 严重 */
  severity?: number;
  evidence?: string;
  suggestion?: string;
  before_text?: string;
  after_text?: string;
  source_ref?: string;
  adopt_state?: number;
  adopt_note?: string | null;
}
