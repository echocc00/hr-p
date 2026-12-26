/**
 * coach 模块 —— 首轮深度沟通（firstcall）接口
 *
 * 契约来源：backend/app/plugin/module_coach/firstcall/controller.py
 * 权限串：复用 module_coach:case:{query,detail,create,update}（不新增权限按钮）
 *
 * **AI 只预判、不判定**：生成出来的 20 个点初始一律 `verdict="待确认"` /
 * `strength=""` / `evidence=""`，命中/排除只能由顾问回填后 PATCH 保存。
 *
 * **生成不幂等**：每次 `generateBrief` 都落一份新版本快照（version 递增），
 * 旧版本判定不会被改写；`updateBrief` 幂等（重复 confirm 不再写事件）。
 *
 * 材料类型 / 可信度 / 判定 / 强度的取值必须与后端
 * `backend/app/plugin/module_coach/firstcall/constants.py` 逐字一致。
 */
import { request } from "@utils";

const API_PATH = "/coach/first-call";

/** 材料类型选项（值与后端 SOURCE_TYPE_LABELS 一致） */
export const SOURCE_TYPE_OPTIONS: { value: string; label: string }[] = [
  { value: "web_person", label: "网搜·个人" },
  { value: "web_company", label: "网搜·公司" },
  { value: "market", label: "市场反馈" },
  { value: "internal", label: "内线·转介绍" },
  { value: "other", label: "其他" },
];

/** 可信度选项（与后端 CREDIBILITIES 一致） */
export const CREDIBILITY_OPTIONS: string[] = ["高", "中", "低"];

/** 判定选项（与后端 VERDICTS 一致；AI 初始恒为「待确认」） */
export const VERDICT_OPTIONS: string[] = ["待确认", "命中", "排除"];

/** 强度选项（"" = 留空；与后端 STRENGTHS 一致） */
export const STRENGTH_OPTIONS: string[] = ["", "强", "中", "弱"];

const FirstCallAPI = {
  /** 列出某个案件的首轮沟通材料 */
  listMaterials(caseId: number) {
    return request<ApiResponse<FirstCallMaterial[]>>({
      url: `${API_PATH}/materials`,
      method: "get",
      params: { case_id: caseId },
    });
  },

  /** 录入一条网搜 / 内线材料 */
  addMaterial(body: FirstCallMaterialForm) {
    return request<ApiResponse<FirstCallMaterial>>({
      url: `${API_PATH}/materials`,
      method: "post",
      data: body,
    });
  },

  /** 删除一条材料（不影响已生成的要点快照） */
  deleteMaterial(id: number) {
    return request<ApiResponse<null>>({
      url: `${API_PATH}/materials/${id}`,
      method: "delete",
    });
  },

  /** 生成首轮深度沟通要点（新版本快照；不幂等） */
  generateBrief(caseId: number) {
    return request<ApiResponse<FirstCallBrief>>({
      url: `${API_PATH}/generate`,
      method: "post",
      data: { case_id: caseId },
    });
  },

  /** 列出某个案件的首轮沟通要点（版本倒序） */
  listBriefs(caseId: number) {
    return request<ApiResponse<FirstCallBrief[]>>({
      url: `${API_PATH}/briefs`,
      method: "get",
      params: { case_id: caseId },
    });
  },

  /** 读取一份要点快照 */
  getBrief(id: number) {
    return request<ApiResponse<FirstCallBrief>>({
      url: `${API_PATH}/briefs/${id}`,
      method: "get",
    });
  },

  /** 回填判定 / 确认定稿（幂等） */
  updateBrief(id: number, body: FirstCallBriefUpdate) {
    return request<ApiResponse<FirstCallBrief>>({
      url: `${API_PATH}/briefs/${id}`,
      method: "patch",
      data: body,
    });
  },
};

export default FirstCallAPI;

/** 一条首轮沟通材料 */
export interface FirstCallMaterial extends BaseType {
  case_id: number;
  /** web_person / web_company / market / internal / other */
  source_type: string;
  title: string;
  url?: string | null;
  content?: string;
  /** 高 / 中 / 低 */
  credibility?: string;
  collected_at?: string | null;
}

/** 录入材料的请求体 */
export interface FirstCallMaterialForm {
  case_id: number;
  source_type: string;
  title: string;
  url?: string | null;
  content: string;
  credibility?: string | null;
  collected_at?: string | null;
}

/** 一条事实（必须挂回输入来源 S1..Sn） */
export interface FirstCallFact {
  id: string;
  source_id: string;
  source_type: string;
  source_ref: string;
  content: string;
  value: string;
  credibility: string;
}

/** 一个切入点（1–3 个，按优先级） */
export interface FirstCallEntryPoint {
  priority: number;
  type: string;
  basis_fact_ids: string[];
  script: string;
  basis_status: string;
}

/** 一个动力/阻力点（key 取 M1..M10 / R1..R10） */
export interface FirstCallPoint {
  key: string;
  name: string;
  prediction: string;
  basis_fact_ids: string[];
  light_question: string;
  deep_question: string;
  hit_signal: string;
  leverage: string;
  elimination: string;
  basis_status: string;
  verdict: string;
  strength: string;
  evidence: string;
}

/** 一条收尾必确认项（key 取 C1..C4） */
export interface FirstCallClosingCheck {
  key: string;
  name: string;
  question: string;
  answer_hint: string;
}

/** 一条异议应对 */
export interface FirstCallObjection {
  candidate_says: string;
  response: string;
}

/** 结构化话术 */
export interface FirstCallScript {
  opening_30s: string;
  entry: string;
  transition: string;
  motivation_probes: string[];
  resistance_reframes: string[];
  objection_handling: FirstCallObjection[];
  closing_next_step: string;
  structured_pitch: string;
}

/** 要点快照正文（与后端 FirstCallBriefOut 对应） */
export interface FirstCallBriefBody {
  candidate_snapshot: string;
  career_problem_type: string;
  career_problem_reason: string;
  call_goal: string;
  goal_reason: string;
  facts: FirstCallFact[];
  entry_points: FirstCallEntryPoint[];
  motivations: FirstCallPoint[];
  resistances: FirstCallPoint[];
  closing_checks: FirstCallClosingCheck[];
  notice_points: string[];
  script: FirstCallScript;
}

/** 一份首轮深度沟通要点（version 严格递增；status 0 草稿 1 已确认） */
export interface FirstCallBrief {
  id: number;
  case_id: number;
  version: number;
  status: number;
  created_time?: string | null;
  brief: FirstCallBriefBody;
}

/** 单点判定回填 */
export interface FirstCallPointUpdate {
  key: string;
  verdict: string;
  strength?: string;
  evidence?: string;
}

/** 回填判定 / 确认定稿的请求体 */
export interface FirstCallBriefUpdate {
  point_updates: FirstCallPointUpdate[];
  confirm?: boolean;
}
