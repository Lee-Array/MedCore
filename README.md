# MedCore — 面向医生的临床循证智能工作台

一套**高可维护、可扩展、零幻觉引用核验**的医学循证检索与临床问答全栈平台（Python FastAPI 后端 + Next.js React 工作台前端）。

## 已落地的 4 大核心医学模块

1. **循证文献问答 (`ChatWorkbench`)**：
   - 5 阶段高精度检索（中文医学词表/LLM 查询改写 → 分层 BM25/向量混合召回 → RRF + Rerank → 循证/时效/顶刊加权 → 强制 PMID 引用核验）；
   - 默认过滤**已撤稿论文**与**动物实验/兽医研究**；
   - 统一 SSE 流式协议，支持点击 `[1]` 角标展开**右侧证据抽屉**，查看结构化摘要、打分明细与 PubMed 原文；
   - 对话自动持久化，支持一键导出 Markdown 报告与 EndNote (`.ris`)。
2. **指南与文献库 (`LibraryView`)**：
   - 按循证等级（指南 / Meta / RCT / 队列）与关键词浏览本地库，支持在页面内直接按主题在线抓取 PubMed 扩展语料。
3. **期刊前沿 Epub 监测 (`EpubRadarView`)**：
   - 监测 NEJM / Lancet / JAMA / BMJ / Intensive Care Med / Crit Care Med 等顶刊 `Online First / Epub Ahead of Print`，支持一键同步。
4. **个人空间 (`BookmarksView`)**：
   - 收藏高价值文献并一键批量导出 EndNote / Zotero (`.ris`)。

## 一键启动（前后端联调）

```bash
cd /Users/lee/Desktop/工作/400_突飞猛进/430_项目代码/441_MedCore
chmod +x start.sh
./start.sh
```
- **临床工作台界面**：`http://127.0.0.1:3000`
- **后端 API / Swagger 文档**：`http://127.0.0.1:8000/docs`

### 分开手动启动
```bash
# 终端 1：启动后端 (Conda medcore 环境)
conda activate medcore
medcore serve --port 8000

# 终端 2：启动前端 (Next.js)
cd frontend && pnpm dev
```

## 开启完整 LLM + 向量 + 精排

```bash
cp .env.example .env
```
在 `.env` 中填入任意 OpenAI 兼容接口（DeepSeek / 通义千问 / 硅基流动 `BAAI/bge-m3` + `BAAI/bge-reranker-v2-m3` / 本地 Ollama），重启后端即可自动升级。

## 切换生产级 PostgreSQL (`pgvector`)

1. `docker compose up -d postgres`（自动执行 `migrations/001_init_pubmed.sql`）
2. `pip install -e ".[postgres]"`
3. `.env` 中设置 `MEDCORE_STORAGE_BACKEND=postgres` 及 `MEDCORE_POSTGRES_DSN`
