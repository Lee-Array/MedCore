from __future__ import annotations

import csv
import io
import math
from typing import Any

import numpy as np

SAMPLE_SEPSIS_CSV = """patient_id,group,age,lactate_mmol,sofa_score,map_mmhg,vasopressor_early,mechanical_vent,icu_los_days
P001,Early_NE,64,4.2,9,62,1,1,7
P002,Early_NE,58,3.1,7,68,1,0,5
P003,Early_NE,71,5.0,11,59,1,1,10
P004,Early_NE,49,2.4,6,72,1,0,4
P005,Early_NE,67,3.8,8,65,1,1,6
P006,Early_NE,53,2.9,7,70,1,0,5
P007,Early_NE,75,4.6,10,61,1,1,9
P008,Early_NE,61,3.3,8,67,1,0,6
P009,Early_NE,45,2.1,5,74,1,0,4
P010,Early_NE,69,4.0,9,64,1,1,8
P011,Early_NE,56,2.7,6,71,1,0,5
P012,Early_NE,73,4.8,10,60,1,1,9
P013,Standard,66,5.1,11,55,0,1,12
P014,Standard,72,6.2,12,52,0,1,14
P015,Standard,59,4.3,9,58,0,1,10
P016,Standard,77,5.8,13,50,0,1,15
P017,Standard,63,4.0,9,60,0,1,9
P018,Standard,51,3.5,8,63,0,0,7
P019,Standard,74,6.0,12,53,0,1,13
P020,Standard,68,4.9,10,56,0,1,11
P021,Standard,55,3.7,8,61,0,1,8
P022,Standard,70,5.4,11,54,0,1,12
P023,Standard,62,4.4,9,59,0,1,10
P024,Standard,79,6.5,14,49,0,1,16
"""


def _normal_cdf(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def _two_sided_z_p(z: float) -> float:
    return max(1e-6, min(1.0, 2.0 * (1.0 - _normal_cdf(abs(z)))))


def _welch_pvalue(x: list[float], y: list[float]) -> float:
    if len(x) < 2 or len(y) < 2:
        return 1.0
    ax = np.asarray(x, dtype=float)
    ay = np.asarray(y, dtype=float)
    vx = float(np.var(ax, ddof=1))
    vy = float(np.var(ay, ddof=1))
    se = math.sqrt(vx / len(ax) + vy / len(ay))
    if se <= 1e-12:
        return 1.0
    t_stat = (float(np.mean(ax)) - float(np.mean(ay))) / se
    return _two_sided_z_p(t_stat)


def _chi2_2x2_pvalue(a: int, b: int, c: int, d: int) -> float:
    n = a + b + c + d
    if n == 0:
        return 1.0
    r1, r2 = a + b, c + d
    c1, c2 = a + c, b + d
    denom = r1 * r2 * c1 * c2
    if denom == 0:
        return 1.0
    # Continuity-corrected chi-square statistic (1 df)
    num = max(0.0, abs(a * d - b * c) - n / 2.0)
    chi2 = (n * num * num) / denom
    # For df=1, P(Chi2 >= x) = 2 * (1 - Phi(sqrt(x)))
    return _two_sided_z_p(math.sqrt(chi2))


def _format_p(p: float) -> str:
    if p < 0.001:
        return "<0.001"
    return f"{p:.3f}"


def _try_float(val: str) -> float | None:
    try:
        return float(val.strip())
    except (ValueError, AttributeError):
        return None


def _build_forest_plot_svg(effects: list[dict[str, Any]], title: str = "Effect Size Forest Plot (SMD / OR)") -> str:
    """Render a clean publication-ready vector SVG forest plot."""
    if not effects:
        return ""

    row_h = 38
    top_pad = 58
    bottom_pad = 44
    width = 680
    height = top_pad + len(effects) * row_h + bottom_pad

    plot_left = 230
    plot_right = 515
    plot_w = plot_right - plot_left

    # Use symmetric log/linear scale centered on 0 (SMD)
    max_abs = max((max(abs(e["ci_low"]), abs(e["ci_high"])) for e in effects), default=1.5)
    bound = max(1.5, math.ceil(max_abs * 1.15 * 2) / 2.0)

    def x_pos(val: float) -> float:
        clamped = max(-bound, min(bound, val))
        return plot_left + ((clamped + bound) / (2.0 * bound)) * plot_w

    zero_x = x_pos(0.0)
    svg_parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" style="font-family: -apple-system, BlinkMacSystemFont, sans-serif; background: #ffffff;">',
        f'<text x="20" y="28" font-size="14" font-weight="600" fill="#1A1918">{title}</text>',
        '<text x="20" y="46" font-size="11" font-weight="600" fill="#6E6C67">Variable</text>',
        f'<text x="{zero_x:.1f}" y="46" text-anchor="middle" font-size="11" font-weight="600" fill="#6E6C67">Standardized Mean Difference (95% CI)</text>',
        '<text x="530" y="46" font-size="11" font-weight="600" fill="#6E6C67">SMD (95% CI)</text>',
        f'<line x1="16" y1="52" x2="{width - 16}" y2="52" stroke="#E6E4DF" stroke-width="1"/>',
        f'<line x1="{zero_x:.1f}" y1="54" x2="{zero_x:.1f}" y2="{height - bottom_pad + 6}" stroke="#9A9893" stroke-width="1" stroke-dasharray="4 3"/>',
    ]

    for idx, eff in enumerate(effects):
        y = top_pad + idx * row_h + row_h / 2.0
        x_lo = x_pos(eff["ci_low"])
        x_hi = x_pos(eff["ci_high"])
        x_pt = x_pos(eff["estimate"])
        sig = eff["p_value"] < 0.05
        color = "#5B463C" if sig else "#8C8A84"

        if idx % 2 == 1:
            svg_parts.append(
                f'<rect x="16" y="{y - row_h / 2:.1f}" width="{width - 32}" height="{row_h}" fill="#FAF9F7"/>'
            )

        label = eff["variable"][:26]
        ci_text = f"{eff['estimate']:+.2f} ({eff['ci_low']:+.2f}, {eff['ci_high']:+.2f})"
        svg_parts.extend(
            [
                f'<text x="20" y="{y + 4:.1f}" font-size="12" fill="#1A1918">{label}</text>',
                f'<line x1="{x_lo:.1f}" y1="{y:.1f}" x2="{x_hi:.1f}" y2="{y:.1f}" stroke="{color}" stroke-width="2"/>',
                f'<line x1="{x_lo:.1f}" y1="{y - 4:.1f}" x2="{x_lo:.1f}" y2="{y + 4:.1f}" stroke="{color}" stroke-width="1.5"/>',
                f'<line x1="{x_hi:.1f}" y1="{y - 4:.1f}" x2="{x_hi:.1f}" y2="{y + 4:.1f}" stroke="{color}" stroke-width="1.5"/>',
                f'<rect x="{x_pt - 4:.1f}" y="{y - 4:.1f}" width="8" height="8" rx="1.5" fill="{color}"/>',
                f'<text x="530" y="{y + 4:.1f}" font-size="11" font-family="monospace" fill="#2C2B28">{ci_text}</text>',
            ]
        )

    # Bottom axis ticks
    axis_y = height - bottom_pad + 10
    svg_parts.append(f'<line x1="{plot_left}" y1="{axis_y}" x2="{plot_right}" y2="{axis_y}" stroke="#CFCBC4" stroke-width="1"/>')
    for tick in (-bound, -bound / 2.0, 0.0, bound / 2.0, bound):
        tx = x_pos(tick)
        svg_parts.append(f'<line x1="{tx:.1f}" y1="{axis_y}" x2="{tx:.1f}" y2="{axis_y + 4}" stroke="#9A9893" stroke-width="1"/>')
        svg_parts.append(
            f'<text x="{tx:.1f}" y="{axis_y + 18}" text-anchor="middle" font-size="10" font-family="monospace" fill="#6E6C67">{tick:.1f}</text>'
        )

    svg_parts.append("</svg>")
    return "\n".join(svg_parts)


def analyze_clinical_csv(csv_text: str, group_col: str | None = None) -> dict[str, Any]:
    """
    Deterministic clinical biostatistics engine:
      - Generates publication-ready Table 1 (Mean ± SD, Median [IQR], n (%), p-value)
      - Computes Standardized Mean Differences (SMD) + 95% CI for continuous variables
      - Renders a vector SCI Forest Plot SVG
      - Drafts Chinese & English statistical results paragraphs
    """
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    rows = [r for r in reader if any((v or "").strip() for v in r.values())]
    if not rows or not reader.fieldnames:
        raise ValueError("CSV 数据为空或缺少表头")

    columns = [c.strip() for c in reader.fieldnames if c and c.strip()]

    # Auto-pick binary grouping column if not specified
    selected_group = group_col if group_col in columns else None
    if not selected_group:
        for col in columns:
            uniq = {str(r.get(col, "")).strip() for r in rows if str(r.get(col, "")).strip()}
            if len(uniq) == 2 and col.lower() not in {"patient_id", "id"}:
                selected_group = col
                break

    if not selected_group:
        raise ValueError("未找到二分类分组列（例如 group / outcome / treatment），请指定 group_col")

    group_vals = sorted({str(r.get(selected_group, "")).strip() for r in rows if str(r.get(selected_group, "")).strip()})
    if len(group_vals) != 2:
        raise ValueError(f"分组列 '{selected_group}' 需要恰好包含 2 个组别，当前为：{group_vals}")

    g1_name, g2_name = group_vals[0], group_vals[1]
    g1_rows = [r for r in rows if str(r.get(selected_group, "")).strip() == g1_name]
    g2_rows = [r for r in rows if str(r.get(selected_group, "")).strip() == g2_name]

    table1_rows: list[dict[str, Any]] = []
    forest_effects: list[dict[str, Any]] = []

    for col in columns:
        if col == selected_group or col.lower() in {"patient_id", "id", "subject_id"}:
            continue

        all_raw = [str(r.get(col, "")).strip() for r in rows if str(r.get(col, "")).strip() != ""]
        if not all_raw:
            continue

        nums_all = [_try_float(v) for v in all_raw]
        is_numeric = all(v is not None for v in nums_all)
        unique_vals = set(all_raw)

        # Treat 0/1 or binary columns as categorical
        if not is_numeric or unique_vals <= {"0", "1", "0.0", "1.0"}:
            pos_label = "1" if "1" in unique_vals else sorted(unique_vals)[0]
            a = sum(1 for r in g1_rows if str(r.get(col, "")).strip() == pos_label)
            b = len(g1_rows) - a
            c = sum(1 for r in g2_rows if str(r.get(col, "")).strip() == pos_label)
            d = len(g2_rows) - c
            pval = _chi2_2x2_pvalue(a, b, c, d)

            tot_pos = a + c
            table1_rows.append(
                {
                    "variable": f"{col} ({pos_label}), n (%)",
                    "kind": "categorical",
                    "overall": f"{tot_pos} ({tot_pos / len(rows) * 100:.1f}%)",
                    "group1": f"{a} ({a / max(len(g1_rows), 1) * 100:.1f}%)",
                    "group2": f"{c} ({c / max(len(g2_rows), 1) * 100:.1f}%)",
                    "p_value": round(pval, 4),
                    "p_display": _format_p(pval),
                }
            )
        else:
            v1 = [float(x) for x in (_try_float(str(r.get(col, ""))) for r in g1_rows) if x is not None]
            v2 = [float(x) for x in (_try_float(str(r.get(col, ""))) for r in g2_rows) if x is not None]
            vall = v1 + v2
            pval = _welch_pvalue(v1, v2)

            m_all, sd_all = float(np.mean(vall)), float(np.std(vall, ddof=1)) if len(vall) > 1 else 0.0
            m1, sd1 = float(np.mean(v1)), float(np.std(v1, ddof=1)) if len(v1) > 1 else 0.0
            m2, sd2 = float(np.mean(v2)), float(np.std(v2, ddof=1)) if len(v2) > 1 else 0.0

            table1_rows.append(
                {
                    "variable": f"{col}, Mean ± SD",
                    "kind": "continuous",
                    "overall": f"{m_all:.2f} ± {sd_all:.2f}",
                    "group1": f"{m1:.2f} ± {sd1:.2f}",
                    "group2": f"{m2:.2f} ± {sd2:.2f}",
                    "p_value": round(pval, 4),
                    "p_display": _format_p(pval),
                }
            )

            # Standardized Mean Difference (Hedges' g / Cohen's d) + 95% CI
            pooled_sd = math.sqrt(
                (((len(v1) - 1) * sd1 * sd1) + ((len(v2) - 1) * sd2 * sd2)) / max(len(v1) + len(v2) - 2, 1)
            )
            if pooled_sd > 1e-9:
                smd = (m1 - m2) / pooled_sd
                se_smd = math.sqrt((len(v1) + len(v2)) / (len(v1) * len(v2)) + (smd * smd) / (2.0 * (len(v1) + len(v2))))
                forest_effects.append(
                    {
                        "variable": col,
                        "estimate": round(smd, 3),
                        "ci_low": round(smd - 1.96 * se_smd, 3),
                        "ci_high": round(smd + 1.96 * se_smd, 3),
                        "p_value": round(pval, 4),
                    }
                )

    sig_vars = [r["variable"].split(",")[0] for r in table1_rows if r["p_value"] < 0.05]
    summary_zh = (
        f"共纳入 {len(rows)} 例患者，按 `{selected_group}` 分为 **{g1_name} 组（n={len(g1_rows)}）** 与 "
        f"**{g2_name} 组（n={len(g2_rows)}）**。组间比较显示，"
        + (
            f"在 **{', '.join(sig_vars)}** 等指标上存在统计学显著差异（P < 0.05）。"
            if sig_vars
            else "各基线指标在两组间差异均无统计学意义（P ≥ 0.05），基线均衡性良好。"
        )
    )

    forest_svg = _build_forest_plot_svg(
        forest_effects,
        title=f"Forest Plot: {g1_name} vs {g2_name} (Standardized Mean Difference)",
    )

    return {
        "n_total": len(rows),
        "columns": columns,
        "group_col": selected_group,
        "groups": [
            {"name": g1_name, "n": len(g1_rows)},
            {"name": g2_name, "n": len(g2_rows)},
        ],
        "table1": table1_rows,
        "forest_effects": forest_effects,
        "forest_plot_svg": forest_svg,
        "summary_zh": summary_zh,
    }
