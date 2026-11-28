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

  /**
   * 把简历的 AI 抽取结果应用到档案（**只填空位**，不覆盖顾问手填的值）
   *
   * 契约来源：backend/app/plugin/module_coach/case/controller.py
   * 权限串：module_coach:case:update
   */
  applyProfile(body: CaseProfileApplyForm) {
    return request<ApiResponse<CaseTable>>({
      url: `${API_PATH}/apply-profile`,
      method: "post",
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

  /**
   * 案件的沟通轮次（一轮沟通的**容器**）
   *
   * 契约来源：backend/app/plugin/module_coach/case/controller.py
   * 权限串：module_coach:case:detail
   */
  listRounds(caseId: number) {
    return request<ApiResponse<CaseRound[]>>({
      url: `${API_PATH}/rounds/${caseId}`,
      method: "get",
    });
  },

  /** 新建一轮沟通（轮次序号由后端按案件内递增分配） */
  createRound(body: CaseRoundCreateForm) {
    return request<ApiResponse<CaseRound>>({
      url: `${API_PATH}/rounds`,
      method: "post",
      data: body,
    });
  },

  /** 流转轮次状态（0 准备中 / 1 沟通中 / 2 已复盘 / 3 已放弃） */
  updateRoundStatus(id: number, body: CaseRoundStatusForm) {
    return request<ApiResponse<CaseRound>>({
      url: `${API_PATH}/round/${id}`,
      method: "patch",
      data: body,
    });
  },

  /**
   * 案件的沟通记录（一轮沟通的**内容**）
   *
   * 契约来源：backend/app/plugin/module_coach/case/controller.py
   * 权限串：module_coach:case:detail
   */
  listCommunications(caseId: number) {
    return request<ApiResponse<CaseCommunication[]>>({
      url: `${API_PATH}/communications/${caseId}`,
      method: "get",
    });
  },

  /** 录入一条沟通记录 */
  createCommunication(body: CaseCommunicationCreateForm) {
    return request<ApiResponse<CaseCommunication>>({
      url: `${API_PATH}/communications`,
      method: "post",
      data: body,
    });
  },

  /**
   * 生成沟通提纲（沟通前准备）
   *
   * 契约来源：backend/app/plugin/module_coach/callprep/controller.py
   * 权限串：module_coach:case:create（与「建轮次」「录沟通」同一档）
   *
   * `round_id` 留空 → 后端自动开一轮；提纲正文只入库、只经接口读出。
   */
  generateCallPrep(body: CallPrepGenerateForm) {
    return request<ApiResponse<CallPrep>>({
      url: `${API_PATH}/call-prep`,
      method: "post",
      data: body,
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
  /** 案件ID集合（待办卡下钻用；数组会被序列化成 ids=1&ids=2） */
  ids?: number[];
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
  /** 已沟通轮次数（0 = 还没聊过）—— 列表上一眼看出这个人聊了几轮 */
  round_count?: number;
  // ── 档案（客户信息）字段：档案 = 案件（用户决策①）────────────────
  /** 手机号 */
  phone?: string | null;
  /** 微信 */
  wechat?: string | null;
  /** 邮箱 */
  email?: string | null;
  /** 来源渠道 */
  source?: string | null;
  /** 当前公司 */
  current_company?: string | null;
  /** 当前职位 */
  current_title?: string | null;
  /** 期望薪资（自由文本） */
  expected_salary?: string | null;
  /** 意向强度：0 未知 1 很低 2 较低 3 一般 4 较高 5 很高 */
  intention?: number | null;
  /** 标签（逗号分隔） */
  tags?: string | null;
  /** 备注 */
  notes?: string | null;
}

/** 新增 / 编辑案件表单 */
export interface CaseForm extends BaseFormType {
  name?: string;
  job_title?: string;
  job_company?: string;
  jd_text?: string;
  // ── 档案（客户信息）字段 ────────────────────────────────
  phone?: string;
  wechat?: string;
  email?: string;
  source?: string;
  current_company?: string;
  current_title?: string;
  expected_salary?: string;
  /** 意向强度（null = 清空；0-5） */
  intention?: number | null;
  tags?: string;
  notes?: string;
}

/** 把简历的 AI 抽取结果应用到档案的入参 */
export interface CaseProfileApplyForm {
  case_id: number;
  resume_id: number;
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

/**
 * 沟通轮次（一轮沟通的容器）
 *
 * 轮次序号是**案件内**递增（从 1 开始），不是全局序号。
 */
export interface CaseRound {
  id?: number;
  case_id?: number;
  /** 轮次序号（案件内递增，从 1 开始） */
  round_no?: number;
  /** 轮次状态：0 准备中 1 沟通中 2 已复盘 3 已放弃 */
  status?: number;
  /** 本轮目标 */
  goal?: string | null;
  /** 沟通开始时间 */
  started_at?: string | null;
  /** 沟通结束时间 */
  ended_at?: string | null;
  /** 本轮小结 */
  summary?: string | null;
  created_time?: string | null;
}

/** 新建轮次表单（轮次序号由后端分配，不接受前端指定） */
export interface CaseRoundCreateForm {
  case_id: number;
  goal?: string;
}

/** 轮次状态流转表单 */
export interface CaseRoundStatusForm {
  status: number;
  summary?: string;
}

/**
 * 沟通记录（一轮沟通的内容）
 *
 * 内容字段是**用户自由文本**：只入库、只经接口读出，不落任何仓库文件（G10）。
 */
export interface CaseCommunication {
  id?: number;
  case_id?: number;
  /** 所属轮次 ID（可空 —— 未归轮的沟通先记着） */
  round_id?: number | null;
  /** 来源：0 人工录入 1 AI 产出 */
  kind?: number;
  /** 沟通目标 */
  goal?: string | null;
  /** 沟通内容原文 */
  discussed?: string | null;
  /** 候选人顾虑 */
  concerns?: string | null;
  /** 沟通结论 */
  outcome?: string | null;
  /** 下一步动作 */
  next_action?: string | null;
  /** 写者 ID */
  created_id?: number | null;
  created_time?: string | null;
}

/** 录入沟通记录表单 */
export interface CaseCommunicationCreateForm {
  case_id: number;
  round_id?: number | null;
  kind?: number;
  goal?: string;
  discussed?: string;
  concerns?: string;
  outcome?: string;
  next_action?: string;
}

/**
 * 沟通提纲（沟通前准备的产出）
 *
 * 五段都是**自由文本**：本次目标 / 必问清单 / 建议话术 / 风险预警 / 收尾确认项。
 * 后端按行存、按行读出 —— 前端**不解析**内容，只原样展示（不加工、不补写）。
 */
export interface CallPrep extends BaseType {
  case_id?: number;
  /** 提纲归属的轮次 ID */
  round_id?: number;
  /** 装配本次提纲所用的方法论版本号 */
  rubric_version?: number;
  /** 本次目标 */
  goals?: string;
  /** 必问清单 */
  must_ask?: string;
  /** 建议话术 */
  talking_points?: string;
  /** 风险预警 */
  risks?: string;
  /** 收尾确认项 */
  closings?: string;
}

/** 生成沟通提纲表单（round_id 留空则由后端自动开一轮） */
export interface CallPrepGenerateForm {
  case_id: number;
  round_id?: number | null;
}
