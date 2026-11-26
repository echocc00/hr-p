/**
 * coach 模块 —— 案件（case）接口
 *
 * 契约来源：backend/app/plugin/module_coach/case/controller.py
 * 权限串：module_coach:case:{query,detail,create,update,delete,patch}
 *
 * 一个文件只服务一个后端路由前缀（与 api/module_system/* 的组织方式一致）。
 */
import { request } from "@utils";

const API_PATH = "/coach/case";

const CaseAPI = {
  listCase(query: CasePageQuery) {
    return request<ApiResponse<PageResult<CaseTable>>>({
      url: `${API_PATH}/list`,
      method: "get",
      params: query,
    });
  },

  detailCase(id: number) {
    return request<ApiResponse<CaseTable>>({
      url: `${API_PATH}/detail/${id}`,
      method: "get",
    });
  },

  createCase(body: CaseForm) {
    return request<ApiResponse<CaseTable>>({
      url: `${API_PATH}/create`,
      method: "post",
      data: body,
    });
  },

  updateCase(id: number, body: CaseForm) {
    return request<ApiResponse<CaseTable>>({
      url: `${API_PATH}/update/${id}`,
      method: "put",
      data: body,
    });
  },

  updateCaseStage(id: number, body: CaseStageForm) {
    return request<ApiResponse<CaseTable>>({
      url: `${API_PATH}/stage/${id}`,
      method: "patch",
      data: body,
    });
  },

  deleteCase(body: number[]) {
    return request<ApiResponse>({
      url: `${API_PATH}/delete`,
      method: "delete",
      data: body,
    });
  },

  /**
   * 案件事件时间轴（只追加的事件流，按发生时间升序）
   *
   * 契约来源：backend/app/plugin/module_coach/case/event_controller.py
   * 权限串：module_coach:case:detail（时间轴是案件详情的一部分）
   */
  timeline(caseId: number) {
    return request<ApiResponse<CaseEvent[]>>({
      url: `${API_PATH}/timeline/${caseId}`,
      method: "get",
    });
  },
};

export default CaseAPI;

/** 案件分页查询参数：分页参数与业务过滤字段并列传 */
export interface CasePageQuery extends PageQuery, UserByQueryParams {
  name?: string;
  job_title?: string;
  job_company?: string;
  stage?: number;
  owner_id?: number;
}

/** 案件行数据 */
export interface CaseTable extends BaseType {
  name?: string;
  job_title?: string;
  job_company?: string;
  jd_text?: string;
  /** 阶段：0 待筛 1 待沟通 2 辅导中 3 已面试 4 已成交 5 已流失 */
  stage?: number;
  owner_id?: number;
  /**
   * 允许流转到的下一阶段（后端阶段机口径）
   *
   * 前端**不猜**下一步（早先的 `(stage + 1) % 6` 会在「已流失」这种终态上
   * 发出必然被拒的请求）→ 只展示后端给的合法去向；空数组 = 无处可去。
   */
  allowed_next_stages?: number[];
}

/** 新增 / 编辑案件表单 */
export interface CaseForm extends BaseFormType {
  name?: string;
  job_title?: string;
  job_company?: string;
  jd_text?: string;
}

/** 阶段流转表单 */
export interface CaseStageForm {
  stage: number;
}

/**
 * 案件事件（只追加）
 *
 * 后端事件表**没有** uuid / created_time / updated_time / is_deleted
 * （只追加的流水表没有「改」与「删」这两件事），
 * 故这里**不继承** BaseType —— 继承只会带来一排恒为 undefined 的假字段。
 */
export interface CaseEvent {
  id?: number;
  case_id?: number;
  /** 事件类型：如 case.stage_changed / diagnosis.completed */
  event_type?: string;
  /** 事件载荷（只装系统派生的事实） */
  payload?: Record<string, unknown> | null;
  /** 触发人 ID */
  actor_id?: number | null;
  /** 发生时间 */
  occurred_at?: string | null;
}
