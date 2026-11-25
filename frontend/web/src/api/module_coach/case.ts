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
