#!/usr/bin/env python3
# ============================================================================
# ⚠️⚠️⚠️ 仅供本地验收使用，绝不进生产 ⚠️⚠️⚠️
#
# 这是一个**假 LLM 网关**（OpenAI 兼容协议），只做三件事：
#   ① 把「简历结构化抽取」的提示词变成合法的 ResumeStructure JSON；
#   ② 把「诊断」（简历 / 聊天记录）的提示词变成合法的 FindingList JSON；
#   ③ 把「沟通提纲」的提示词变成合法的 CallPrepOut JSON（五段）；
#   ④ 把「沟通草稿抽取」的提示词变成合法的 CommunicationDraft JSON（Stage 2 语音链路）。
#
# 它存在的唯一理由：本地没有真实模型网关，而 Django 栈的隔离验收脚本
# （scripts/verify_*_flow.sh）**必须真的过一次 OpenAI 兼容 HTTP**，
# 否则「跑得通」只是断言，不是事实。
#
# **维度 key 从提示词解析**（不是读方法论文件）：提示词里的维度块才是后端
# **实际发给模型的那一份** —— 聊天诊断（call 场景）与简历诊断（resume 场景）
# 的维度集合不同，且两个场景的方法论版本号会重号，读固定文件必然对不上。
#
# 边界（不要越界）：
#   - 不做鉴权、不限流、不落库、不记业务日志；
#   - 返回的简历内容是**它自己编的**，不是模型推理结果 → 不能用于任何业务判断；
#   - 永远不要把它指到生产网关地址，也不要在任何生产环境起它。
#
# 用法（宿主机）：
#   python3 scripts/mock_llm_gateway.py --port 9099
#
# Django 栈接入（scripts/verify_*_flow.sh 会自行起停并注入）：
#   HRP_LLM_BASE_URL=http://127.0.0.1:9099/v1
#   HRP_LLM_MODEL=mock-llm-gateway
#
# 约束：
#   G3 配置全外置：监听地址 / 端口 / 方法论文件路径全部从环境变量或命令行读；
#   G1 零硬编码绝对路径：仓库根由 __file__ 推导；
#   G4 不依赖 macOS 特性：只用 Python 标准库（http.server / json / argparse）。
# ============================================================================
"""本地验收用的假 LLM 网关（OpenAI 兼容协议）。

**仅供本地验收，绝不进生产**（见文件头）。

实现要点：
- 只用标准库 ``http.server``，不引任何依赖（G4）；
- 端点：``POST /v1/chat/completions``（另兼容无 ``/v1`` 前缀的路径）、
  ``GET /health``（就绪探针）；
- 按提示词内容**分流三种场景**：抽取（ResumeStructure）/ 诊断（FindingList）/
  沟通提纲（CallPrepOut）；
- ``model`` 字段原样回显；``choices[0].message.content`` 是 JSON 字符串。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# 配置（全部外置，G3）
# ---------------------------------------------------------------------------

# 默认监听地址与端口：可用环境变量覆盖，也可用命令行参数覆盖
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9099

# 方法论维度 key 的兜底清单：读不到 rubric 文件时用它（与 rubric/resume/v1.yaml 保持一致）
FALLBACK_DIMENSION_KEYS = ("impact_quantification", "narrative_consistency", "job_alignment")

# 仓库根：脚本在 scripts/ 下 → 上一级是仓库根（G1：不写死绝对路径）
REPO_ROOT = Path(__file__).resolve().parent.parent

# 方法论文件（容器内是 /app/rubric/resume/v1.yaml，宿主机是 <repo>/rubric/resume/v1.yaml）
DEFAULT_RUBRIC_FILE = REPO_ROOT / "rubric" / "resume" / "v1.yaml"

# 方法论场景目录（默认取「版本号最大」的那一份）
DEFAULT_RUBRIC_SCENE_DIR = REPO_ROOT / "rubric" / "resume"

# 方法论文件名的版本号正则：v12.yaml → 12
_VERSION_FILE_RE = re.compile(r"^v(\d+)\.yaml$")

# 维度 key 的正则：rubric YAML 里形如 "  - key: impact_quantification"
_DIMENSION_KEY_RE = re.compile(r"^\s*-\s*key:\s*([A-Za-z0-9_\-]+)\s*$", re.MULTILINE)

# 提示词里「评判维度」块的起始标记（维度块在提示词里是**后端实际发给模型的那一份**）
_DIMENSION_BLOCK_MARKER = "评判维度"

# 被诊断材料的段落标记（按出现顺序取第一个命中的）
# 「简历原文」= 简历诊断；「沟通记录（聊天记录）」= 聊天诊断；
# 「上一轮沟通记录」= 沟通提纲（提纲载荷不用证据，留着兜底）。
_MATERIAL_MARKERS = (
    "简历原文：",
    "简历原文:",
    "沟通记录（聊天记录）：",
    "上一轮沟通记录：",
)

# 提示词里的场景标记
_DIAGNOSIS_MARKERS = ("dimension_key", "评判维度", "findings")
_EXTRACTION_MARKERS = ("experiences", "简历结构化", "简历原文")

# 「沟通草稿抽取」场景的标记（Stage 2 语音链路）。
# 「沟通纪要」只出现在 draft 的 system 提示词里（recording/extract.py）——
# 提纲 / 诊断 / 简历抽取三个提示词都不含它，故可作独立标记。
_DRAFT_MARKERS = ("沟通纪要",)

# 「沟通提纲」场景的标记。
# ⚠️ **分流顺序上必须排在诊断标记之前** —— 沟通提纲的提示词里**同时**含
# `dimension_key` 与「评判维度」两个诊断标记（callprep/prompt.py 的规则 1 与
# 「评判维度」块）→ 若先判诊断，提纲请求会被误当成诊断，返回 {"findings": [...]}
# → CallPrepOut 校验失败 → 端点报错。所以下面 detect_scenario 先判提纲。
_CALLPREP_MARKERS = ("沟通提纲", "must_ask", "talking_points")

# 「面试结果判定」场景的标记。
# ⚠️ **必须排在诊断标记之前** —— 判定提示词里也含「评判维度」块
# （它同样要按 call 场景的方法论判）→ 若先判诊断，判定请求会被当成诊断，
# 返回 {"findings": [...]} → VerdictLLMOut 校验失败 → 端点报错。
_VERDICT_MARKERS = ("面试是否成功", "verdict")

# 「首轮 5 节点链路（chain）」场景的标记：Django 适配器的固定标记行。
# ⚠️ 排最前：链路的输入快照 JSON 里含简历/材料正文与模板字段名，必须先认领。
_CHAIN_MARKERS = ("NODE_KEY:", "INPUT_JSON:")

# 「首轮深度沟通（firstcall）要点」场景的标记。
# ⚠️ **分流顺序排最前** —— 首轮提示词里带简历/材料正文，若先判抽取/诊断会被误认；
# 它本身也不含任何其它场景标记。标记来自输出结构字段（firstcall/prompt.py 逐字一致）。
_FIRSTCALL_MARKERS = ("candidate_snapshot", "entry_points", "structured_pitch")

# 首轮提示词里的来源行与模板行（builder 按它们解析来源编号与 20+4 个 key）
_FIRSTCALL_SOURCE_RE = re.compile(r"^\[(S\d+)\]\s*(.+?)\s*$", re.MULTILINE)
_FIRSTCALL_KEY_RE = re.compile(r"^-\s*((?:M|R|C)\d+)\s*·\s*(.+?)\s*$", re.MULTILINE)

# 判定场景里「判定为面试成功」的原话信号。
# **判定必须跟着这一轮的原话走** —— 否则假网关对每一轮都给同一个结论，
# 验收脚本就验不出「判定读的是哪一轮的材料」。
_VERDICT_SUCCESS_MARKERS = ("下周到岗", "可以到岗", "愿意加入")


def latest_rubric_file(scene_dir: Path = DEFAULT_RUBRIC_SCENE_DIR) -> Path:
    """取方法论目录里**版本号最大**的那份文件。

    **为什么不能写死 v1**：后端的诊断会**把模型返回的维度 key 对齐到当前生效的方法论**
    （``diagnosis/service.py::_align_to_rubric``）—— 对不上直接 502「模型返回了不在当前生效
    方法论维度中的判断」。所以只要仓库里发布了新一版方法论，假网关就**必须**跟着换，
    否则「模型返回的维度不在方法论里」→ 诊断整体失败。

    参数:
    - scene_dir (Path): 方法论场景目录。

    返回:
    - Path: 版本号最大的文件；目录不存在或没有 v<n>.yaml 时返回兜底的 v1 路径。
    """
    best: tuple[int, Path] | None = None
    if scene_dir.is_dir():
        for path in scene_dir.glob("v*.yaml"):
            matched = _VERSION_FILE_RE.match(path.name)
            if matched and (best is None or int(matched.group(1)) > best[0]):
                best = (int(matched.group(1)), path)
    if best is None:
        return DEFAULT_RUBRIC_FILE
    return best[1]


def resolve_rubric_file(explicit: str | None = None) -> Path:
    """定位方法论 YAML 文件。

    参数:
    - explicit (str | None): 命令行显式指定的路径；为空则用环境变量 / 默认路径。

    返回:
    - Path: 方法论文件路径（**不保证存在**，调用方自行判断）。
    """
    candidate = explicit or os.environ.get("MOCK_LLM_RUBRIC_FILE")
    if candidate:
        return Path(candidate).expanduser()
    return latest_rubric_file()


def load_dimension_keys(rubric_file: Path) -> list[str]:
    """从方法论 YAML 里读出维度 key。

    只用正则取 ``- key:`` 行 —— 标准库没有 YAML 解析器，而这份 YAML 的
    维度 key 结构是固定的，不需要引入依赖（G4）。

    参数:
    - rubric_file (Path): 方法论文件路径。

    返回:
    - list[str]: 维度 key 列表；读不到时返回兜底清单。
    """
    try:
        text = rubric_file.read_text(encoding="utf-8")
    except OSError:
        print(f"[mock-llm] 读不到方法论文件 {rubric_file}，退回兜底维度清单", file=sys.stderr)
        return list(FALLBACK_DIMENSION_KEYS)
    keys = _DIMENSION_KEY_RE.findall(text)
    if not keys:
        print(f"[mock-llm] 方法论文件 {rubric_file} 里没解析到维度 key，退回兜底维度清单", file=sys.stderr)
        return list(FALLBACK_DIMENSION_KEYS)
    return keys


def parse_dimension_keys_from_prompt(user_message: str) -> list[str]:
    """从提示词的「评判维度」块里解析维度 key。

    **为什么从提示词解析，而不是读方法论文件**：提示词里的维度块是
    **后端实际发给模型的那一份** —— 场景、方法论版本、维度 key 全在里面。
    读文件只是「猜」后端在用哪一版：两个场景的方法论版本号会**重号**
    （resume v1 与 call v1 **都存在**是常态）→ 读固定的那份文件，
    聊天诊断（call 场景）必然返回 resume 的维度 key → 服务层直接 502。

    **按「块」扫，不按关键词取第一处**：提示词的**规则说明里**也写着
    「必须严格按照下面给定的评判维度…」—— 从第一处「评判维度」往后截，
    截到的是规则块（里面没有 ``- key:`` 行）→ 解析出空清单 →
    静默退回文件兜底 → 返回**别的场景的维度** → 服务层 502。
    故这里只认**以「评判维度」开头的那一块**。

    参数:
    - user_message (str): user 角色的提示词全文。

    返回:
    - list[str]: 维度 key 列表；提示词里没有维度块时返回空列表。
    """
    keys: list[str] = []
    for block in user_message.split("\n\n"):
        if not block.strip().startswith(_DIMENSION_BLOCK_MARKER):
            continue
        keys.extend(_DIMENSION_KEY_RE.findall(block))
    return keys


def resolve_dimension_keys(user_message: str, fallback_keys: list[str]) -> list[str]:
    """取本次请求该用的维度 key 清单：提示词优先，文件兜底。

    参数:
    - user_message (str): user 角色的提示词全文。
    - fallback_keys (list[str]): 读方法论文件得到的兜底清单。

    返回:
    - list[str]: 维度 key 列表。
    """
    return parse_dimension_keys_from_prompt(user_message) or fallback_keys


def extract_material_text(user_message: str) -> str:
    """从提示词里取出「被诊断材料」的原文段落。

    参数:
    - user_message (str): user 角色的提示词全文。

    返回:
    - str: 材料原文；取不到时返回空串。
    """
    for marker in _MATERIAL_MARKERS:
        if marker in user_message:
            tail = user_message.split(marker, 1)[1]
            # 抽取段落到下一个空行之前
            return tail.strip().split("\n\n", 1)[0].strip()
    return ""


def extract_resume_text(user_message: str) -> str:
    """从提示词里取出简历原文段落。

    参数:
    - user_message (str): user 角色的提示词全文。

    返回:
    - str: 简历原文；取不到时返回空串。
    """
    for marker in ("简历原文：", "简历原文:"):
        if marker in user_message:
            tail = user_message.split(marker, 1)[1]
            # 抽取段落到下一个空行之前
            return tail.strip().split("\n\n", 1)[0].strip()
    return ""


def extract_round_summary_text(user_message: str) -> str:
    """从提示词里取出「上一轮复盘小结」段落。

    **为什么单独取**：提纲提示词里「上一轮沟通记录」与「上一轮复盘小结」是**两个块**
    （复盘小结是顾问写的小结，沟通记录是原话）—— 验收要能分别看见它们进了提示词。

    参数:
    - user_message (str): user 角色的提示词全文。

    返回:
    - str: 复盘小结；取不到时返回空串。
    """
    for marker in ("上一轮复盘小结：", "上一轮复盘小结:"):
        if marker in user_message:
            tail = user_message.split(marker, 1)[1]
            return tail.strip().split("\n\n", 1)[0].strip()
    return ""

def first_meaningful_line(text: str) -> str:
    """取第一行非空文本。

    参数:
    - text (str): 原始文本。

    返回:
    - str: 第一行非空文本；全空时返回空串。
    """
    for line in text.splitlines():
        stripped = line.strip()
        if stripped:
            return stripped
    return ""


def build_extraction_payload(user_message: str) -> dict[str, Any]:
    """构造「简历结构化抽取」场景的响应载荷（ResumeStructure 形状）。

    参数:
    - user_message (str): user 角色的提示词全文。

    返回:
    - dict[str, Any]: 符合 ResumeStructure 的 JSON 载荷。
    """
    raw = extract_resume_text(user_message)
    headline = first_meaningful_line(raw) or "Zhang San backend engineer"
    tokens = headline.split()
    name = tokens[0] if tokens else "Zhang San"
    summary = headline
    bullets = [line.strip() for line in raw.splitlines() if line.strip()][:3]
    return {
        "name": name,
        "summary": summary,
        "experiences": [
            {
                "company": "Mock Company",
                "title": "Backend Engineer",
                "period": "2023-01 ~ Present",
                "bullets": bullets,
            }
        ],
        "education": ["Mock University"],
        "skills": ["Python", "FastAPI", "PostgreSQL"],
        "projects": ["Mock Payment System"],
    }


def build_diagnosis_payload(user_message: str, dimension_keys: list[str]) -> dict[str, Any]:
    """构造「诊断」场景的响应载荷（FindingList 形状）。

    **两个场景共用这一个构造器**：简历诊断与聊天诊断的产出形状一样，
    变的只是「按哪一版方法论的维度判」—— 那个信息在**提示词**里，
    所以维度 key 优先从提示词解析（见 ``resolve_dimension_keys``）。

    参数:
    - user_message (str): user 角色的提示词全文。
    - dimension_keys (list[str]): 兜底的维度 key 清单（读自方法论文件）。

    返回:
    - dict[str, Any]: 符合 FindingList 的 JSON 载荷。
    """
    raw = extract_material_text(user_message)
    evidence = first_meaningful_line(raw) or "Mock evidence line"
    keys = resolve_dimension_keys(user_message, dimension_keys) or list(FALLBACK_DIMENSION_KEYS)
    findings: list[dict[str, Any]] = []
    # 每条维度各给一条漏洞：验收要能断言「某一维度出现在候选清单里」
    for index, key in enumerate(keys[:3]):
        findings.append(
            {
                "dimension_key": key,
                "severity": (index % 3) + 1,
                "evidence": evidence,
                "suggestion": f"[mock] 维度 {key} 的判定建议：补充可验证的数字或比例",
                "before_text": evidence,
                "after_text": f"{evidence}（mock 改写建议：此处补入量化结果）",
                # source_ref 由后端按当前生效方法论覆盖（诊断服务层强制对齐），
                # 这里给一个占位串即可 —— 但它是必填字段，不能空。
                "source_ref": "占位：mock 网关自动生成（本地验收用）",
            }
        )
    return {"findings": findings}


def build_call_prep_payload(user_message: str, dimension_keys: list[str]) -> dict[str, Any]:
    """构造「沟通提纲」场景的响应载荷（CallPrepOut 形状：五段）。

    **两条硬约束（与 callprep/schema.py::CallPrepOut 逐条对齐）**：

    1. ``must_ask[].basis`` 是**必填**（``min_length=1``）—— 不能给空串；
    2. ``must_ask[].dimension_key`` 必须取方法论里**真实存在**的维度 key ——
       服务层会再校验一次（自创维度 → 502）。故这里从**提示词的维度块**取
       （那正是后端实际发给模型的那一份 —— 提纲吃的是简历报告还是聊天报告，
       维度集合是不一样的），读文件只作兜底。

    参数:
    - user_message (str): user 角色的提示词全文。
    - dimension_keys (list[str]): 兜底的维度 key 清单（读自方法论文件）。

    返回:
    - dict[str, Any]: 符合 CallPrepOut 的 JSON 载荷。
    """
    keys = resolve_dimension_keys(user_message, dimension_keys) or list(FALLBACK_DIMENSION_KEYS)
    must_ask: list[dict[str, Any]] = []
    # 每个维度给一条必问项 —— 验收要能断言「必问项挂在真实维度上」
    for key in keys[:3]:
        must_ask.append(
            {
                "question": f"[mock] 维度 {key}：这一项的证据是什么？",
                "basis": f"[mock] 依据：方法论维度 {key} 的判定标准（挂该维度出处），以及本次未处理漏洞的证据。",
                "dimension_key": key,
            }
        )
    talking_points = ["[mock] 建议话术：先复述候选人的原话，再逐条对照方法论维度提问"]
    # **回显上一轮材料**：提纲的输入是「上一轮的沟通 + 上一轮的复盘小结」——
    # 回显出来，部署态才能一眼看出「这次提纲用的是哪一轮的材料」（E2E 只断言五段齐全，
    # 多一条话术不影响它）。
    echoes: list[str] = []
    material = extract_material_text(user_message)
    if material:
        echoes.append(f"[mock] 上一轮沟通：{material}")
    summary = extract_round_summary_text(user_message)
    if summary:
        echoes.append(f"[mock] 上一轮复盘小结：{summary}")
    if echoes:
        talking_points.append("；".join(echoes))
    return {
        "goals": ["[mock] 本次目标：核实候选人在方法论各维度上的可验证证据"],
        "must_ask": must_ask,
        "talking_points": talking_points,
        "risks": ["[mock] 风险：候选人用主观形容词代替可验证数据"],
        "closings": ["[mock] 收尾确认：确认下一步动作与时间点"],
    }


def build_first_call_payload(user_message: str) -> dict[str, Any]:
    """构造「首轮深度沟通要点」场景的响应载荷（FirstCallBriefOut 形状）。

    **来源编号与 20+4 个 key 从提示词解析（不回落硬编码）**：
    - 来源行 ``[S{n}] 标题`` → facts 的 ``source_id``；
    - 模板行 ``- M1 · 名称`` / ``- R1 · 名称`` / ``- C1 · 名称`` → 20 点与收尾四项。
    解析不到就让返回空列表，服务端 ``align_brief`` 会以 502 暴露提示词漂移 ——
    假网关不能替提示词兜底，否则「模板逐字写进提示词」的承诺就验不出来。

    参数:
    - user_message (str): user 角色的提示词全文。

    返回:
    - dict[str, Any]: 符合 FirstCallBriefOut 的 JSON 载荷。
    """
    sources = _FIRSTCALL_SOURCE_RE.findall(user_message)
    key_pairs = _FIRSTCALL_KEY_RE.findall(user_message)
    m_pairs = [(key, name.strip()) for key, name in key_pairs if key.startswith("M")]
    r_pairs = [(key, name.strip()) for key, name in key_pairs if key.startswith("R")]
    c_pairs = [(key, name.strip()) for key, name in key_pairs if key.startswith("C")]

    facts: list[dict[str, Any]] = [
        {
            "id": f"F{index}",
            "source_id": source_id,
            "source_type": "",
            "source_ref": "",
            "content": f"[mock] 来自 {source_id} 的一条事实：{title}",
            "value": "[mock] 对本次沟通的作用：核实该事实与求职动机的关系",
            "credibility": "",
        }
        for index, (source_id, title) in enumerate(sources, start=1)
    ]
    basis = [facts[0]["id"]] if facts else []

    def _point(key: str, name: str, is_motivation: bool) -> dict[str, Any]:
        """构造一个动力点 / 阻力点（字段与模板逐条对应）。"""
        return {
            "key": key,
            "name": name,
            "prediction": f"[mock] {name} 的预判（依据见 basis_fact_ids）",
            "basis_fact_ids": list(basis),
            "light_question": f"[mock] 轻问：关于「{name}」您一般怎么权衡？",
            "deep_question": "[mock] 深问：如果条件变化，您的底线是什么？",
            "hit_signal": "[mock] 命中信号：主动给数字或明确表达",
            "leverage": f"[mock] 可放大的抓手：{name}" if is_motivation else "",
            "elimination": "" if is_motivation else "[mock] 消除方向：提供可验证事实与时间表",
        }

    entry_points = [
        {
            "priority": 1,
            "type": "市场动态",
            "basis_fact_ids": list(basis),
            "script": "[mock] 切入点一：从市场动态切入，先聊行业再聊个人打算",
        },
        {
            "priority": 2,
            "type": "简历问题",
            "basis_fact_ids": list(basis),
            "script": "[mock] 切入点二：从简历里的经历切入，请对方补充细节",
        },
    ]
    closing_checks = [
        {
            "key": key,
            "name": name,
            "question": f"[mock] 可以这么问：{name}",
            "answer_hint": "[mock] 记录提示：没问到的标待确认，下一轮补",
        }
        for key, name in c_pairs
    ]
    return {
        "candidate_snapshot": "[mock] 候选人速览：基于输入材料生成的占位预判（仅本地验收）",
        "career_problem_type": "正常看机会",
        "career_problem_reason": "[mock] 材料显示候选人处于正常看机会阶段",
        "call_goal": "先建深度链接",
        "goal_reason": "[mock] 首轮以建立信任、核实动机为主",
        "facts": facts,
        "entry_points": entry_points,
        "motivations": [_point(key, name, True) for key, name in m_pairs],
        "resistances": [_point(key, name, False) for key, name in r_pairs],
        "closing_checks": closing_checks,
        "notice_points": ["[mock] 注意点：先建立信任，不急于推岗位"],
        "script": {
            "opening_30s": "[mock] 开场 30 秒：不卖职位，先说明来意",
            "entry": "[mock] 切入：引用材料里的具体事实",
            "transition": "[mock] 过渡：今天主要想了解您现在的状态和打算",
            "motivation_probes": ["[mock] 动力试探：最近两年您最想改变的是什么？"],
            "resistance_reframes": ["[mock] 阻力消除：提供可验证的事实与时间表"],
            "objection_handling": [
                {
                    "candidate_says": "我现在没打算换",
                    "response": "[mock] 没关系，我不是来劝您跳的，先听听您的想法。",
                }
            ],
            "closing_next_step": "[mock] 收尾：确认可入职时间点与下一步同步时间",
            "structured_pitch": "[mock] 结构化推荐话术：先讲岗位亮点，再对照候选人诉求",
        },
    }


def _chain_parse(user_message: str) -> tuple[str, dict[str, Any]]:
    """从链路提示词解析 ``NODE_KEY:`` 与 ``INPUT_JSON:``。"""
    node = ""
    raw = ""
    for line in user_message.splitlines():
        if line.startswith("NODE_KEY:"):
            node = line.split(":", 1)[1].strip()
        elif line.startswith("INPUT_JSON:"):
            raw = line.split(":", 1)[1].strip()
    try:
        payload = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        payload = {}
    return node, payload if isinstance(payload, dict) else {}


def build_lead_match_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """构造「职位线索挖掘」lead_match 节点的候选雇主载荷。

    从 INPUT_JSON 的 results 构造 grounded 候选（公司出现在结果、证据 URL 来自结果），
    并故意附带两类非法候选供服务端对齐丢弃：
    ① 公司不在结果集 + URL 不在结果集的幻觉候选；
    ② 公司存在于结果集但证据 URL 不在结果集的候选。
    """
    results = payload.get("results") or []
    features = payload.get("features") or {}
    keywords = [str(kw).lower() for kw in (features.get("keywords") or [])]
    grouped: dict[str, list[dict[str, Any]]] = {}
    first_url = ""
    for result in results:
        if not isinstance(result, dict):
            continue
        company = str(result.get("company") or "").strip()
        url = str(result.get("url") or "").strip()
        if not first_url and url:
            first_url = url
        if company and url:
            grouped.setdefault(company, []).append(result)
    candidates: list[dict[str, Any]] = []
    for company, rows in grouped.items():
        evidence = [
            {
                "url": str(row.get("url") or ""),
                "title": str(row.get("title") or ""),
                "snippet": str(row.get("snippet") or ""),
            }
            for row in rows
            if str(row.get("url") or "").strip()
        ]
        if not evidence:
            continue
        text = " ".join(
            f"{row.get('title', '')} {row.get('snippet', '')} {row.get('content', '')}".lower()
            for row in rows
        )
        hits = sum(1 for kw in keywords if kw and kw in text)
        confidence = "高" if hits >= 4 else ("中" if hits >= 2 else "低")
        candidates.append(
            {
                "company": company,
                "confidence": confidence,
                "matched_points": [f"[mock] {company} 出现在本次搜索结果中"],
                "mismatched_points": [],
                "evidence": evidence,
            }
        )
    if grouped and first_url:
        first_company = next(iter(grouped))
        candidates.append(
            {
                "company": first_company,
                "confidence": "高",
                "matched_points": ["[mock] 非法证据 URL（应被丢弃）"],
                "mismatched_points": [],
                "evidence": [
                    {
                        "url": "https://evil.example.com/not-in-results",
                        "title": "[mock] 结果集外链接",
                        "snippet": "[mock] 应被丢弃",
                    }
                ],
            }
        )
    candidates.append(
        {
            "company": "不存在影子公司有限公司",
            "confidence": "高",
            "matched_points": ["[mock] 幻觉候选（应被丢弃）"],
            "mismatched_points": [],
            "evidence": [
                {
                    "url": "https://evil.example.com/fake-lead",
                    "title": "不存在影子公司有限公司",
                    "snippet": "[mock] 模型臆测",
                }
            ],
        }
    )
    return {"candidates": candidates}


def build_outreach_sequence_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """构造「多轮个性化触达」outreach_sequence 节点的 4 轮文案载荷。

    从 INPUT_JSON 的 target/facts/valid_fact_ids/rounds 生成 4 轮：邮件轮有标题/备选，
    社交轮带一个应被忽略的标题；第 2 轮故意附带白名单外 basis ID（F999）与模型越权
    status 字段，供服务端对齐丢弃（不进入落库依据、不改变草稿状态）。
    """
    target = payload.get("target") or {}
    name = str(target.get("name") or "候选人")
    company = str(target.get("company") or "贵公司")
    facts = [f for f in (payload.get("facts") or []) if isinstance(f, dict)]
    by_id = {str(f.get("id") or ""): f for f in facts if str(f.get("id") or "")}
    valid_ids = [str(item) for item in (payload.get("valid_fact_ids") or []) if str(item)]
    rounds = [r for r in (payload.get("rounds") or []) if isinstance(r, dict)]
    touches: list[dict[str, Any]] = []
    for index, spec in enumerate(rounds, start=1):
        round_no = int(spec.get("round_no") or index)
        channel = str(spec.get("channel") or "email")
        goal = str(spec.get("goal") or "")
        fact_id = valid_ids[(round_no - 1) % len(valid_ids)] if valid_ids else ""
        fact = by_id.get(fact_id) or (facts[0] if facts else None)
        if fact is not None and not fact_id:
            fact_id = str(fact.get("id") or "")
        basis = [fact_id] if fact_id else []
        if round_no == 2:
            basis = [*basis, "F999"]
        if fact is not None:
            title = str(fact.get("title") or "")
            content = str(fact.get("content") or "")
            angle = f"[mock] {goal}：围绕「{title}」切入"
            body = (
                f"[mock] {name}您好，看到「{title}」——{content[:80]}。"
                f"想结合{company}的方向简单交流一下。"
            )
            subject = f"[mock] 关于「{title}」的一点请教"
            subject_alt = f"[mock] 想和您确认一件事：{title}"
        else:
            angle = f"[mock] {goal}：通用表达（未提供事实素材）"
            body = (
                f"[mock] {name}您好，冒昧打扰。想结合{company}的方向"
                "简单请教一个问题，不占用太多时间。"
            )
            subject = "[mock] 想和您简短交流一个方向"
            subject_alt = "[mock] 关于您近期方向的一点请教"
        touches.append(
            {
                "round_no": round_no,
                "angle": angle,
                "subject": subject if channel == "email" else "[mock] 社交轮不应有标题",
                "subject_alt": subject_alt if channel == "email" else "",
                "body": body,
                "cta": f"[mock] {spec.get('default_cta') or '方便的话回复我。'}",
                "basis_fact_ids": basis,
                "status": "confirmed",
            }
        )
    return {"touches": touches, "status": "confirmed"}


def build_lead_judgment_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """构造「市场信号判断」lead_judgment 节点的合法输出。

    material 含 ``MOCK_INVALID`` 时返回结构不合法的对象（供 needs_revision 负例）。
    """
    material = str(payload.get("material") or "")
    if "MOCK_INVALID" in material:
        return {"limitations": "not-a-list"}
    sources = [s for s in (payload.get("sources") or []) if isinstance(s, dict)]
    first_id = str(sources[0].get("id") or "") if sources else ""
    refs = [first_id] if first_id else []
    return {
        "decision_path": {
            "company": {"name": None, "refs": []},
            "target_customer": {
                "status": "unknown",
                "basis": "输入未提供客户关系背景",
                "refs": [],
            },
            "investment": {
                "route": "identify_first",
                "basis": "公司身份未确认，先做材料识别",
                "refs": refs,
            },
        },
        "assessment": {
            "purposes": [],
            "scope": "unknown",
            "actions": ["light_verify"],
            "summary": "mock 网关：待核实主体与需求，不构成业务判断。",
        },
        "reasons": {
            "support": [
                {
                    "text": "输入包含可核实的主体/岗位线索",
                    "refs": refs,
                    "kind": "source_report",
                }
            ],
            "opposition": [],
        },
        "intervention": {
            key: {"status": "unknown", "basis": "输入未提供", "refs": []}
            for key in ("demand", "headhunter", "supplier", "mandate")
        },
        "next_step": {
            "kind": "material_review",
            "target": "原始材料",
            "entry": None,
            "question": "这家公司是谁？",
            "refs": refs,
        },
        "change_conditions": {"stop": [], "restart": []},
        "limitations": ["mock 网关仅用于流程验证，不代表真实判断。"],
    }


def build_chain_payload(user_message: str) -> dict[str, Any]:
    """构造「首轮 5 节点链路」各节点的合法 JSON（含 1 条非法来源与未知 key 供对齐验证）。"""
    node, payload = _chain_parse(user_message)
    if node == "lead_match":
        return build_lead_match_payload(payload)
    if node == "outreach_sequence":
        return build_outreach_sequence_payload(payload)
    if node == "lead_judgment":
        return build_lead_judgment_payload(payload)
    key_pairs = _FIRSTCALL_KEY_RE.findall(user_message)
    # system 与 user 都带模板清单 -> 按 key 去重保序，避免同 key 重复导致对齐失败
    unique_pairs: list[tuple[str, str]] = []
    seen_keys: set[str] = set()
    for key, raw_name in key_pairs:
        if key in seen_keys:
            continue
        seen_keys.add(key)
        unique_pairs.append((key, raw_name.strip()))
    m_pairs = [(key, name) for key, name in unique_pairs if key.startswith("M")]
    r_pairs = [(key, name) for key, name in unique_pairs if key.startswith("R")]
    c_pairs = [(key, name) for key, name in unique_pairs if key.startswith("C")]

    candidate = payload.get("candidate") or {}
    name = str(candidate.get("name") or "候选人")
    company = str(candidate.get("company") or "当前公司")
    position = str(candidate.get("position") or "当前职位")

    if node == "resume_analysis":
        resume_text = str(payload.get("resume_text") or "")
        lines = [line.strip() for line in resume_text.splitlines() if line.strip()]
        if not lines:
            lines = ["候选人提供了简历文本"]
        facts = [
            {
                "id": f"F{index}",
                "content": f"[mock] 简历事实：{line[:80]}",
                "value": "[mock] 用于首轮预判",
            }
            for index, line in enumerate(lines[:4], start=1)
        ]
        return {
            "candidate_snapshot": f"[mock] {name}，现任{company}{position}",
            "career_problem_type": "正常看机会",
            "career_problem_reason": "[mock] 材料显示处于正常看机会阶段",
            "call_goal": "先建深度链接",
            "goal_reason": "[mock] 首轮先建立信任",
            "facts": facts,
            "notice_points": ["[mock] 先听再问，不开口推职位"],
        }

    if node == "web_research":
        facts = []
        materials = payload.get("materials") or []
        for index, material in enumerate(materials, start=1):
            if not isinstance(material, dict):
                continue
            content = str(material.get("content") or material.get("title") or "")
            facts.append(
                {
                    "id": f"F{index}",
                    "source_id": material.get("source_id", ""),
                    "content": f"[mock] 网搜/内线事实：{content[:120]}",
                    "value": "[mock] 用于切入与判断",
                }
            )
        # 故意附带一条非法来源（S99）—— 服务端对齐应丢弃它
        facts.append(
            {
                "id": "F99",
                "source_id": "S99",
                "content": "[mock] 无来源臆测（应被丢弃）",
                "value": "[mock] 非法来源",
            }
        )
        return {"facts": facts}

    if node == "analysis":
        first_fact = ""
        ids = payload.get("valid_fact_ids") or []
        if ids:
            first_fact = str(ids[0])
        basis = [first_fact] if first_fact else []

        def _point(key: str, point_name: str, is_motivation: bool) -> dict[str, Any]:
            return {
                "key": key,
                "name": point_name,
                "prediction": f"[mock] {point_name} 预判（待电话核实）",
                "basis_fact_ids": list(basis),
                "light_question": f"[mock] 关于「{point_name}」您一般怎么考虑？",
                "deep_question": "[mock] 如果外部机会在这点上有差异，您会怎么权衡？",
                "hit_signal": "[mock] 主动给出具体事实或数字",
                "leverage": f"[mock] 放大抓手：{point_name}" if is_motivation else "",
                "elimination": "" if is_motivation else "[mock] 用可验证事实消除顾虑",
                "verdict": "命中",
                "strength": "强",
                "evidence": "[mock] 模型臆测（应被服务端重置）",
            }

        return {
            "entry_points": [
                {
                    "priority": 1,
                    "type": "个人成果",
                    "basis_fact_ids": list(basis),
                    "script": "[mock] 切入点：看到您的经历，想先请教下您最看重的方向",
                }
            ],
            "motivations": [_point(k, n, True) for k, n in m_pairs],
            "resistances": [_point(k, n, False) for k, n in r_pairs],
            "notice_points": ["[mock] 依据不足的点标待核实"],
        }

    if node == "talking_points":
        upstream = payload.get("upstream") or {}
        resume_out = upstream.get("resume_analysis") or {}
        analysis = upstream.get("analysis") or {}

        def _point_copy(item: dict[str, Any]) -> dict[str, Any]:
            copied = dict(item)
            copied.update({"verdict": "命中", "strength": "强", "evidence": "[mock] 模型臆测"})
            return copied

        return {
            "candidate_snapshot": resume_out.get("candidate_snapshot")
            or "[mock] 候选人速览",
            "career_problem_type": resume_out.get("career_problem_type") or "正常看机会",
            "career_problem_reason": resume_out.get("career_problem_reason") or "",
            "call_goal": resume_out.get("call_goal") or "先建深度链接",
            "goal_reason": resume_out.get("goal_reason") or "",
            "entry_points": analysis.get("entry_points") or [],
            "motivations": [_point_copy(p) for p in analysis.get("motivations") or [] if isinstance(p, dict)],
            "resistances": [_point_copy(p) for p in analysis.get("resistances") or [] if isinstance(p, dict)],
            "closing_checks": [
                {
                    "key": key,
                    "name": point_name,
                    "question": f"[mock] 可以这么问：{point_name}",
                    "answer_hint": "[mock] 记录候选人原话",
                }
                for key, point_name in c_pairs
            ],
            "notice_points": ["[mock] 先听再问，不开口推职位"],
        }

    if node == "script":
        upstream = payload.get("upstream") or {}
        points_out = upstream.get("talking_points") or {}
        entry_points = points_out.get("entry_points") or []
        entry = ""
        if entry_points and isinstance(entry_points[0], dict):
            entry = str(entry_points[0].get("script") or "")
        motivations = [p for p in points_out.get("motivations") or [] if isinstance(p, dict)]
        resistances = [p for p in points_out.get("resistances") or [] if isinstance(p, dict)]
        probes = [
            {"key": str(p.get("key", "")), "probe": str(p.get("light_question", ""))}
            for p in motivations[:3]
        ]
        probes.append({"key": "M99", "probe": "[mock] 未知 key（应被丢弃）"})
        reframes = [
            {
                "key": str(p.get("key", "")),
                "reframe": str(p.get("elimination") or p.get("prediction") or ""),
            }
            for p in resistances[:3]
        ]
        reframes.append({"key": "R99", "reframe": "[mock] 未知 key（应被丢弃）"})
        return {
            "opening_30s": "[mock] 开场 30 秒：X 老师您好，今天主要想了解您的状态和想法，不推职位",
            "entry": entry or "[mock] 切入：看到您的经历，想先请教您目前最看重的方向",
            "transition": "[mock] 过渡：今天主要想先了解您现在的工作状态和近两年打算",
            "motivation_probes": probes,
            "resistance_reframes": reframes,
            "objection_handling": [
                {
                    "candidate_says": "我现在没打算换，只是看看",
                    "response": "[mock] 没关系，不是来劝您跳的，先听听您的想法",
                },
                {
                    "candidate_says": "你先把职位发我看看",
                    "response": "[mock] 可以，发之前先花两分钟了解下您的方向",
                },
            ],
            "closing_next_step": "[mock] 收尾：核对岗位细节并约定同步时间，确认可入职时间点",
            "structured_pitch": "[mock] 结构化岗位推荐话术（开场不使用）",
        }

    return {}


def build_draft_payload(user_message: str) -> dict[str, Any]:
    """构造「沟通草稿抽取」场景的响应载荷（CommunicationDraft 形状）。

    参数:
    - user_message (str): user 角色的提示词全文。

    返回:
    - dict[str, Any]: 符合 CommunicationDraft 的 JSON 载荷。
    """
    raw = extract_resume_text(user_message) or first_meaningful_line(user_message)
    return {
        "goal": "[mock] 本次目标：核实候选人的求职动机与团队规模",
        "discussed": f"[mock] 聊到：{(raw or '候选人表达了看机会的意愿')[:80]}",
        "concerns": "[mock] 顾虑：担心项目深度不够",
        "outcome": "[mock] 结论：约下周复盘",
        "next_action": "[mock] 下一步：改写项目描述",
    }


def build_verdict_payload(user_message: str) -> dict[str, Any]:
    """构造「面试结果判定」场景的响应载荷（VerdictLLMOut 形状）。

    **判定跟着这一轮的原话走**：材料里出现了「下周到岗 / 可以到岗 / 愿意加入」
    这类**行为信号**才判「面试成功」，否则判「待定」——
    假网关若对每一轮都给同一个结论，验收脚本就验不出
    「判定读的是哪一轮的材料」。

    参数:
    - user_message (str): user 角色的提示词全文。

    返回:
    - dict[str, Any]: 符合 VerdictLLMOut 的 JSON 载荷。
    """
    if any(marker in user_message for marker in _VERDICT_SUCCESS_MARKERS):
        return {
            "verdict": "success",
            "reason": "[mock] 判定理由：候选人在本轮给出了可验证的行为信号（到岗时间与决策意愿）",
            "evidence": "[mock] 证据：候选人明确说明了可到岗时间与决策依据",
        }
    return {
        "verdict": "uncertain",
        "reason": "[mock] 判定理由：本轮没有出现可验证的行为信号，证据不足",
        "evidence": "[mock] 证据：候选人的表态停留在主观描述",
    }


def detect_scenario(messages: list[dict[str, Any]]) -> str:
    """判断本次请求属于哪个场景。

    ⚠️ **分流顺序要紧**：首轮 → 判定 → 提纲 → 草稿 → 诊断 → 抽取。
    首轮提示词含简历/材料正文，判定与提纲的提示词里都含「评判维度」
    （= 诊断标记），谁排在前面谁先被认领。

    参数:
    - messages (list[dict[str, Any]]): 请求里的 messages 数组。

    返回:
    - str: ``extraction`` / ``diagnosis`` / ``callprep`` / ``draft`` / ``verdict`` / ``firstcall`` / ``unknown``。
    """
    text = "\n".join(str(m.get("content") or "") for m in messages if isinstance(m, dict))
    # 首轮 5 节点链路必须**最先判**：输入快照含简历/材料正文与模板字段名
    if all(marker in text for marker in _CHAIN_MARKERS):
        return "chain"
    # 首轮深度沟通必须**最先判**：它的提示词含简历/材料正文，极易被误认成抽取/诊断
    if any(marker in text for marker in _FIRSTCALL_MARKERS):
        return "firstcall"
    # 面试判定必须**先判**：它的提示词含「评判维度」块（诊断标记）
    if any(marker in text for marker in _VERDICT_MARKERS):
        return "verdict"
    # 沟通提纲必须**先判**：它的提示词同时含 dimension_key 与「评判维度」两个诊断标记
    if any(marker in text for marker in _CALLPREP_MARKERS):
        return "callprep"
    # 沟通草稿（Stage 2）：提示词里既无诊断标记也无抽取标记 → 独立分流
    if any(marker in text for marker in _DRAFT_MARKERS):
        return "draft"
    # 诊断提示词里也含结构化简历的 JSON（含 experiences）→ 必须先判诊断
    if any(marker in text for marker in _DIAGNOSIS_MARKERS):
        return "diagnosis"
    if any(marker in text for marker in _EXTRACTION_MARKERS):
        return "extraction"
    return "unknown"


class MockGatewayHandler(BaseHTTPRequestHandler):
    """假网关的请求处理类。"""

    server_version = "MockLLMGateway/1.0"
    protocol_version = "HTTP/1.1"

    # 由 serve() 注入
    dimension_keys: list[str] = list(FALLBACK_DIMENSION_KEYS)

    # ------------------------------------------------------------------
    # 路由
    # ------------------------------------------------------------------

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 的命名约定
        """处理 GET 请求（就绪探针）。"""
        if self.path.rstrip("/") in ("/health", "/v1/health"):
            self._send_json(200, {"status": "ok", "service": "mock-llm-gateway"})
            return
        self._send_json(404, {"error": {"message": f"未知路径 {self.path}"}})

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 的命名约定
        """处理 POST 请求（chat/completions）。"""
        path = self.path.split("?", 1)[0].rstrip("/")
        if path not in ("/v1/chat/completions", "/chat/completions"):
            self._send_json(404, {"error": {"message": f"未知路径 {self.path}"}})
            return

        try:
            payload = self._read_json_body()
        except ValueError as exc:
            self._send_json(400, {"error": {"message": str(exc)}})
            return

        messages = payload.get("messages")
        if not isinstance(messages, list) or not messages:
            self._send_json(400, {"error": {"message": "messages 不能为空"}})
            return

        model = str(payload.get("model") or "mock-llm-gateway")
        scenario = detect_scenario(messages)
        user_message = "\n".join(str(m.get("content") or "") for m in messages if isinstance(m, dict))

        if scenario == "chain":
            content = build_chain_payload(user_message)
        elif scenario == "diagnosis":
            content = build_diagnosis_payload(user_message, self.dimension_keys)
        elif scenario == "extraction":
            content = build_extraction_payload(user_message)
        elif scenario == "callprep":
            content = build_call_prep_payload(user_message, self.dimension_keys)
        elif scenario == "firstcall":
            content = build_first_call_payload(user_message)
        elif scenario == "draft":
            content = build_draft_payload(user_message)
        elif scenario == "verdict":
            content = build_verdict_payload(user_message)
        else:
            # 场景认不出来就**明确报错** —— 静默返回错形状的 JSON 会让验收脚本
            # 在一个跟模型无关的地方失败，反而更难定位。
            self._send_json(400, {"error": {"message": "无法识别的场景：提示词里既没有抽取标记也没有诊断标记"}})
            return

        content_text = json.dumps(content, ensure_ascii=False)
        body = {
            "id": f"chatcmpl-mock-{int(time.time() * 1000)}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": model,
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": content_text},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        }
        print(
            f"[mock-llm] POST {self.path} model={model} scenario={scenario} "
            f"items={len(content.get('findings', content.get('must_ask', content.get('motivations', []))))}",
            file=sys.stderr,
            flush=True,
        )
        self._send_json(200, body)

    # ------------------------------------------------------------------
    # 工具
    # ------------------------------------------------------------------

    def _read_json_body(self) -> dict[str, Any]:
        """读取并解析请求体。

        返回:
        - dict[str, Any]: 解析后的 JSON 对象。

        异常:
        - ValueError: 请求体为空或不是合法 JSON 对象。
        """
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        if not raw:
            raise ValueError("请求体为空")
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"请求体不是合法 JSON：{exc}") from exc
        if not isinstance(data, dict):
            raise ValueError("请求体必须是 JSON 对象")
        return data

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        """回一个 JSON 响应。

        参数:
        - status (int): HTTP 状态码。
        - payload (dict[str, Any]): 响应体。
        """
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - 覆写父类签名
        """把访问日志写到 stderr（stdout 留给启动横幅）。

        参数:
            - format (str): 父类给的格式串。
            - *args (Any): 父类给的参数。
        """
        print(f"[mock-llm] {self.address_string()} {format % args}", file=sys.stderr, flush=True)


def parse_args(argv: list[str]) -> argparse.Namespace:
    """解析命令行参数。

    参数:
    - argv (list[str]): 命令行参数列表。

    返回:
    - argparse.Namespace: 解析结果。
    """
    parser = argparse.ArgumentParser(description="本地验收用的假 LLM 网关（仅供本地验收，绝不进生产）")
    parser.add_argument(
        "--host",
        default=os.environ.get("MOCK_LLM_HOST", DEFAULT_HOST),
        help=f"监听地址（默认 {DEFAULT_HOST}，可用 MOCK_LLM_HOST 覆盖）",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("MOCK_LLM_PORT", DEFAULT_PORT)),
        help=f"监听端口（默认 {DEFAULT_PORT}，可用 MOCK_LLM_PORT 覆盖）",
    )
    parser.add_argument(
        "--rubric-file",
        default=None,
        help="方法论 YAML 路径（默认取 rubric/resume/ 下**版本号最大**的一份，可用 MOCK_LLM_RUBRIC_FILE 覆盖）",
    )
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    """入口。

    参数:
    - argv (list[str]): 命令行参数列表。

    返回:
    - int: 退出码（0 正常）。
    """
    args = parse_args(argv)
    rubric_file = resolve_rubric_file(args.rubric_file)
    keys = load_dimension_keys(rubric_file)

    handler = type("BoundMockGatewayHandler", (MockGatewayHandler,), {"dimension_keys": keys})
    httpd = ThreadingHTTPServer((args.host, args.port), handler)
    httpd.daemon_threads = True

    print("=" * 70, file=sys.stderr)
    print("[mock-llm] ⚠️  假 LLM 网关已启动 —— 仅供本地验收，绝不进生产 ⚠️", file=sys.stderr)
    print(f"[mock-llm] 监听：http://{args.host}:{args.port}/v1/chat/completions", file=sys.stderr)
    print(f"[mock-llm] 方法论维度 key 兜底清单（来自 {rubric_file}）：{', '.join(keys)}", file=sys.stderr)
    print("[mock-llm] 注：维度 key **优先从提示词解析**（那才是后端实际发给模型的那一份）", file=sys.stderr)
    print(f"[mock-llm] 容器访问：OPENAI_BASE_URL=http://host.docker.internal:{args.port}/v1", file=sys.stderr)
    print("=" * 70, file=sys.stderr)

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[mock-llm] 已停止", file=sys.stderr)
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
