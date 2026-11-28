/**
 * coach 模块 —— 方法论引擎（rubric）接口
 *
 * 契约来源：backend/app/plugin/module_coach/rubric/controller.py
 * 权限串：module_coach:rubric:{query,detail,diff}
 */
import { request } from "@utils";

const API_PATH = "/coach/rubric";

const RubricAPI = {
  /** 当前生效的方法论快照 */
  currentRubric(scene: string) {
    return request<ApiResponse<RubricSnapshotTable>>({
      url: `${API_PATH}/current/${scene}`,
      method: "get",
    });
  },

  /** 方法论版本列表 */
  listRubric(query: RubricPageQuery) {
    return request<ApiResponse<PageResult<RubricVersionTable>>>({
      url: `${API_PATH}/list`,
      method: "get",
      params: query,
    });
  },

  /** 两个方法论版本的差异 */
  diffRubric(scene: string, query: RubricDiffQuery) {
    return request<ApiResponse<RubricDiffTable>>({
      url: `${API_PATH}/diff/${scene}`,
      method: "get",
      params: query,
    });
  },

  /**
   * 候选的**猎头原话**证据（仅平台管理员，只读；A2）
   *
   * 语义要点（裁决 P）：
   * - 候选表不套 data_scope → 候选清单里**没有**原话；原话只留在案件维度的
   *   `coach_feedback.reason`；
   * - 这个端点是**按需、只读**的读出口，让管理员判断「这条候选该不该进方法论」
   *   时手里有证据；端点级挂管理员权限串，服务层再过 `ensure_admin()`。
   */
  listCandidateEvidence(candidateId: number, query?: CandidateEvidenceQuery) {
    return request<ApiResponse<CandidateEvidenceTable[]>>({
      url: `${API_PATH}/candidate/${candidateId}/evidence`,
      method: "get",
      params: query,
    });
  },
};

export default RubricAPI;

/** 方法论版本分页查询参数 */
export interface RubricPageQuery extends PageQuery {
  /** 场景：resume|call */
  scene?: string;
}

/** 版本对比查询参数 */
export interface RubricDiffQuery {
  from_version: number;
  to_version: number;
}

/** 候选原话查询参数 */
export interface CandidateEvidenceQuery {
  /** 只看某个案件的证据 */
  case_id?: number;
}

/** 候选的猎头原话证据 */
export interface CandidateEvidenceTable extends BaseType {
  /** 所属案件ID（沟通类反馈无案件时为空） */
  case_id?: number | null;
  /** 被否的诊断漏洞ID */
  target_id?: number;
  /** 猎头写下的原话 */
  reason?: string | null;
}

/** 方法论快照 */
export interface RubricSnapshotTable {
  scene?: string;
  version?: number;
  dimensions?: RubricDimensionTable[];
  checksum?: string;
}

/** 方法论维度 */
export interface RubricDimensionTable {
  key?: string;
  name?: string;
  weight?: number;
  criteria?: RubricCriterionTable[];
  source_ref?: string;
}

/** 维度档位 */
export interface RubricCriterionTable {
  level?: number;
  desc?: string;
  evidence_hint?: string | null;
}

/** 方法论版本记录 */
export interface RubricVersionTable extends BaseType {
  scene?: string;
  version?: number;
  /** 状态：1 生效 0 历史 */
  status?: number;
  file_path?: string;
  checksum?: string;
  published_at?: string | null;
  published_by?: number | null;
}

/** 版本差异 */
export interface RubricDiffTable {
  scene?: string;
  from_version?: number;
  to_version?: number;
  added?: string[];
  removed?: string[];
  changed?: RubricDimensionDiffTable[];
  unchanged?: string[];
}

/** 维度级差异 */
export interface RubricDimensionDiffTable {
  key?: string;
  name?: string;
  weight_before?: number | null;
  weight_after?: number | null;
  source_ref_before?: string | null;
  source_ref_after?: string | null;
  criteria_before?: RubricCriterionTable[];
  criteria_after?: RubricCriterionTable[];
}
