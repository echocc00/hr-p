#!/usr/bin/env python3
"""eval 效果基线执行器 —— 把「AI 的诊断结果」与「人工标注的期望结果」对齐打分。

历史说明（2026-12-31）：面向旧 FastAPI 栈（已从 main 移除，冻结于 tag
v0.1.0-fastapiadmin-maintenance 与分支 maintenance/fastapiadmin），默认端口 8001，
未迁移到现行 Django 栈；保留仅作历史参考。

**这个工具解决什么问题**

方案 §4 自陈过一句狠话：「评测集（Golden Set）……**没有评测集，任何 AI 改动都是赌博**」。
本文件就是那个评测集的执行器。有了它：

- 改 rubric / 换模型 / 改 prompt 之后，分数**变好还是变坏可复现**；
- 「AI 说的证据原文」到底是不是原文，**可测**（见下方 evidence_grounding）；
- 方法论出处还是不是占位串，**每次跑都被点名**（见 source_ref_placeholder_rate）。

**它测的是什么，不是什么（重要）**

- ✅ 它是**回归护栏**：同一套样本 + 同一套标注，跑出可比的分。
  分数掉了 → 你刚刚改的东西把效果改坏了。
- ❌ 它**不是**「猎头的标准」。样本里的 ``expected`` 是**按当前方法论版本
  （rubric/resume/v2.yaml，转化率导向暂用版）人工标注**的，
  而 v2 自己写明了「维度与档位都是按转化率逻辑推的**初稿**，等用户给出手册原文后再出 v3」。
  → **真基线（猎头本人的标准）仍然是第 1 步的事**（把方法论原文录进 rubric v3）。
  在那之前，本工具的基线是「**当前方法论的自洽基线**」，
  它能守住「别把已经对的东西改坏」，但**证不了「对」**。
- ⚠️ **接的是假网关时，本工具只是 harness 自检，不是效果基线。**
  假网关（``scripts/mock_llm_gateway.py``）按提示词分流、返回**编造**的 JSON，
  打出来的分只反映 mock 的行为。脚本会检测 ``model_name`` 里含 ``mock``
  并**大声标注**这次结果不可作为基线。

**用法**

```bash
# 1) 对着跑起来的后端跑一次（默认连 8001）
HRP_BACKEND_ROOT_URL=http://127.0.0.1:8001 \\
HRP_USERNAME=admin HRP_PASSWORD='<口令>' \\
python3 eval/run_eval.py

# 2) 存基线（人工确认这次结果可接受后）
python3 eval/run_eval.py --save-baseline

# 3) 之后每次改完 rubric/prompt/模型再跑一次 → 分数漂移超阈值则退出码非 0
python3 eval/run_eval.py
```

**只依赖标准库**（同仓库的假网关脚本同款纪律：不引新依赖）。
DOCX 用 ``zipfile`` 真写（后端只认 PDF/DOC/DOCX，且会验文件头），
multipart 用手写 boundary 拼。

**数据隔离**：本工具建的案件一律标 ``data_origin=acceptance`` ——
口径上它们**不算业务数据**（见 ``case/origin.py``）。
⚠️ 说准确点：**本工具不写任何反馈行**（只建案 + 跑诊断 + 自己打分），
所以它**目前不会**污染采纳率；标 ``acceptance`` 是**防将来污染**。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLES_DIR = REPO_ROOT / "eval" / "samples"
RESULTS_DIR = REPO_ROOT / "eval" / "results"
BASELINE_PATH = RESULTS_DIR / "baseline.json"

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

# 漂移阈值：某个指标比基线低超过这个幅度就算「改坏了」
DEFAULT_TOLERANCE = {
    "dimension_recall": 0.05,
    "dimension_precision": 0.05,
    "evidence_grounding": 0.05,
    "severity_within1": 0.05,
}

# 证据比对时忽略的字符（简历里的排版符号不该影响「这句是不是原文」的判断）
_PUNCT = re.compile(r"[\s　·。，,.;；:：!！?？、()（）\[\]【】<>《》\"'“”‘’\-—_/\\|]+")


# ============================================================
# HTTP 小工具（标准库）
# ============================================================


def _request(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
) -> tuple[int, bytes]:
    """发一个 HTTP 请求，返回 (状态码, 响应体)。

    参数:
    - method (str): HTTP 方法。
    - url (str): 完整 URL。
    - headers (dict[str, str] | None): 请求头。
    - body (bytes | None): 请求体。

    返回:
    - tuple[int, bytes]: 状态码与响应体。
    """
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:  # noqa: S310 - 固定 localhost
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def api_json(
    method: str,
    url: str,
    *,
    token: str | None = None,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """调一个 JSON 接口，失败即抛（带可读原因）。

    参数:
    - method (str): HTTP 方法。
    - url (str): 完整 URL。
    - token (str | None): 登录 token。
    - payload (dict[str, Any] | None): JSON 请求体。

    返回:
    - dict[str, Any]: 解析后的 JSON。

    异常:
    - RuntimeError: 非 2xx 或响应不是 JSON 时抛出。
    """
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    status, raw = _request(method, url, headers=headers, body=body)
    text = raw.decode("utf-8", "replace")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{method} {url} → HTTP {status}，响应不是 JSON：{text[:300]}") from exc
    if status != 200:
        raise RuntimeError(f"{method} {url} → HTTP {status}：{text[:400]}")
    return data


def upload_multipart(
    url: str,
    *,
    token: str,
    fields: dict[str, str],
    file_field: str,
    filename: str,
    file_content: bytes,
    content_type: str,
) -> dict[str, Any]:
    """手写 multipart/form-data 上传一个文件（不引第三方库）。

    参数:
    - url (str): 完整 URL。
    - token (str): 登录 token。
    - fields (dict[str, str]): 普通字段。
    - file_field (str): 文件字段名。
    - filename (str): 文件名（后缀决定后端的格式判定）。
    - file_content (bytes): 文件字节。
    - content_type (str): 文件 MIME。

    返回:
    - dict[str, Any]: 解析后的 JSON。
    """
    boundary = f"----hrpeval{uuid.uuid4().hex}"
    parts: list[bytes] = []
    for key, value in fields.items():
        parts.append(f"--{boundary}\r\n".encode())
        parts.append(f'Content-Disposition: form-data; name="{key}"\r\n\r\n'.encode())
        parts.append(f"{value}\r\n".encode())
    parts.append(f"--{boundary}\r\n".encode())
    parts.append(
        f'Content-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'.encode()
    )
    parts.append(f"Content-Type: {content_type}\r\n\r\n".encode())
    parts.append(file_content)
    parts.append(f"\r\n--{boundary}--\r\n".encode())

    status, raw = _request(
        "POST",
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        body=b"".join(parts),
    )
    text = raw.decode("utf-8", "replace")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"上传 → HTTP {status}，响应不是 JSON：{text[:300]}") from exc
    if status != 200:
        raise RuntimeError(f"上传 → HTTP {status}：{text[:400]}")
    return data


# ============================================================
# DOCX 构造（纯标准库：zipfile + OOXML）
# ============================================================


def build_docx(text: str) -> bytes:
    """把一段文本做成**合法的最小 DOCX**（后端只认 PDF/DOC/DOCX，且会验文件头）。

    **为什么不用 PDF**：验收脚本里的最小 PDF 走的是 Helvetica + latin-1，
    **中文会被替换成 '?'** —— 而简历正文是中文，PDF 那条路走不通。
    DOCX 是 ZIP + XML，UTF-8 原样保留，后端用 python-docx 逐段拼接。

    参数:
    - text (str): 简历正文（按行分段）。

    返回:
    - bytes: DOCX 文件字节。
    """
    lines = text.splitlines() or [""]
    paragraphs = "".join(
        f"<w:p><w:r><w:t xml:space=\"preserve\">{_xml_escape(line)}</w:t></w:r></w:p>" for line in lines
    )
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{paragraphs}</w:body></w:document>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument'
        '.wordprocessingml.document.main+xml"/></Types>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships'
        '/officeDocument" Target="word/document.xml"/></Relationships>'
    )

    import io

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", rels)
        archive.writestr("word/document.xml", document)
    return buffer.getvalue()


def _xml_escape(text: str) -> str:
    """XML 文本转义（简历正文里的 & < > 必须转义，否则 DOCX 非法）。

    参数:
    - text (str): 原始文本。

    返回:
    - str: 转义后的文本。
    """
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ============================================================
# 打分
# ============================================================


def normalize(text: str) -> str:
    """归一化文本（去空白与标点），用于「这句是不是原文」的判断。

    参数:
    - text (str): 原始文本。

    返回:
    - str: 归一化后的文本。
    """
    return _PUNCT.sub("", text or "")


def is_grounded(evidence: str, resume_text: str) -> bool:
    """判断 AI 给的「证据原文」是否真能在简历原文里找到。

    **这是本工具最重要的一个指标**：项目里 ``evidence`` 只有提示词软约束、
    **没有任何代码校验** —— AI 编造的「简历原文」会直接进库显示给猎头。
    这里把它变成可测的数字（``evidence_grounding``）。

    参数:
    - evidence (str): AI 给的证据文本。
    - resume_text (str): 简历原文。

    返回:
    - bool: 能在原文里定位到返回 True。
    """
    needle = normalize(evidence)
    if not needle:
        return False
    return needle in normalize(resume_text)


@dataclass
class SampleScore:
    """单个样本的打分结果。"""

    sample_id: str
    title: str
    expected_dims: list[str] = field(default_factory=list)
    reported_dims: list[str] = field(default_factory=list)
    matched_dims: list[str] = field(default_factory=list)
    missing_dims: list[str] = field(default_factory=list)
    false_positive_dims: list[str] = field(default_factory=list)
    forbidden_hit_dims: list[str] = field(default_factory=list)
    forbidden_count: int = 0
    severity_exact: int = 0
    severity_within1: int = 0
    matched_pairs: int = 0
    findings_total: int = 0
    findings_grounded: int = 0
    findings_placeholder_source_ref: int = 0
    ungrounded_examples: list[str] = field(default_factory=list)
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """转成可 JSON 化的 dict。

        返回:
        - dict[str, Any]: 结果字典。
        """
        return {
            "sample_id": self.sample_id,
            "title": self.title,
            "expected_dims": self.expected_dims,
            "reported_dims": self.reported_dims,
            "matched_dims": self.matched_dims,
            "missing_dims": self.missing_dims,
            "false_positive_dims": self.false_positive_dims,
            "forbidden_hit_dims": self.forbidden_hit_dims,
            "severity_exact": self.severity_exact,
            "severity_within1": self.severity_within1,
            "matched_pairs": self.matched_pairs,
            "findings_total": self.findings_total,
            "findings_grounded": self.findings_grounded,
            "findings_placeholder_source_ref": self.findings_placeholder_source_ref,
            "ungrounded_examples": self.ungrounded_examples,
            "error": self.error,
        }


def score_sample(sample: dict[str, Any], findings: list[dict[str, Any]], resume_text: str) -> SampleScore:
    """给一个样本打分。

    参数:
    - sample (dict[str, Any]): 样本定义（含 expected / forbidden）。
    - findings (list[dict[str, Any]]): AI 产出的漏洞清单。
    - resume_text (str): AI **实际看到的**简历原文（用抽取结果，不���样本里的原串）。

    返回:
    - SampleScore: 打分结果。
    """
    score = SampleScore(sample_id=sample["sample_id"], title=sample["title"])
    expected = sample.get("expected", [])
    forbidden = set(sample.get("forbidden", []))

    expected_dims = [item["dimension_key"] for item in expected]
    reported_dims = [f.get("dimension_key", "") for f in findings]
    score.expected_dims = expected_dims
    score.reported_dims = reported_dims
    score.findings_total = len(findings)

    expected_set = set(expected_dims)
    reported_set = set(reported_dims)
    score.matched_dims = sorted(expected_set & reported_set)
    score.missing_dims = sorted(expected_set - reported_set)
    score.false_positive_dims = sorted(reported_set - expected_set)
    score.forbidden_hit_dims = sorted(reported_set & forbidden)
    score.forbidden_count = len(forbidden)

    # 严重度：只在「期望维度 ∩ 实报维度」上比
    severity_by_dim = {f.get("dimension_key"): f.get("severity") for f in findings}
    for item in expected:
        dim = item["dimension_key"]
        if dim not in severity_by_dim:
            continue
        score.matched_pairs += 1
        actual = severity_by_dim[dim]
        wanted = item["severity"]
        if isinstance(actual, int) and isinstance(wanted, int):
            if actual == wanted:
                score.severity_exact += 1
            if abs(actual - wanted) <= 1:
                score.severity_within1 += 1

    # 证据可定位率（编造率的反面）+ 出处占位率
    for finding in findings:
        evidence = finding.get("evidence", "") or ""
        if is_grounded(evidence, resume_text):
            score.findings_grounded += 1
        elif len(score.ungrounded_examples) < 3:
            score.ungrounded_examples.append(evidence[:80])
        source_ref = finding.get("source_ref", "") or ""
        if "占位" in source_ref:
            score.findings_placeholder_source_ref += 1

    return score


def aggregate(scores: list[SampleScore]) -> dict[str, float]:
    """把各样本的打分汇总成总指标。

    参数:
    - scores (list[SampleScore]): 各样本的打分。

    返回:
    - dict[str, float]: 总指标。
    """
    expected_total = sum(len(s.expected_dims) for s in scores)
    reported_total = sum(len(s.reported_dims) for s in scores)
    matched_total = sum(len(s.matched_dims) for s in scores)
    forbidden_total = sum(len(s.forbidden_hit_dims) for s in scores)
    forbidden_expected_total = sum(s.forbidden_count for s in scores)
    severity_pairs = sum(s.matched_pairs for s in scores)
    severity_exact = sum(s.severity_exact for s in scores)
    severity_within1 = sum(s.severity_within1 for s in scores)
    findings_total = sum(s.findings_total for s in scores)
    grounded = sum(s.findings_grounded for s in scores)
    placeholder = sum(s.findings_placeholder_source_ref for s in scores)

    def ratio(num: int, den: int) -> float:
        """算比率，分母为 0 时返回 1.0（没有期望项 ≠ 没做对）。

        参数:
        - num (int): 分子。
        - den (int): 分母。

        返回:
        - float: 比率。
        """
        if den <= 0:
            return 1.0
        return round(num / den, 4)

    return {
        "samples": float(len(scores)),
        "expected_findings": float(expected_total),
        "reported_findings": float(reported_total),
        "dimension_recall": ratio(matched_total, expected_total),
        "dimension_precision": ratio(matched_total, reported_total),
        "forbidden_hit_rate": ratio(forbidden_total, forbidden_expected_total),
        "severity_exact": ratio(severity_exact, severity_pairs),
        "severity_within1": ratio(severity_within1, severity_pairs),
        "evidence_grounding": ratio(grounded, findings_total),
        "source_ref_placeholder_rate": ratio(placeholder, findings_total),
    }


# ============================================================
# 主流程
# ============================================================


def login(base_url: str) -> str:
    """登录取 token（dev 环境底座有「docs 豁免」：referer 以 docs 结尾跳过滑块）。

    参数:
    - base_url (str): 后端根地址。

    返回:
    - str: access_token。

    异常:
    - RuntimeError: 登录失败时抛出。
    """
    token = os.getenv("HRP_TOKEN")
    if token:
        return token
    username = os.getenv("HRP_USERNAME", "admin")
    password = os.getenv("HRP_PASSWORD")
    if not password:
        raise RuntimeError("需要 HRP_PASSWORD 或 HRP_TOKEN（dev 环境登录走 /system/auth/login）")
    body = urllib.parse.urlencode({"username": username, "password": password}).encode()
    status, raw = _request(
        "POST",
        f"{base_url}/api/v1/system/auth/login",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "referer": f"{base_url}/api/v1/docs",
        },
        body=body,
    )
    text = raw.decode("utf-8", "replace")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"登录 → HTTP {status}，响应不是 JSON：{text[:300]}") from exc
    if status != 200:
        raise RuntimeError(f"登录 → HTTP {status}：{text[:300]}")
    access = data.get("access_token") or (data.get("data") or {}).get("access_token")
    if not access:
        raise RuntimeError(f"登录成功但没拿到 token：{text[:300]}")
    return access


def run_one(base_url: str, token: str, sample: dict[str, Any]) -> tuple[SampleScore, dict[str, Any]]:
    """跑一个样本：建案 → 传简历 → 跑诊断 → 取漏洞清单。

    参数:
    - base_url (str): 后端根地址。
    - token (str): 登录 token。
    - sample (dict[str, Any]): 样本定义。

    返回:
    - tuple[SampleScore, dict[str, Any]]: 打分结果与报告元信息。
    """
    score = SampleScore(sample_id=sample["sample_id"], title=sample["title"])
    case = api_json(
        "POST",
        f"{base_url}/api/v1/coach/case/create",
        token=token,
        payload={
            "name": f"eval-{sample['sample_id']}-{int(datetime.now(timezone.utc).timestamp())}",
            "job_title": "后端工程师",
            "job_company": "评测样本",
            "jd_text": sample.get("jd_text", ""),
            # 评测跑出来的数据不进业务采纳率
            "data_origin": "acceptance",
        },
    )
    case_id = case["data"]["id"]

    upload = upload_multipart(
        f"{base_url}/api/v1/coach/resume/upload",
        token=token,
        fields={"case_id": str(case_id)},
        file_field="file",
        filename=f"{sample['sample_id']}.docx",
        file_content=build_docx(sample["resume_text"]),
        content_type=DOCX_MIME,
    )
    resume = upload["data"]
    resume_id = resume["id"]
    # 用**抽取出来的**原文做证据比对 —— 那是 AI 实际看到的东西
    resume_text = resume.get("raw_text") or ""

    report = api_json(
        "POST",
        f"{base_url}/api/v1/coach/diagnosis/run",
        token=token,
        payload={"case_id": case_id, "resume_id": resume_id},
    )["data"]
    findings = report.get("findings") or []

    score = score_sample(sample, findings, resume_text)
    meta = {
        "case_id": case_id,
        "resume_id": resume_id,
        "report_id": report.get("id"),
        "model_name": report.get("model_name"),
        "rubric_version": report.get("rubric_version"),
        "extracted_text_len": len(resume_text),
        "sample_text_len": len(sample["resume_text"]),
    }
    return score, meta


def compare_to_baseline(metrics: dict[str, float], baseline: dict[str, Any]) -> list[str]:
    """和基线比，找出「这次改坏了」的指标。

    参数:
    - metrics (dict[str, float]): 本次指标。
    - baseline (dict[str, Any]): 基线（含 metrics 与 tolerance）。

    返回:
    - list[str]: 漂移说明（空列表 = 没有明显回退）。
    """
    base_metrics = baseline.get("metrics", {})
    tolerance = {**DEFAULT_TOLERANCE, **(baseline.get("tolerance") or {})}
    problems: list[str] = []
    for key, tol in tolerance.items():
        if key not in base_metrics or key not in metrics:
            continue
        before = float(base_metrics[key])
        after = float(metrics[key])
        if after < before - tol:
            problems.append(f"{key}: 基线 {before:.4f} → 本次 {after:.4f}（跌了 {before - after:.4f}，容差 {tol}）")
    return problems


def main() -> int:
    """主流程。

    返回:
    - int: 退出码（0 = 通过；1 = 有指标回退；2 = 跑不起来）。
    """
    parser = argparse.ArgumentParser(description="eval 效果基线执行器")
    parser.add_argument("--base-url", default=os.getenv("HRP_BACKEND_ROOT_URL", "http://127.0.0.1:8001"))
    parser.add_argument("--save-baseline", action="store_true", help="把本次结果存成基线")
    parser.add_argument("--no-compare", action="store_true", help="不与基线比较")
    parser.add_argument("--only", default="", help="只跑某个 sample_id（逗号分隔）")
    parser.add_argument("--force", action="store_true", help="即使接的是假网关也允许存基线（仅调试用）")
    args = parser.parse_args()

    base_url = args.base_url.rstrip("/")
    sample_files = sorted(SAMPLES_DIR.glob("*.json"))
    if args.only:
        wanted = {s.strip() for s in args.only.split(",") if s.strip()}
        sample_files = [f for f in sample_files if f.stem.split("-")[0] in wanted]
    if not sample_files:
        print(f"❌ {SAMPLES_DIR} 下没有样本", file=sys.stderr)
        return 2

    try:
        token = login(base_url)
    except RuntimeError as exc:
        print(f"❌ 登录失败：{exc}", file=sys.stderr)
        return 2

    print(f"▶ 后端：{base_url}")
    print(f"▶ 样本：{len(sample_files)} 个\n")

    scores: list[SampleScore] = []
    metas: list[dict[str, Any]] = []
    for path in sample_files:
        sample = json.loads(path.read_text(encoding="utf-8"))
        try:
            score, meta = run_one(base_url, token, sample)
        except RuntimeError as exc:
            score = SampleScore(sample_id=sample["sample_id"], title=sample["title"], error=str(exc))
            meta = {}
            print(f"✗ {sample['sample_id']} {sample['title']} → {exc}")
        scores.append(score)
        metas.append(meta)
        if not score.error:
            print(
                f"✓ {score.sample_id} {score.title}\n"
                f"    期望维度 {score.expected_dims or '（无）'}　实报 {score.reported_dims or '（无）'}\n"
                f"    漏报 {score.missing_dims or '—'}　误报 {score.false_positive_dims or '—'}"
                f"　禁报命中 {score.forbidden_hit_dims or '—'}\n"
                f"    严重度 精确 {score.severity_exact}/{score.matched_pairs}　±1 {score.severity_within1}/{score.matched_pairs}\n"
                f"    证据可定位 {score.findings_grounded}/{score.findings_total}"
                f"　出处含「占位」{score.findings_placeholder_source_ref}/{score.findings_total}"
            )
        print()

    metrics = aggregate(scores)
    model_names = sorted({m.get("model_name") or "?" for m in metas if m.get("model_name")})
    is_mock = any("mock" in name.lower() for name in model_names)

    print("=" * 66)
    print("总指标")
    print("=" * 66)
    for key, value in metrics.items():
        print(f"  {key:34s} {value}")

    if is_mock:
        print(
            "\n⚠️⚠️⚠️  本次接的是**假网关**（" + ", ".join(model_names) + "）\n"
            "    这次结果只是 **harness 自检**（证明评测器本身跑得通），\n"
            "    **不是效果基线** —— 假网关返回的是编造的 JSON。\n"
            "    要建真基线：把 OPENAI_BASE_URL / OPENAI_MODEL 指向真实模型再跑。"
        )
    print()

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "base_url": base_url,
        "models": model_names,
        "is_mock_gateway": is_mock,
        "metrics": metrics,
        "samples": [s.to_dict() for s in scores],
        "meta": metas,
    }
    (RESULTS_DIR / "latest.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    if args.save_baseline:
        if is_mock and not args.force:
            print(
                "❌ **拒绝保存基线**：本次接的是假网关（" + ", ".join(model_names) + "）。\n"
                "   假网关返回的是编造的 JSON，把它存成基线 = 把假数字钉死成标准，\n"
                "   之后每次真跑都会「回退」—— 比没有基线更坏。\n"
                "   要建真基线：把 OPENAI_BASE_URL / OPENAI_MODEL 指向真实模型再跑。\n"
                "   （确实要存 mock 结果做调试用，加 --force。）"
            )
            return 1
        baseline = {
            "saved_at": payload["generated_at"],
            "models": model_names,
            "is_mock_gateway": is_mock,
            "metrics": metrics,
            "tolerance": DEFAULT_TOLERANCE,
        }
        BASELINE_PATH.write_text(json.dumps(baseline, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"✅ 基线已存：{BASELINE_PATH}")
        if is_mock:
            print("   ⚠️ 但这是**假网关**跑出来的基线 —— 别把它当效果基线用。")
        return 0

    if not args.no_compare and BASELINE_PATH.exists():
        baseline = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
        problems = compare_to_baseline(metrics, baseline)
        if problems:
            print("❌ 有指标相对基线回退：")
            for item in problems:
                print(f"   - {item}")
            print(f"\n（基线：{BASELINE_PATH}，基线模型：{baseline.get('models')}）")
            return 1
        print(f"✅ 与基线无明显回退（基线：{BASELINE_PATH}）")
    elif not args.no_compare:
        print("ℹ️ 还没有基线（eval/results/baseline.json）—— 确认本次结果后用 --save-baseline 存一份。")

    return 0


if __name__ == "__main__":
    sys.exit(main())
