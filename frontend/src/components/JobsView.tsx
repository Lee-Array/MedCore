"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Clock,
  Loader2,
  Play,
  Plus,
  RefreshCw,
  Server,
  Trash2,
} from "lucide-react";
import type { JobRunRecord, MCPServerConfig, ScheduledJobRecord } from "@/lib/types";
import {
  createJob,
  deleteJob,
  fetchJobRuns,
  fetchJobs,
  fetchMCPServers,
  reloadMCPServers,
  runJobNow,
  toggleJob,
} from "@/lib/api";

export function JobsView() {
  const [jobs, setJobs] = useState<ScheduledJobRecord[]>([]);
  const [mcpServers, setMcpServers] = useState<MCPServerConfig[]>([]);
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);
  const [runs, setRuns] = useState<JobRunRecord[]>([]);
  const [runningJobId, setRunningJobId] = useState<string | null>(null);
  const [reloadingMcp, setReloadingMcp] = useState(false);

  const [name, setName] = useState("");
  const [topic, setTopic] = useState("");
  const [jobType, setJobType] = useState<"epub_radar" | "topic_digest">("epub_radar");
  const [intervalMinutes, setIntervalMinutes] = useState(1440);

  const loadAll = useCallback(async () => {
    const [j, m] = await Promise.all([
      fetchJobs().catch(() => []),
      fetchMCPServers().catch(() => []),
    ]);
    setJobs(j);
    setMcpServers(m);
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const loadRuns = async (jobId: string) => {
    setSelectedJobId(jobId);
    const r = await fetchJobRuns(jobId).catch(() => []);
    setRuns(r);
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !topic.trim()) return;
    const created = await createJob({
      name: name.trim(),
      topic: topic.trim(),
      job_type: jobType,
      interval_minutes: intervalMinutes,
    });
    setName("");
    setTopic("");
    setJobs((prev) => [created, ...prev]);
  };

  const handleRunNow = async (jobId: string) => {
    setRunningJobId(jobId);
    try {
      await runJobNow(jobId);
      await loadAll();
      await loadRuns(jobId);
    } finally {
      setRunningJobId(null);
    }
  };

  const handleToggle = async (job: ScheduledJobRecord) => {
    const updated = await toggleJob(job.id, !job.enabled);
    setJobs((prev) => prev.map((j) => (j.id === job.id ? updated : j)));
  };

  const handleDelete = async (jobId: string) => {
    await deleteJob(jobId);
    setJobs((prev) => prev.filter((j) => j.id !== jobId));
    if (selectedJobId === jobId) {
      setSelectedJobId(null);
      setRuns([]);
    }
  };

  const handleReloadMcp = async () => {
    setReloadingMcp(true);
    try {
      const updated = await reloadMCPServers();
      setMcpServers(updated);
    } finally {
      setReloadingMcp(false);
    }
  };

  return (
    <div className="flex h-screen min-w-0 flex-1 flex-col overflow-y-auto bg-scira-bg px-6 py-6 dark:bg-scira-darkBg">
      <div className="mx-auto w-full max-w-4xl space-y-6">
        <div>
          <h1 className="text-xl font-medium tracking-tight text-scira-ink dark:text-white">
            定时巡检与自动化任务
          </h1>
          <p className="mt-1 text-xs text-scira-muted dark:text-stone-400">
            订阅顶刊 Epub 前沿监测或特定疾病循证速递，系统在后台定时自动拉取 PubMed 并生成结构化简报。
          </p>
        </div>

        {/* Create New Scheduled Job */}
        <form
          onSubmit={(e) => void handleCreate(e)}
          className="rounded-2xl border border-scira-border bg-white p-4 shadow-[0_1px_4px_rgba(0,0,0,0.03)] dark:border-scira-darkBorder dark:bg-scira-darkCard"
        >
          <div className="mb-3 text-xs font-medium text-scira-ink dark:text-stone-200">
            新建自动化巡检任务
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="任务名称，如：脓毒症休克顶刊周报"
              className="rounded-xl border border-scira-border bg-scira-bg px-3 py-2 text-xs text-scira-ink focus:outline-none dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-white"
            />
            <input
              value={topic}
              onChange={(e) => setTopic(e.target.value)}
              placeholder="监测主题（中英文均可），如：septic shock OR ARDS"
              className="rounded-xl border border-scira-border bg-scira-bg px-3 py-2 text-xs text-scira-ink focus:outline-none dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-white"
            />
          </div>
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <select
                value={jobType}
                onChange={(e) => setJobType(e.target.value as "epub_radar" | "topic_digest")}
                className="rounded-full border border-scira-border bg-scira-bg px-3 py-1.5 text-xs text-scira-ink dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-white"
              >
                <option value="epub_radar">顶刊 Epub 雷达（NEJM/Lancet/JAMA 等）</option>
                <option value="topic_digest">主题循证速递（混合检索 + 实时回填）</option>
              </select>
              <select
                value={intervalMinutes}
                onChange={(e) => setIntervalMinutes(Number(e.target.value))}
                className="rounded-full border border-scira-border bg-scira-bg px-3 py-1.5 text-xs text-scira-ink dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-white"
              >
                <option value={60}>每小时</option>
                <option value={360}>每 6 小时</option>
                <option value={1440}>每天一次</option>
                <option value={10080}>每周一次</option>
              </select>
            </div>
            <button
              type="submit"
              disabled={!name.trim() || !topic.trim()}
              className="inline-flex items-center gap-1.5 rounded-full bg-scira-espresso px-4 py-1.5 text-xs font-medium text-white transition hover:bg-scira-espressoHover disabled:opacity-40"
            >
              <Plus className="h-3.5 w-3.5" />
              创建任务
            </button>
          </div>
        </form>

        {/* Job List */}
        <div className="space-y-3">
          {jobs.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-scira-border p-8 text-center text-xs text-scira-muted dark:border-scira-darkBorder dark:text-stone-400">
              暂无定时巡检任务。可在上方创建一个顶刊 Epub 或疾病主题订阅任务。
            </div>
          ) : (
            jobs.map((job) => (
              <div
                key={job.id}
                className="rounded-2xl border border-scira-border bg-white p-4 shadow-[0_1px_3px_rgba(0,0,0,0.03)] dark:border-scira-darkBorder dark:bg-scira-darkCard"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium text-scira-ink dark:text-white">
                        {job.name}
                      </span>
                      <span className="rounded-full bg-scira-sidebar px-2 py-0.5 text-[10px] text-scira-muted dark:bg-white/10">
                        {job.job_type === "epub_radar" ? "顶刊 Epub" : "主题循证"}
                      </span>
                      <span className="inline-flex items-center gap-1 text-[11px] text-scira-muted">
                        <Clock className="h-3 w-3" />
                        每 {job.interval_minutes >= 1440 ? `${Math.round(job.interval_minutes / 1440)} 天` : `${job.interval_minutes} 分钟`}
                      </span>
                    </div>
                    <div className="mt-1 text-xs text-scira-muted dark:text-stone-400">
                      主题：{job.topic}
                      {job.last_run_at && ` · 上次运行：${new Date(job.last_run_at).toLocaleString()}`}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => void handleRunNow(job.id)}
                      disabled={runningJobId === job.id}
                      className="inline-flex items-center gap-1 rounded-full border border-scira-border bg-scira-bg px-3 py-1 text-xs font-medium text-scira-ink hover:bg-scira-sidebar disabled:opacity-50 dark:border-scira-darkBorder dark:bg-white/[0.06] dark:text-stone-200"
                    >
                      {runningJobId === job.id ? (
                        <Loader2 className="h-3 w-3 animate-spin" />
                      ) : (
                        <Play className="h-3 w-3" />
                      )}
                      立即执行
                    </button>
                    <button
                      onClick={() => void loadRuns(job.id)}
                      className="rounded-full border border-scira-border px-3 py-1 text-xs text-scira-muted hover:text-scira-ink dark:border-scira-darkBorder dark:text-stone-300"
                    >
                      查看简报
                    </button>
                    <label className="inline-flex cursor-pointer items-center gap-1 text-xs text-scira-muted">
                      <input
                        type="checkbox"
                        checked={job.enabled}
                        onChange={() => void handleToggle(job)}
                        className="accent-scira-espresso"
                      />
                      启用
                    </label>
                    <button
                      onClick={() => void handleDelete(job.id)}
                      className="rounded-lg p-1.5 text-scira-muted hover:bg-red-50 hover:text-red-600 dark:hover:bg-red-500/10"
                      title="删除任务"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>

                {selectedJobId === job.id && (
                  <div className="mt-3 space-y-2 border-t border-scira-border/70 pt-3 dark:border-scira-darkBorder">
                    {runs.length === 0 ? (
                      <div className="text-xs text-scira-muted">暂无历史执行简报，可点击「立即执行」。</div>
                    ) : (
                      runs.map((run) => (
                        <div
                          key={run.id}
                          className="rounded-xl border border-scira-border/70 bg-scira-bg p-3 text-xs dark:border-scira-darkBorder dark:bg-scira-darkBg"
                        >
                          <div className="mb-1 flex items-center justify-between text-[11px] text-scira-muted">
                            <span className="font-medium text-scira-ink dark:text-stone-200">
                              {run.summary}
                            </span>
                            <span>{new Date(run.finished_at).toLocaleString()}</span>
                          </div>
                          <pre className="whitespace-pre-wrap font-sans text-xs leading-relaxed text-scira-ink dark:text-stone-300">
                            {run.report_markdown}
                          </pre>
                        </div>
                      ))
                    )}
                  </div>
                )}
              </div>
            ))
          )}
        </div>

        {/* MCP Servers Bridge Status */}
        <div className="rounded-2xl border border-scira-border bg-white p-4 shadow-[0_1px_3px_rgba(0,0,0,0.03)] dark:border-scira-darkBorder dark:bg-scira-darkCard">
          <div className="mb-2 flex items-center justify-between">
            <span className="flex items-center gap-1.5 text-xs font-medium text-scira-ink dark:text-white">
              <Server className="h-3.5 w-3.5 text-scira-muted" />
              外部 MCP Server 桥接（`mcp.json` / `~/.medcore/mcp.json`）
            </span>
            <button
              onClick={() => void handleReloadMcp()}
              disabled={reloadingMcp}
              className="inline-flex items-center gap-1 rounded-full border border-scira-border px-2.5 py-1 text-[11px] text-scira-muted hover:text-scira-ink dark:border-scira-darkBorder dark:text-stone-300"
            >
              <RefreshCw className={`h-3 w-3 ${reloadingMcp ? "animate-spin" : ""}`} />
              重新扫描 MCP
            </button>
          </div>
          {mcpServers.length === 0 ? (
            <p className="text-xs text-scira-muted dark:text-stone-400">
              未检测到外部 `mcp.json` 配置。可复制项目根目录的 `mcp.example.json` 为 `mcp.json` 以挂载医院知识库或第三方 MCP 工具。
            </p>
          ) : (
            <div className="space-y-1.5">
              {mcpServers.map((srv) => (
                <div
                  key={srv.name}
                  className="flex items-center justify-between rounded-xl border border-scira-border/70 bg-scira-bg px-3 py-2 text-xs dark:border-scira-darkBorder dark:bg-scira-darkBg"
                >
                  <div>
                    <span className="font-medium text-scira-ink dark:text-white">{srv.name}</span>
                    <span className="ml-2 font-mono text-[11px] text-scira-muted">{srv.url || srv.transport}</span>
                  </div>
                  <span className="rounded-full bg-scira-sidebar px-2 py-0.5 text-[10px] text-scira-muted dark:bg-white/10">
                    {srv.status} · {srv.tool_count} tools
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
