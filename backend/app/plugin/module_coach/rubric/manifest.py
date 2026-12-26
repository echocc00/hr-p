"""方法论的**按需装载器**与装载预算。

Task 4 把方法论编译成了技能包（``SKILL.md`` + ``references/<key>.md``），
形状是「索引常驻、细节按需读入」。本模块补上**另一半**：

1. **真实 token 计数**（``count_tokens``）—— Task 4 的清单里 ``tokens`` 是 0 占位，
   装载预算若按 0 算就成了摆设；这里用 tiktoken 真数；
2. **按需装载**（``load_dimension_payload``）—— 只装载被点名的维度分片，
   并在**超预算时抛错**（N1：绝不静默截断 —— 截断会让模型按「半套方法论」判分，
   产出看起来正常、实则标准残缺）；
3. **口径同源**（``build_manifest``）—— 清单里每维度的 ``tokens`` =
   ``count_tokens(render_dimension_markdown(dim))``，而 ``references/<key>.md``
   的内容正是 ``render_dimension_markdown`` 的产物 → **被计数的文本与被注入的文本同源**。

**编码表 vendored 进仓库**（``rubric/_tokenizer_cache/``，由 ``Path(__file__)`` 推导）：
``tiktoken.get_encoding`` 第一次调用就要去下载那张 1.6MB 的 BPE 表 ——
文本再短也一样，与「文本长短」无关。表随包走 → 计数**完全离线**，
不因网络抖动而漂移。取不到表时抛**可读**错误，**绝不静默返回 0**
（静默 0 会让装载预算形同虚设）。
"""

from __future__ import annotations

import hashlib
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import tiktoken

from app.plugin.module_coach.common.core_adapter import CustomException

from ..setting import coach_settings
from .schema import RubricSnapshot
from .skill import compile_skill, dimension_summary, render_dimension_markdown, render_meta_yaml
from .skill_schema import SkillDimensionRef, SkillManifest

# 分片之间的分隔符（两段式注入时把各维度分片拼成一段文本）。
FRAGMENT_SEPARATOR: str = "\n\n"

# **随包 vendored 的编码** → 它的编码表下载 URL。
#
# tiktoken 的缓存文件名 = ``sha1(blob 下载 URL)`` 的十六进制
# （见 ``tiktoken.load.read_file_cached``）—— 仓库里那份编码表就是按这个规则命名的。
# 有了这张表，我们才能在**调用 tiktoken 之前**就知道「表该在哪个文件」，
# 从而**拒绝静默联网下载**（见 ``_get_encoding``）。
VENDORED_BLOB_URLS: dict[str, str] = {
    "cl100k_base": "https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken",
}


def _vendored_cache_key(encoding_name: str) -> str | None:
    """算出某个编码在本仓库的编码表缓存文件名。

    参数:
    - encoding_name (str): 编码名（如 ``cl100k_base``）。

    返回:
    - str | None: 缓存文件名（40 位十六进制）；该编码**没有**随包 vendored 时返回 None。
    """
    url = VENDORED_BLOB_URLS.get(encoding_name)
    if url is None:
        return None
    return hashlib.sha1(url.encode()).hexdigest()


@lru_cache(maxsize=4)
def _get_encoding(encoding_name: str, cache_dir: str) -> Any:
    """取 tiktoken 编码器（按编码名 + 缓存目录缓存）。

    ``tiktoken`` 只认环境变量 ``TIKTOKEN_CACHE_DIR`` 来定位缓存目录，
    没有「传参指定目录」的接口 —— 故这里在调用前把它指向配置里的目录
    （值来自配置，不是散落的 ``os.environ.get``，G3）。

    **随包 vendored 的编码必须先在本地命中**（不联网下载）：
    ``tiktoken`` 找不到缓存文件时会**默默去网上下载** —— 那会让「编码表随包走、
    计数完全离线」这条承诺在运行期失效（容器首次启动要出网；无出网环境里则表现为
    一个说不清的 500）。故这里**先核对本地文件在不在**，不在就直接抛可读错误。

    参数:
    - encoding_name (str): 编码名（如 ``cl100k_base``）。
    - cache_dir (str): 编码表缓存目录。

    返回:
    - Any: tiktoken 编码器。

    异常:
    - CustomException: 编码名不认识、随包编码表不在缓存目录、或编码表取不到时抛出，
      消息指明编码名与缓存目录。
    """
    cache_key = _vendored_cache_key(encoding_name)
    if cache_key is not None:
        table_path = Path(cache_dir) / cache_key
        if not table_path.is_file():
            raise CustomException(
                msg=(
                    f"方法论 token 计数不可用：编码表 {encoding_name} 不在缓存目录"
                    f"（期望 {table_path}）—— 编码表应随包部署，不允许运行时联网下载"
                )
            )

    os.environ["TIKTOKEN_CACHE_DIR"] = cache_dir
    try:
        return tiktoken.get_encoding(encoding_name)
    except CustomException:
        # 业务异常原样上抛（底座 AST 护栏要求：宽泛 except 转换异常前必须先放行业务异常）
        raise
    except Exception as exc:
        raise CustomException(
            msg=(
                f"方法论 token 计数不可用：无法加载编码表 {encoding_name}"
                f"（缓存目录 {cache_dir}）：{exc}"
            )
        ) from exc


def count_tokens(text: str) -> int:
    """数一段文本的 token 数（真实计数，非估算）。

    参数:
    - text (str): 待计数文本。

    返回:
    - int: token 数。

    异常:
    - CustomException: 编码表取不到时抛出（**绝不静默返回 0**）。
    """
    encoding = _get_encoding(coach_settings.LLM_TOKENIZER_ENCODING, str(coach_settings.LLM_TOKENIZER_CACHE_DIR))
    return len(encoding.encode(text))


def build_manifest(snapshot: RubricSnapshot, out_dir: Path | None = None) -> SkillManifest:
    """构造带**真实 token 数**的技能包清单。

    与 Task 4 的 ``compile_skill`` 分工：``compile_skill`` 产出「骨架版」产物
    （``tokens`` 全 0 占位），本函数是它的**升级版** ——
    ① 编译骨架（给出 ``out_dir`` 时）；② 每维度 ``tokens`` 真实计数、
    ``total_tokens`` 求和；③ 重写 ``meta.yaml``（带真实 token 数）；
    ④ 返回带真实 token 数的清单。

    ``out_dir`` 为 None 时**只算清单、不落盘** —— 发布路径用它：
    发布是「版本治理」动作，不该顺手改写仓库里的编译产物（G6：产物是仓库资产）。

    参数:
    - snapshot (RubricSnapshot): 方法论快照。
    - out_dir (Path | None): 技能包的**场景目录**（如 ``SKILLS_DIR / scene``）；
      None 表示只算清单不落盘。

    返回:
    - SkillManifest: 带真实 token 数的技能包清单。

    异常:
    - CustomException: 编码表取不到（token 计数不可用）、维度 key 不能当文件名用、
      或产物落盘失败。
    """
    if out_dir is not None:
        compile_skill(snapshot, out_dir)

    dimensions: list[SkillDimensionRef] = [
        SkillDimensionRef(
            key=dim.key,
            name=dim.name,
            weight=dim.weight,
            summary=dimension_summary(dim),
            tokens=count_tokens(render_dimension_markdown(dim)),
        )
        for dim in snapshot.dimensions
    ]
    manifest = SkillManifest(
        scene=snapshot.scene,
        version=snapshot.version,
        checksum=snapshot.checksum,
        dimensions=dimensions,
        total_tokens=sum(ref.tokens for ref in dimensions),
    )

    if out_dir is not None:
        version_dir = Path(out_dir) / f"v{snapshot.version}"
        version_dir.mkdir(parents=True, exist_ok=True)
        (version_dir / "meta.yaml").write_text(render_meta_yaml(manifest), encoding="utf-8", newline="\n")
    return manifest


def _skill_package_dir(manifest: SkillManifest) -> Path:
    """定位技能包目录（``SKILLS_DIR/<scene>/v<version>``）。

    参数:
    - manifest (SkillManifest): 技能包清单。

    返回:
    - Path: 技能包目录。
    """
    return coach_settings.SKILLS_DIR / manifest.scene / f"v{manifest.version}"


def load_dimension_payload(manifest: SkillManifest, dimension_keys: list[str], budget: int) -> str:
    """按需装载指定维度分片，并在**超预算时抛错**（N1：绝不截断）。

    装载的是**磁盘上的分片**（``references/<key>.md``）—— 那些文件正是
    ``render_dimension_markdown`` 的产物，而清单里每维度的 ``tokens``
    就是同一段文本的计数 → **被计数的文本与被注入的文本同源**，
    预算才是真预算（不是装饰）。

    参数:
    - manifest (SkillManifest): 技能包清单（提供场景、版本与分片位置）。
    - dimension_keys (list[str]): 要装载的维度 key（按给定顺序拼接）。
    - budget (int): 装载预算（token 数）。

    返回:
    - str: 拼好的评判标准文本；维度清单为空时返回空串。

    异常:
    - CustomException: 技能包未编译、维度分片缺失、或装载量超预算（超预算**不截断**，直接失败）。
    """
    if not dimension_keys:
        return ""

    package_dir = _skill_package_dir(manifest)
    if not package_dir.is_dir():
        raise CustomException(
            msg=f"方法论技能包未编译（缺少 {manifest.scene}/v{manifest.version}），请先编译技能包再按需装载",
        )

    fragments: list[str] = []
    total = 0
    for key in dimension_keys:
        fragment_path = package_dir / "references" / f"{key}.md"
        try:
            fragment = fragment_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise CustomException(msg=f"方法论技能包缺少维度分片：{key}（请确认方法论版本与技能包已编译）") from exc
        tokens = count_tokens(fragment)
        total += tokens
        fragments.append(fragment)

    if total > budget:
        raise CustomException(msg=f"方法论装载超出上下文预算（需 {total} token，预算 {budget}）")

    return FRAGMENT_SEPARATOR.join(fragments)
