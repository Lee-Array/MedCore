# MedCore — 面向医生的临床循证科研智能工作台

一套**高可维护、可扩展、强循证核验**的医学文献检索与临床科研全栈平台（Python FastAPI 后端 + Next.js React 工作台前端）。

## 核心功能模块

1. **循证文献深度检索与问答 (`循证检索`)**
   - **5 阶段精准检索流水线**：医学查询理解（MeSH / 年份 / 循证等级硬过滤）→ 分层 BM25/向量混合召回 → RRF 融合 + Cross-Encoder 精排 → 循证医学加权（指南 > Meta > RCT > 队列 > 病例报告 + 时效 + 顶刊子刊）→ **强制 PMID 引用核验**。
   - **默认临床安全过滤**：自动屏蔽**已撤稿论文**与**动物实验/兽医研究**。
   - **多轮上下文与临床工具**：同一会话支持追问指代消解；提问中含血压/身高等指标自动调用确定性临床计算器（MAP、BMI 等）。
   - **3 视图科研面板 + 右侧证据抽屉**：支持切换「循证来源卡片 / 交互式 MeSH 关系图谱 / 循证与年份分布」，点击正文 `[1]` 角标在右侧查看完整摘要、打分明细及 PubMed 原文。
2. **指南与文献库 (`指南与文献库`)**
   - 按循证等级与关键词浏览本地库，支持在页面顶部直接输入英文检索式**在线抓取 PubMed 入库**。
3. **期刊前沿 Epub 雷达 (`期刊前沿 Epub`)**
   - 一键同步 NEJM / Lancet / JAMA / BMJ / Intensive Care Med / Crit Care Med 等顶刊 `Online First / Epub Ahead of Print`。
4. **个人收藏与导出 (`个人收藏`)**
   - 收藏高价值文献，一键批量导出 **EndNote / Zotero (`.ris`)** 或会话 **Markdown 报告**。
5. **ToC 多用户账号、个人记忆与管理 (`个人记忆 / 记忆与用户管理`)**
   - 邮箱注册/登录/登出，**会话历史、长期记忆、个人收藏按 `user_id` 严格隔离**；
   - 支持手动增删长期记忆，并在对话中自动沉淀医生科室与检索偏好；
   - **首个注册账号自动成为平台管理员 (`admin`)**，可在界面中管理所有注册用户。

---

## 环境要求

| 依赖 | 最低版本 | 说明 |
| :--- | :--- | :--- |
| **Python** | `3.12+` | 推荐使用 Conda 或 venv 管理环境 |
| **Node.js** | `20+` | 搭配 `pnpm`（推荐）或 `npm` |
| **Docker** | 可选 | 仅切换生产级 PostgreSQL (`pgvector`) 时需要；本地默认 SQLite 零依赖 |

---

## 本地安装步骤

### 1. 克隆项目
```bash
git clone https://github.com/Lee-Array/MedCore.git
cd MedCore
```

### 2. 安装后端依赖（Python 3.12+，支持 macOS / Linux / Windows）
```bash
# 方式 A：使用 Conda（macOS / Linux / Windows 通用，推荐）
conda create -n medcore python=3.12 -y
conda activate medcore
pip install -e ".[dev]"

# 方式 B：使用 Python 内置 venv
# macOS / Linux:
#   python3 -m venv .venv && source .venv/bin/activate
# Windows (PowerShell):
#   python -m venv .venv; .\.venv\Scripts\Activate.ps1
# Windows (CMD):
#   python -m venv .venv && .venv\Scripts\activate.bat
# 激活后执行:
#   pip install -e ".[dev]"
```

### 3. 安装前端依赖（Next.js）
```bash
cd frontend
pnpm install   # 若未安装 pnpm，可执行: npm install
cd ..
```

### 4. 配置环境变量（可选，不配也能跑）
```bash
# macOS / Linux / PowerShell:
cp .env.example .env
# Windows CMD:
# copy .env.example .env
```
- **零配置起步**：不填任何 Key 即可使用内置中文医学词表 + SQLite FTS5 + 循证加权 + 循证摘要直出模式。
- **开启 DeepSeek 深度中文循证综述**（在 `.env` 中填写）：
  ```env
  MEDCORE_LLM_BASE_URL=https://api.deepseek.com/v1
  MEDCORE_LLM_API_KEY=你的_DeepSeek_API_Key
  MEDCORE_LLM_MODEL=deepseek-chat
  ```
- **开启向量混合检索 + 交叉编码器精排**（可选，兼容硅基流动 / Ollama 等 OpenAI 格式接口）：
  - `MEDCORE_EMBEDDING_*`（推荐 `BAAI/bge-m3`）
  - `MEDCORE_RERANK_*`（推荐 `BAAI/bge-reranker-v2-m3`）
- **提升 PubMed 抓取速率**（可选）：在 [NCBI 官网](https://www.ncbi.nlm.nih.gov/account/) 免费申请后填入 `MEDCORE_NCBI_API_KEY`。

---

## 启动与访问

### 方式一：一键启动前后端
- **macOS / Linux**：
  ```bash
  conda activate medcore
  chmod +x start.sh
  ./start.sh
  ```
- **Windows**：
  - 双击根目录的 **`start.bat`**（或在终端执行 `.\start.bat`），会自动弹出前后端两个运行窗口。

### 方式二：分终端手动启动（macOS / Linux / Windows 通用）
```bash
# 终端 1：启动后端 FastAPI
conda activate medcore
medcore serve --port 8000

# 终端 2：启动前端 Next.js
cd frontend
pnpm dev   # 或 npm run dev
```

### 访问地址
- **临床工作台界面**：`http://localhost:3000`
- **后端 API / Swagger 调试文档**：`http://127.0.0.1:8000/docs`
- **健康检查与模型状态**：`http://127.0.0.1:8000/health`

---

## 首次使用与初始化数据

本地数据库首次启动为空（`data/medcore_pubmed.db` 会自动创建），可通过以下任一方式快速充实文献：

1. **在网页直接使用**：
   - 在首页保持 **`PubMed 实时`** 开启并点击任意快捷临床问题，系统会自动从 NCBI PubMed 实时拉取并沉淀到本地库；
   - 或在左侧 **`指南与文献库`** 顶部输入英文检索式一键抓取入库，或在 **`期刊前沿 Epub`** 点「立即同步最新 Epub」。
2. **通过命令行批量抓取**：
   ```bash
   medcore ingest "septic shock norepinephrine" -n 30 --mindate 2022/01/01
   medcore ingest "traumatic hemorrhagic shock tranexamic acid" -n 30 --mindate 2020/01/01
   medcore search "2022年后脓毒症休克去甲肾上腺素最新RCT" -k 5
   ```
3. **体验多用户登录与记忆**：
   - 点击左下角 **`Sign in`** → 切到 **`新用户注册`**，首个注册账号会自动成为管理员 (`admin`)。

---

## 测试与生产部署

### 运行自动化测试
```bash
# 后端单元测试与多用户隔离测试
pytest -v

# 前端 TypeScript 类型检查与生产构建
cd frontend && pnpm build
```

### 切换生产级 PostgreSQL (`pgvector`)
1. 启动数据库：`docker compose up -d postgres`（自动执行 `migrations/001_init_pubmed.sql`）。
2. 安装 PostgreSQL 驱动：`pip install -e ".[postgres]"`。
3. 在 `.env` 中设置：
   ```env
   MEDCORE_STORAGE_BACKEND=postgres
   MEDCORE_POSTGRES_DSN=postgresql://medcore:medcore@localhost:5432/medcore
   ```
