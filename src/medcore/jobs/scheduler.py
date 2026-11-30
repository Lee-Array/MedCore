from __future__ import annotations

import asyncio
import datetime as dt

from medcore.db.workspace_store import JobRunRecord, ScheduledJobRecord, WorkspaceStore
from medcore.retrieval.service import RetrievalService

TOP_EPUB_JOURNALS_QUERY = (
    '("N Engl J Med"[Journal] OR "Lancet"[Journal] OR "JAMA"[Journal] OR "BMJ"[Journal] '
    'OR "Intensive Care Med"[Journal] OR "Crit Care Med"[Journal] '
    'OR "Am J Respir Crit Care Med"[Journal] OR "Circulation"[Journal] '
    'OR "Ann Emerg Med"[Journal]) AND pubstatusaheadofprint'
)


class JobScheduler:
    """
    Lightweight async scheduler for MedCore recurring medical monitoring jobs:
      - epub_radar:   periodically fetch Online First / Epub Ahead of Print papers for a topic
      - topic_digest: periodically run precision EBM retrieval and generate a structured brief
    Works out-of-the-box in local SQLite mode without requiring external brokers.
    """

    def __init__(
        self,
        workspace: WorkspaceStore,
        retrieval: RetrievalService,
        poll_interval_seconds: int = 60,
    ) -> None:
        self._workspace = workspace
        self._retrieval = retrieval
        self._poll_interval = max(10, poll_interval_seconds)
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()

    def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._loop(), name="medcore-job-scheduler")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                due_jobs = self._workspace.list_due_jobs()
                for job in due_jobs:
                    if self._stop_event.is_set():
                        break
                    await self.execute_job(job)
            except Exception:
                # Never crash background scheduler loop
                pass

            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=self._poll_interval)
            except asyncio.TimeoutError:
                continue

    async def run_job_now(self, job_id: str, user_id: str) -> JobRunRecord | None:
        job = self._workspace.get_job(job_id=job_id, user_id=user_id)
        if job is None:
            return None
        return await self.execute_job(job)

    async def execute_job(self, job: ScheduledJobRecord) -> JobRunRecord:
        started_at = dt.datetime.now(dt.timezone.utc).isoformat()
        try:
            if job.job_type == "topic_digest":
                summary, report_md, count = await self._run_topic_digest(job.topic)
            else:
                summary, report_md, count = await self._run_epub_radar(job.topic)
            return self._workspace.record_job_run(
                job_id=job.id,
                user_id=job.user_id,
                status="ok",
                summary=summary,
                report_markdown=report_md,
                item_count=count,
                started_at=started_at,
                interval_minutes=job.interval_minutes,
            )
        except Exception as exc:
            err_msg = f"任务执行异常：{type(exc).__name__}: {exc}"
            return self._workspace.record_job_run(
                job_id=job.id,
                user_id=job.user_id,
                status="error",
                summary=err_msg,
                report_markdown=f"### 执行失败\n\n{err_msg}",
                item_count=0,
                started_at=started_at,
                interval_minutes=job.interval_minutes,
            )

    async def _run_epub_radar(self, topic: str) -> tuple[str, str, int]:
        term = TOP_EPUB_JOURNALS_QUERY
        if topic.strip():
            term = f"({TOP_EPUB_JOURNALS_QUERY}) AND ({topic.strip()})"
        articles = await self._retrieval.ingest_by_query(term=term, retmax=12)
        if not articles:
            return (
                f"顶刊 Epub 巡检完成：「{topic or '全科顶刊'}」暂无新入库文献",
                f"### 顶刊 Epub 巡检简报（{topic or '全科顶刊'}）\n\n本次未检索到新的 Online First 文献。",
                0,
            )

        lines = [f"### 顶刊 Epub 巡检简报：{topic or '全科顶刊'}（共 {len(articles)} 篇）\n"]
        for idx, art in enumerate(articles[:10], start=1):
            lines.append(
                f"{idx}. **{art.title}**  \n"
                f"   *{art.journal_iso or art.journal}* · {art.pub_year or '-'} · `{art.evidence_level.value}` · "
                f"[PMID: {art.pmid}]({art.raw_url})"
            )
        summary = f"同步到 {len(articles)} 篇顶刊 Epub 前沿文献（主题：{topic or '全科'}）"
        return summary, "\n".join(lines), len(articles)

    async def _run_topic_digest(self, topic: str) -> tuple[str, str, int]:
        res = await self._retrieval.search(query=topic, top_k=6, live_backfill=True)
        if not res.hits:
            return (
                f"主题循证巡检完成：「{topic}」暂未命中核心文献",
                f"### 主题循证简报：{topic}\n\n当前条件下未命中核心人类临床文献。",
                0,
            )

        lines = [f"### 主题循证简报：{topic}（命中 {len(res.hits)} 篇核心文献）\n"]
        for h in res.hits:
            art = h.article
            lines.append(
                f"- **[{h.citation_id}] {art.title}**  \n"
                f"  *{art.journal_iso or art.journal}* · {art.pub_year or '-'} · `{art.evidence_level.value}` · "
                f"[PMID: {art.pmid}]({art.raw_url})"
            )
        summary = f"主题「{topic}」巡检命中 {len(res.hits)} 篇循证文献（实时回填 {res.live_backfill_count} 篇）"
        return summary, "\n".join(lines), len(res.hits)
