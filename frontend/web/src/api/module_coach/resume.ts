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
}
