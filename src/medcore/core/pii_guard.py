from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class SanitizeResult:
    sanitized_text: str
    redacted_counts: dict[str, int] = field(default_factory=dict)

    @property
    def total_redacted(self) -> int:
        return sum(self.redacted_counts.values())

    def summary(self) -> str:
        if self.total_redacted == 0:
            return ""
        parts = [f"{k}×{v}" for k, v in self.redacted_counts.items()]
        return f"已自动脱敏患者敏感信息（{'、'.join(parts)}），原隐私数据不会发送给外部大模型"


# Conservative clinical PII/PHI patterns designed to avoid touching medical values (BP, PMIDs, dosages)
_PII_RULES: list[tuple[str, re.Pattern[str], str]] = [
    (
        "身份证号",
        re.compile(r"\b[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx]\b"),
        "[已脱敏身份证号]",
    ),
    (
        "手机号",
        re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),
        "[已脱敏手机号]",
    ),
    (
        "患者姓名",
        re.compile(r"(患者姓名|病人姓名|姓名)\s*[:：]\s*([\u4e00-\u9fa5]{2,4})"),
        r"\1：[已脱敏姓名]",
    ),
    (
        "住院/病历号",
        re.compile(r"(住院号|病历号|就诊卡号|门诊号)\s*[:：]?\s*([A-Za-z0-9\-]{5,20})"),
        r"\1：[已脱敏编号]",
    ),
    (
        "邮箱",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        "[已脱敏邮箱]",
    ),
]


def sanitize_clinical_pii(text: str) -> SanitizeResult:
    """Redact common patient PII/PHI before sending clinical text to external LLMs or APIs."""
    current = text
    counts: dict[str, int] = {}
    for label, pattern, replacement in _PII_RULES:
        new_text, n = pattern.subn(replacement, current)
        if n > 0:
            counts[label] = counts.get(label, 0) + n
            current = new_text
    return SanitizeResult(sanitized_text=current, redacted_counts=counts)
