/**
 * coach 模块 —— 聊天记录材料（录音 / 文字）接口
 *
 * 契约来源：backend/app/plugin/module_coach/recording/controller.py
 * 权限串：module_coach:recording:{create,query}
 *
 * 上传必须是 multipart/form-data（file 或 text + Form 字段 case_id），不能用 JSON。
 *
 * **语义**：上传返回的是**草稿**（AI 抽到的沟通要点），不是沟通记录 ——
 * 顾问点「确认」才落沟通记录（后端口径，N2 同一条原则：AI 不直接写事实数据）。
 */
import { request } from "@utils";

import type { CaseCommunication } from "./case";

const API_PATH = "/coach/recording";

const RecordingAPI = {
  /** 上传聊天记录材料（录音或文字）：FormData 里带 file / text 与 case_id */
  uploadRecording(body: FormData) {
    return request<ApiResponse<RecordingTable>>({
      url: `${API_PATH}/upload`,
      method: "post",
      data: body,
      headers: {
        "Content-Type": "multipart/form-data",
      },
    });
  },

  /** 确认抽取草稿 → 落沟通记录（幂等：重复确认不会落两条） */
  confirmRecording(id: number, body: { case_id: number; round_id?: number | null }) {
    return request<ApiResponse<CaseCommunication>>({
      url: `${API_PATH}/${id}/confirm`,
      method: "post",
      data: body,
    });
  },

  detailRecording(id: number) {
    return request<ApiResponse<RecordingTable>>({
      url: `${API_PATH}/detail/${id}`,
      method: "get",
    });
  },

  /** 列出某个案件的聊天记录材料 */
  listRecordings(caseId: number) {
    return request<ApiResponse<RecordingTable[]>>({
      url: `${API_PATH}/list`,
      method: "get",
      params: { case_id: caseId },
    });
  },
};

export default RecordingAPI;

/** 聊天记录材料行数据 */
export interface RecordingTable extends BaseType {
  case_id?: number;
  round_id?: number | null;
  /** 材料类型：0 文字 1 语音 */
  kind?: number;
  file_name?: string;
  storage_path?: string;
  file_size?: number;
  mime_type?: string | null;
  duration_seconds?: number | null;
  /** 转写全文（语音材料转写后的文字） */
  transcript?: string | null;
  /** 分说话人结果 */
  speakers?: Record<string, unknown>[];
  /** 处理状态：0 待处理 1 已转写 2 已抽取 3 失败 */
  status?: number;
  /** 失败原因（转写或抽取失败时） */
  error?: string | null;
  /** 确认后落下的沟通记录 ID（**幂等确认**的依据） */
  confirmed_communication_id?: number | null;
  /** AI 抽出的沟通草稿（**待确认**，不自动落沟通记录） */
  draft?: CommunicationDraft | null;
}

/**
 * AI 从聊天材料里抽出的沟通草稿
 *
 * **这是「待确认」区的数据源** —— 前端只原样展示 + 提供「确认」动作，
 * 不自己拼字段去写沟通记录（口径在后端，N2）。
 */
export interface CommunicationDraft {
  goal?: string | null;
  discussed?: string | null;
  concerns?: string | null;
  outcome?: string | null;
  next_action?: string | null;
}
