from __future__ import annotations

import re
from typing import Any


def calculate_map(sbp: int, dbp: int) -> dict[str, Any]:
    map_val = round((sbp + 2 * dbp) / 3.0, 1)
    note = (
        "MAP < 65 mmHg（提示低灌注/休克风险，脓毒症指南通常建议血管活性药维持 MAP ≥ 65 mmHg）"
        if map_val < 65
        else "MAP ≥ 65 mmHg（达到常规灌注目标）"
    )
    return {
        "tool": "clinical_calculator.map",
        "input": {"sbp": sbp, "dbp": dbp},
        "result": {"map_mmhg": map_val, "interpretation": note},
        "summary": f"已自动计算平均动脉压 MAP = {map_val} mmHg（{note}）",
    }


def calculate_bmi(height_cm: float, weight_kg: float) -> dict[str, Any]:
    height_m = height_cm / 100.0
    bmi = round(weight_kg / (height_m * height_m), 1)
    if bmi < 18.5:
        cat = "偏瘦"
    elif bmi < 24.0:
        cat = "正常范围（中国成人标准）"
    elif bmi < 28.0:
        cat = "超重"
    else:
        cat = "肥胖"
    return {
        "tool": "clinical_calculator.bmi",
        "input": {"height_cm": height_cm, "weight_kg": weight_kg},
        "result": {"bmi": bmi, "category": cat},
        "summary": f"已自动计算 BMI = {bmi} kg/m²（{cat}）",
    }


def calculate_egfr_ckd_epi_2021(scr_umol_l: float, age: int, is_female: bool) -> dict[str, Any]:
    """2021 CKD-EPI creatinine equation (race-free), converting µmol/L -> mg/dL (/88.4)."""
    scr_mg_dl = scr_umol_l / 88.4
    kappa = 0.7 if is_female else 0.9
    alpha = -0.241 if is_female else -0.302
    sex_factor = 1.012 if is_female else 1.0
    ratio = scr_mg_dl / kappa
    egfr = 142.0 * (min(ratio, 1.0) ** alpha) * (max(ratio, 1.0) ** -1.200) * (0.9938 ** age) * sex_factor
    egfr = round(egfr, 1)

    if egfr >= 90:
        stage = "G1（肾功能正常或偏高）"
    elif egfr >= 60:
        stage = "G2（轻度下降）"
    elif egfr >= 45:
        stage = "G3a（轻中度下降，部分经肾排泄药物需评估减量）"
    elif egfr >= 30:
        stage = "G3b（中重度下降，需重点调整肾排泄药物剂量）"
    elif egfr >= 15:
        stage = "G4（重度下降）"
    else:
        stage = "G5（肾衰竭期）"

    return {
        "tool": "clinical_calculator.egfr",
        "input": {"scr_umol_l": scr_umol_l, "age": age, "sex": "female" if is_female else "male"},
        "result": {"egfr_ml_min_173m2": egfr, "ckd_stage": stage},
        "summary": f"已按 CKD-EPI 2021 计算 eGFR = {egfr} mL/min/1.73m²（{stage}）",
    }


def try_run_clinical_calculator(query: str) -> dict[str, Any] | None:
    """
    Deterministic clinical score / formula tool (zero LLM arithmetic hallucination).
    Supports:
      - MAP (Mean Arterial Pressure): e.g. '血压 80/50' or 'BP 90/60'
      - BMI: e.g. '身高175cm 体重80kg'
      - eGFR (CKD-EPI 2021): e.g. '男性 65岁 肌酐 180 umol/L'
    """
    # 1. Mean Arterial Pressure (MAP) detection
    bp_match = re.search(r"(?:血压|bp|sbp/dbp)\s*[:：]?\s*(\d{2,3})\s*/\s*(\d{2,3})", query, flags=re.IGNORECASE)
    if bp_match:
        sbp = int(bp_match.group(1))
        dbp = int(bp_match.group(2))
        if 40 <= dbp < sbp <= 260:
            return calculate_map(sbp=sbp, dbp=dbp)

    # 2. BMI detection
    h_match = re.search(r"身高\s*[:：]?\s*(\d{3}(?:\.\d+)?)\s*(?:cm|厘米)?", query, flags=re.IGNORECASE)
    w_match = re.search(r"体重\s*[:：]?\s*(\d{2,3}(?:\.\d+)?)\s*(?:kg|公斤)?", query, flags=re.IGNORECASE)
    if h_match and w_match:
        h_cm = float(h_match.group(1))
        w_kg = float(w_match.group(1))
        if 100.0 <= h_cm <= 230.0 and 20.0 <= w_kg <= 250.0:
            return calculate_bmi(height_cm=h_cm, weight_kg=w_kg)

    # 3. eGFR detection (creatinine in umol/L + age)
    scr_match = re.search(r"(?:肌酐|scr|cr)\s*[:：]?\s*(\d{2,4}(?:\.\d+)?)", query, flags=re.IGNORECASE)
    age_match = re.search(r"(\d{1,3})\s*岁", query)
    if scr_match and age_match:
        scr = float(scr_match.group(1))
        age = int(age_match.group(1))
        is_female = bool(re.search(r"女性|女患者|女[,，\s]|female", query, flags=re.IGNORECASE))
        if 20.0 <= scr <= 2000.0 and 18 <= age <= 110:
            return calculate_egfr_ckd_epi_2021(scr_umol_l=scr, age=age, is_female=is_female)

    return None
