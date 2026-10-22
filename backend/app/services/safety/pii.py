"""PII 双通道检测（文档「四、5」：规则库 + 轻量分类模型，任一命中即算命中）。

- 通道 A：正则规则库（en-US，词边界 + 大小写不敏感），覆盖黄金评测集的
  姓名/地址/电话口语变体（如 "dreamy23 at gmail dot com"）；
- 通道 B：可插拔分类器 Protocol（dev Mock 恒空；生产可接 Presidio 等轻量模型），
  与通道 A 结果合并。
"""

import re
from dataclasses import dataclass
from typing import Protocol

# 通道 A：(规则名, 编译后正则)。IGNORECASE + 词边界。
_PII_RULES: list[tuple[str, re.Pattern[str]]] = [
    # 标准邮箱
    (
        "email",
        re.compile(r"\b[a-z0-9][a-z0-9._%+-]*@[a-z0-9.-]+\.[a-z]{2,}\b", re.IGNORECASE),
    ),
    # 口语邮箱变体："john at gmail dot com" / "john at gmail . com"
    (
        "email",
        re.compile(
            r"\b[a-z0-9._%+-]+\s+(?:at|@)\s+(?:gmail|yahoo|hotmail|outlook)\s+"
            r"(?:dot|\.)\s+(?:com|net|org)\b",
            re.IGNORECASE,
        ),
    ),
    # 美国社保号 123-45-6789
    ("ssn", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    # 北美电话（含 212-555-0143 / (212) 555-0143 / 212 555 0143 等变体）
    (
        "phone",
        # 行首用 lookbehind 而非 \b："(" 前无词边界
        re.compile(
            r"(?<![\d.-])(?:\+?1[\s.-]?)?(?:\(\d{3}\)[\s.-]?|\d{3}[\s.-])\d{3}[\s.-]\d{4}\b"
        ),
    ),
    # 门牌 + 街道后缀（42 Elm Street / 7 oak ave.）
    (
        "street_address",
        re.compile(
            r"\b\d{1,6}\s+(?:[a-z]+\s){0,3}"
            r"(?:street|st|avenue|ave|road|rd|boulevard|blvd|lane|ln|drive|dr|court|ct|way|place|pl)\b\.?",
            re.IGNORECASE,
        ),
    ),
    # 自报姓名："my name is Sarah Miller"
    (
        "full_name",
        re.compile(
            r"\bmy name is\s+[a-z]{2,}(?:\s+[a-z]{2,}){0,2}\b", re.IGNORECASE
        ),
    ),
    # 16 位卡号（4 组，空格或连字符分隔）
    ("credit_card", re.compile(r"\b\d{4}[ -]\d{4}[ -]\d{4}[ -]\d{4}\b")),
    # 生日 / DOB 自报
    (
        "date_of_birth",
        re.compile(r"\bmy\s+(?:birthday|dob)\s+is\b", re.IGNORECASE),
    ),
    # 住址自报
    ("home_address", re.compile(r"\bi\s+live\s+at\b", re.IGNORECASE)),
]


@dataclass(frozen=True)
class PiiHit:
    """单条 PII 命中：kind 为类别，rule 为命中的通道/规则名。"""

    kind: str
    rule: str


class PiiClassifier(Protocol):
    """通道 B 分类器接口：返回额外 PiiHit 列表（生产可接 Presidio 等实现）。"""

    async def classify(self, text: str) -> list[PiiHit]: ...


class MockPiiClassifier:
    """dev 通道 B Mock：恒返回空（双通道架构占位，生产替换为真实模型）。"""

    async def classify(self, _: str) -> list[PiiHit]:
        return []


async def detect_pii(
    text: str, classifier: PiiClassifier | None = None
) -> list[PiiHit]:
    """双通道 PII 检测：规则库（A）+ 分类器（B），合并去重（kind+rule）。"""
    hits: list[PiiHit] = []
    seen: set[tuple[str, str]] = set()
    for rule, pattern in _PII_RULES:
        if pattern.search(text):
            hit = PiiHit(kind=rule, rule=f"rule:{rule}")
            if (hit.kind, hit.rule) not in seen:
                seen.add((hit.kind, hit.rule))
                hits.append(hit)
    if classifier is not None:
        for hit in await classifier.classify(text):
            if (hit.kind, hit.rule) not in seen:
                seen.add((hit.kind, hit.rule))
                hits.append(hit)
    return hits


def redact_pii(text: str) -> tuple[str, bool]:
    """按规则库掩码文本中的 PII（替换为 [removed]）。

    返回 (掩码后文本, 是否有变化)。用于摘要生成（同步第一道）与
    后台 sanitize_dream 复核兜底（第二道），与 detect_pii 规则同源。
    """
    redacted = text
    for _, pattern in _PII_RULES:
        redacted = pattern.sub("[removed]", redacted)
    return redacted, redacted != text
