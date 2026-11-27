/**
 * coach 模块 —— 候选人简历（resume）接口
 *
 * 契约来源：backend/app/plugin/module_coach/resume/controller.py
 * 权限串：module_coach:resume:{query,detail,create}
 *
 * 上传必须是 multipart/form-data（file + Form 字段 case_id），不能用 JSON。
 */
import { request } from "@utils";

const API_PATH = "/coach/resume";

const ResumeAPI = {
  /** 上传简历：FormData 里带 file 与 case_id 两个字段 */
  uploadResume(body: FormData) {
    return request<ApiResponse<ResumeTable>>({
      url: `${API_PATH}/upload`,
      method: "post",
      data: body,
      headers: {
        "Content-Type": "multipart/form-data",
      },
    });
  },

  detailResume(id: number) {
    return request<ApiResponse<ResumeTable>>({
      url: `${API_PATH}/detail/${id}`,
      method: "get",
    });
  },

  resumeText(id: number) {
    return request<ApiResponse<string>>({
      url: `${API_PATH}/text/${id}`,
      method: "get",
    });
  },

  listResume(query: ResumePageQuery) {
    return request<ApiResponse<PageResult<ResumeTable>>>({
      url: `${API_PATH}/list`,
      method: "get",
      params: query,
    });
  },

  /** 抽取（或重抽）简历结构化信息 */
  extractResume(id: number) {
    return request<ApiResponse<ResumeTable>>({
      url: `${API_PATH}/${id}/extract`,
      method: "post",
    });
  },
};

export default ResumeAPI;

/** 简历分页查询参数 */
export interface ResumePageQuery extends PageQuery, UserByQueryParams {
  case_id?: number;
  file_name?: string;
  /** 解析状态：0 待解析 1 已解析 2 解析失败 */
  status?: number;
}

/** 简历行数据 */
export interface ResumeTable extends BaseType {
  case_id?: number;
  file_name?: string;
  storage_path?: string;
  file_size?: number;
  mime_type?: string;
  raw_text?: string | null;
  status?: number;
  parse_error?: string | null;
  /** 结构化抽取状态：0 未抽取 1 已抽取 2 抽取失败 */
  structure_status?: number;
  /** 结构化抽取失败原因 */
  structure_error?: string | null;
  /** AI 从简历里抽到的结构化信息（**待确认**，不自动写档案） */
  structure?: ResumeStructure | null;
}

/**
 * AI 从简历里抽到的结构化信息
 *
 * **这是「待确认」区的数据源** —— 前端只原样展示 + 提供「应用」动作，
 * 不自己解析、不自己映射到档案字段（映射口径在后端，用户决策② / N2）。
 */
export interface ResumeStructure {
  name?: string | null;
  phone?: string | null;
  email?: string | null;
  summary?: string | null;
  /** 工作经历（**按时间倒序**，最近的一段在最前） */
  experiences?: {
    company?: string | null;
    title?: string | null;
    period?: string | null;
    bullets?: string[];
  }[];
  education?: string[];
  skills?: string[];
  projects?: string[];
}
