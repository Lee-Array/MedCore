from __future__ import annotations

import re
from typing import Any


def try_run_clinical_calculator(query: str) -> dict[str, Any] | None:
    """
    Deterministic clinical score / formula tool (zero LLM arithmetic hallucination).
    Currently supports:
      - MAP (Mean Arterial Pressure): e.g. '血压 80/50' or 'BP 90/60'
      - BMI: e.g. '身高175cm 体重80kg'
    """
    # 1. Mean Arterial Pressure (MAP) detection
    bp_match = re.search(r"(?:血压|bp|sbp/dbp)\s*[:：]?\s*(\d{2,3})\s*/\s*(\d{2,3})", query, flags=re.IGNORECASE)
    if bp_match:
        sbp = int(bp_match.group(1))
        dbp = int(bp_match.group(2))
        if 40 <= dbp < sbp <= 260:
            map_val = round((sbp + 2 * dbp) / 3.0, 1)
            note = "MAP < 65 mmHg（提示低灌注/休克风险，脓毒症指南通常建议血管活性药维持 MAP ≥ 65 mmHg）" if map_val < 65 else "MAP ≥ 65 mmHg（达到常规灌注目标）"
            return {
                "tool": "clinical_calculator.map",
                "input": {"sbp": sbp, "dbp": dbp},
                "result": {"map_mmhg": map_val, "interpretation": note},
                "summary": f"已自动计算平均动脉压 MAP = {map_val} mmHg（{note}）",
            }

    # 2. BMI detection
    h_match = re.search(r"身高\s*[:：]?\s*(\d{3}(?:\.\d+)?)\s*(?:cm|厘米)?", query, flags=re.IGNORECASE)
    w_match = re.search(r"体重\s*[:：]?\s*(\d{2,3}(?:\.\d+)?)\s*(?:kg|公斤)?", query, flags=re.IGNORECASE)
    if h_match and w_match:
        height_m = float(h_match.group(1)) / 100.0
        weight_kg = float(w_match.group(1))
        if 1.0 <= height_m <= 2.3 and 20 <= weight_kg <= 250:
            bmi = round(weight_kg / (height_m * height_m), 1)
            return {
                "tool": "clinical_calculator.bmi",
                "input": {"height_cm": float(h_match.group(1)), "weight_kg": weight_kg},
                "result": {"bmi": bmi},
                "summary": f"已自动计算 BMI = {bmi} kg/m²",
            }

    return None
