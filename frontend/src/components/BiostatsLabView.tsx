"use client";

import { useState } from "react";
import { BarChart3, Check, Copy, Download, FlaskConical, Loader2, Upload } from "lucide-react";
import { analyzeBiostatsCsv, fetchBiostatsSample } from "@/lib/api";

export function BiostatsLabView() {
  const [csvText, setCsvText] = useState("");
  const [groupCol, setGroupCol] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  const [result, setResult] = useState<Awaited<ReturnType<typeof analyzeBiostatsCsv>> | null>(
    null
  );

  const handleLoadSample = async () => {
    setError("");
    const sample = await fetchBiostatsSample();
    setCsvText(sample.csv_text);
    setGroupCol(sample.group_col);
  };

  const handleFileUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      setCsvText(String(reader.result || ""));
      setGroupCol("");
    };
    reader.readAsText(file, "utf-8");
  };

  const handleRun = async () => {
    if (!csvText.trim()) return;
    setLoading(true);
    setError("");
    try {
      const res = await analyzeBiostatsCsv({
        csv_text: csvText,
        group_col: groupCol.trim() || null,
      });
      setResult(res);
      setGroupCol(res.group_col);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  const handleDownloadSvg = () => {
    if (!result?.forest_plot_svg) return;
    const blob = new Blob([result.forest_plot_svg], { type: "image/svg+xml;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "medcore-forest-plot.svg";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  const handleCopySummary = async () => {
    if (!result?.summary_zh) return;
    await navigator.clipboard.writeText(result.summary_zh);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="flex h-screen min-w-0 flex-1 flex-col bg-scira-bg dark:bg-scira-darkBg">
      <header className="flex h-12 items-center justify-between border-b border-scira-border/70 px-6 dark:border-scira-darkBorder">
        <div className="flex items-center gap-2">
          <BarChart3 className="h-4 w-4 text-scira-espresso dark:text-amber-300" />
          <h1 className="text-sm font-medium text-scira-ink dark:text-white">
            临床统计与 SCI 作图实验室
          </h1>
          <span className="hidden rounded-full bg-scira-amberBg px-2.5 py-0.5 text-[11px] font-medium text-scira-amberText dark:bg-amber-500/20 dark:text-amber-300 sm:inline">
            自动生成基线 Table 1 · Welch t / χ² 检验 · 矢量森林图 SVG
          </span>
        </div>
      </header>

      <div className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto max-w-5xl space-y-5">
          {/* Upload & Config Card */}
          <div className="rounded-2xl border border-scira-border bg-white p-5 shadow-[0_1px_4px_rgba(0,0,0,0.03)] dark:border-scira-darkBorder dark:bg-scira-darkCard">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <button
                  onClick={() => void handleLoadSample()}
                  className="inline-flex items-center gap-1.5 rounded-full border border-scira-border bg-scira-bg px-3.5 py-1.5 text-xs font-medium text-scira-ink transition hover:bg-scira-sidebar dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-white"
                >
                  <FlaskConical className="h-3.5 w-3.5" />
                  加载 ICU 脓毒症示例队列 (n=24)
                </button>
                <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-scira-border bg-white px-3.5 py-1.5 text-xs font-medium text-scira-muted transition hover:text-scira-ink dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-stone-300">
                  <Upload className="h-3.5 w-3.5" />
                  上传临床 CSV
                  <input type="file" accept=".csv,.txt" onChange={handleFileUpload} className="hidden" />
                </label>
              </div>

              <div className="flex items-center gap-2">
                <input
                  value={groupCol}
                  onChange={(e) => setGroupCol(e.target.value)}
                  placeholder="分组列名（留空自动识别）"
                  className="w-44 rounded-full border border-scira-border bg-scira-bg px-3 py-1.5 text-xs text-scira-ink focus:outline-none dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-white"
                />
                <button
                  onClick={() => void handleRun()}
                  disabled={loading || !csvText.trim()}
                  className="inline-flex items-center gap-1.5 rounded-full bg-scira-espresso px-5 py-1.5 text-xs font-medium text-white transition hover:bg-scira-espressoHover disabled:opacity-50"
                >
                  {loading && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                  运行统计分析
                </button>
              </div>
            </div>

            <textarea
              rows={5}
              value={csvText}
              onChange={(e) => setCsvText(e.target.value)}
              placeholder="在此粘贴临床队列 CSV 数据（含表头，如 patient_id,group,age,lactate_mmol,sofa_score...），或点击上方「加载 ICU 脓毒症示例队列」直接体验..."
              className="w-full rounded-xl border border-scira-border bg-scira-bg p-3 font-mono text-[11px] text-scira-ink focus:border-scira-espresso focus:outline-none dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-stone-200"
            />
            {error && <p className="mt-2 text-xs text-red-600">{error}</p>}
          </div>

          {/* Results */}
          {result && (
            <>
              {/* Statistical Summary */}
              <div className="rounded-2xl border border-scira-border bg-white p-5 dark:border-scira-darkBorder dark:bg-scira-darkCard">
                <div className="mb-2 flex items-center justify-between">
                  <span className="text-xs font-semibold text-scira-ink dark:text-white">
                    统计学结果摘要（可直接用于论文 Results 部分）
                  </span>
                  <button
                    onClick={() => void handleCopySummary()}
                    className="inline-flex items-center gap-1 rounded-full border border-scira-border px-2.5 py-1 text-[11px] text-scira-muted hover:text-scira-ink dark:border-scira-darkBorder dark:text-stone-300"
                  >
                    {copied ? <Check className="h-3 w-3 text-emerald-600" /> : <Copy className="h-3 w-3" />}
                    {copied ? "已复制" : "复制段落"}
                  </button>
                </div>
                <p className="text-sm leading-relaxed text-[#2C2B28] dark:text-stone-200">
                  {result.summary_zh.replace(/\*\*/g, "")}
                </p>
              </div>

              {/* Publication-Ready Table 1 */}
              <div className="rounded-2xl border border-scira-border bg-white p-5 dark:border-scira-darkBorder dark:bg-scira-darkCard">
                <div className="mb-3 flex items-center justify-between">
                  <h2 className="text-sm font-semibold text-scira-ink dark:text-white">
                    Table 1. 基线特征与组间比较（n = {result.n_total}）
                  </h2>
                  <span className="font-mono text-[11px] text-scira-muted">
                    分组列：{result.group_col}
                  </span>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-y border-scira-border text-scira-muted dark:border-scira-darkBorder">
                        <th className="py-2 pr-4 font-semibold">变量 (Variable)</th>
                        <th className="py-2 pr-4 font-semibold">总体 (n={result.n_total})</th>
                        <th className="py-2 pr-4 font-semibold">
                          {result.groups[0]?.name} (n={result.groups[0]?.n})
                        </th>
                        <th className="py-2 pr-4 font-semibold">
                          {result.groups[1]?.name} (n={result.groups[1]?.n})
                        </th>
                        <th className="py-2 font-semibold">P value</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-scira-border/60 dark:divide-scira-darkBorder">
                      {result.table1.map((row) => (
                        <tr key={row.variable}>
                          <td className="py-2 pr-4 font-medium text-scira-ink dark:text-white">
                            {row.variable}
                          </td>
                          <td className="py-2 pr-4 font-mono text-scira-muted dark:text-stone-300">
                            {row.overall}
                          </td>
                          <td className="py-2 pr-4 font-mono text-scira-ink dark:text-stone-200">
                            {row.group1}
                          </td>
                          <td className="py-2 pr-4 font-mono text-scira-ink dark:text-stone-200">
                            {row.group2}
                          </td>
                          <td
                            className={`py-2 font-mono font-semibold ${
                              row.p_value < 0.05
                                ? "text-scira-espresso dark:text-amber-300"
                                : "text-scira-muted"
                            }`}
                          >
                            {row.p_display}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* SCI Vector Forest Plot SVG */}
              {result.forest_plot_svg && (
                <div className="rounded-2xl border border-scira-border bg-white p-5 dark:border-scira-darkBorder dark:bg-scira-darkCard">
                  <div className="mb-3 flex items-center justify-between">
                    <h2 className="text-sm font-semibold text-scira-ink dark:text-white">
                      Figure 1. 组间效应量森林图（矢量 SVG，可直接投稿）
                    </h2>
                    <button
                      onClick={handleDownloadSvg}
                      className="inline-flex items-center gap-1.5 rounded-full bg-scira-espresso px-3.5 py-1 text-xs font-medium text-white hover:bg-scira-espressoHover"
                    >
                      <Download className="h-3.5 w-3.5" />
                      下载矢量图 (.svg)
                    </button>
                  </div>
                  <div
                    className="overflow-x-auto rounded-xl border border-scira-border bg-white p-2"
                    dangerouslySetInnerHTML={{ __html: result.forest_plot_svg }}
                  />
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
