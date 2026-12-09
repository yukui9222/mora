# MORA

**Multi-agent Orchestration & Retrieval Assistant**

多智能体协作的智能旅行服务助手，基于 **LangChain、LangGraph、FastAPI、React + Tailwind CSS、Redis、ChromaDB、Qdrant 与 SQLite** 构建。

项目以旅行服务为主要场景，支持**航班查询、新订机票与改签退票**、**酒店与租车预订**、**景点行程规划**及**政策问答**，并可对接 WooCommerce、联系表单与博客。主助手负责理解需求和分配任务，领域专家助手通过动态加载 Skill 与工具完成业务操作；预订、改签、取消等旅行写操作均经由对话内嵌式订单确认卡由用户二次确认后执行。

## 功能展示

<table>
  <tr>
    <td width="50%" align="center">
      <img src="./images/登录界面.png" alt="MORA 登录与体验账号切换" width="100%" /><br />
      <sub>账号登录 / 注册与一键体验旅客账号</sub>
    </td>
    <td width="50%" align="center">
      <img src="./images/我的行程.png" alt="MORA 我的行程实时数据看板" width="100%" /><br />
      <sub>「我的行程」实时数据看板（多用户严格隔离）</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="./images/功能演示.png" alt="MORA 航班实时查询演示" width="100%" /><br />
      <sub>多智能体航班实时查询与结构化 Markdown 渲染</sub>
    </td>
    <td width="50%" align="center">
      <img src="./images/审批示例.png" alt="MORA 内嵌式 HITL 订单确认卡" width="100%" /><br />
      <sub>对话内嵌式 HITL 迷你登机牌确认卡</sub>
    </td>
  </tr>
</table>

## 核心功能

- **多用户认证与数据隔离**：SQLite + `scrypt` 哈希与 `HttpOnly` Cookie 鉴权，内置体验账号；会话、长期记忆及机票/酒店/租车/景点 4 类订单按用户严格隔离。
- **现代 Web 工作台**：基于 React + TypeScript + Tailwind CSS，支持多会话管理、Markdown 渲染与「我的行程」实时数据看板。
- **多智能体与动态 Skill**：主助手按领域委派任务，领域 Agent 经 `prepare_skill` 按需加载业务流程，通过任务快照支持多轮复用与审批恢复。
- **完整航班与酒店闭环**：支持 8 城 56 条航线查询、新订出票（自动配座）、改签退票，以及按入住日期事务化扣减的酒店实时库存预订。
- **混合检索（RAG）**：FAQ 采用父子文档 + Dense / BM25 / RRF 融合检索；租车与景点经 Qdrant 召回后回查 SQLite 最新状态。
- **内嵌式 HITL 订单确认**：写操作执行前通过 LangGraph 中断，对话内嵌登机牌/酒店确认卡，用户确认后落库并实时同步「我的行程」。
- **分层记忆与多模型兼容**：Redis 保存会话检查点，ChromaDB 沉淀跨会话摘要与偏好；支持 OpenAI 及兼容模型接口，向量维度自动探测。

<details>
<summary>查看系统架构图</summary>

```mermaid
flowchart TD
    U["React Web 工作台 / CLI"] --> AUTH["FastAPI 认证 · 多会话 · 行程看板"]
    AUTH --> G["输入护栏检查与记忆召回"]
    G --> P["主助手：需求理解与任务编排"]
    P --> K["FAQ：Dense + BM25 + RRF"]
    P --> E["领域入口：保存委派参数"]
    E --> L["prepare_skill：选择、校验并加载流程"]
    L -->|失败或意图不明确| F["说明未执行操作 / 澄清需求"]
    L --> A["旅行领域助手（航班 / 酒店 / 租车 / 景点）"]
    L --> X["电商 / 表单 / 博客助手"]

    A --> R{"查询或写入"}
    R -->|酒店 / 航班查询| DB["SQLite"]
    R -->|租车 / 行程查询| Q["Qdrant 候选召回"]
    Q --> DB
    R -->|旅行写操作| H["对话内嵌式订单确认卡（HITL）"]
    H -->|批准| DB
    H -->|拒绝| A

    K --> S["生成与汇总回复"]
    DB --> S
    X --> API["外部 REST API"]
    API --> S
    S --> M["ChromaDB：摘要与偏好归档"]
    M --> C["Redis / Checkpointer：会话检查点"]
```

</details>

## 项目结构

```text
.
├── frontend/                # React + TypeScript + Tailwind 用户端工作台
├── web_app/                 # FastAPI 鉴权、多会话、行程 API 与静态托管
├── customer_support_chat/   # LangGraph 主工作流、专业助手、工具与 CLI
├── vectorizer/              # 文档切块与 Qdrant 索引构建
├── faq_documents/           # Markdown 政策与景点知识库
├── skills/                  # 各业务领域动态任务 Skill（含 flight-booking 等）
├── evaluation/              # 评测用例、单 Agent 基线与评测入口
├── scripts/                 # 演示日期平移、航班全网扩充与数据库迁移脚本
├── tests/                   # 100 项工作流、动态 Skill、检索与数据一致性测试
├── images/                  # 界面演示截图
├── .env.example             # 环境变量模板
├── docker-compose.yml       # Qdrant 与 Redis 服务
└── pyproject.toml           # Python 依赖
```

## 快速开始

### 1. 环境要求与安装依赖

- Python 3.12、Poetry、Node.js（用于构建前端）、Docker 与 Docker Compose（如需本地运行 Qdrant / Redis）。
- 支持 Tool Calling 和结构化输出的 OpenAI 兼容对话 API，以及兼容的 Embedding API。

<details>
<summary>展开安装与前端构建命令</summary>

```bash
git clone https://github.com/yukui9222/mora.git
cd mora
poetry env use python3.12
poetry install
cp .env.example .env

# 构建前端静态产物（构建后直接由 FastAPI 托管）
npm --prefix frontend install
npm --prefix frontend run build
```

</details>

### 2. 环境变量配置

复制 `.env.example` 为 `.env` 并填写模型、向量库与数据库配置。

<details>
<summary>展开 .env 配置示例</summary>

```dotenv
OPENAI_API_KEY=your_chat_api_key
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-4o-mini
GUARDRAIL_MODEL=
MAX_TOKENS=4096

# 留空时沿用对话 API 的密钥与地址
EMBEDDING_API_KEY=
EMBEDDING_BASE_URL=
EMBEDDING_MODEL=text-embedding-3-small
MEMORY_EMBEDDING_MODEL=text-embedding-3-small

QDRANT_URL=http://localhost:6333
QDRANT_KEY=
MEMORY_CHECKPOINT_BACKEND=redis
REDIS_URL=redis://localhost:6379/0
SQLITE_DB_PATH=./customer_support_chat/data/travel2.sqlite
CHROMA_MEMORY_PATH=./customer_support_chat/data/chroma_memory
```

</details>

### 3. 启动向量库并构建索引

<details>
<summary>展开 Qdrant / Redis 启动与向量化命令</summary>

```bash
# 如使用本地容器，先启动 Qdrant 与 Redis（使用云端 Qdrant 可跳过 qdrant）
docker compose up -d qdrant redis

# 构建 FAQ、租车与景点向量索引（自动适配向量维度）
poetry run python -m vectorizer.app.main
```

</details>

### 4. 启动 Web / CLI 服务

<details>
<summary>展开 Web 服务、前端热更新与 CLI 启动命令</summary>

```bash
# 生产/演示（单服务，托管已构建的 frontend/dist）
poetry run uvicorn web_app.app.main:app --host 127.0.0.1 --port 8012
```

访问 [http://127.0.0.1:8012](http://127.0.0.1:8012)。登录页支持注册账号，也内置了 3 个一键体验旅客账号（密码均为 `mora1234`）：
- **林知遥**（`lin@mora.travel` / 旅客号 `5102 899977`）
- **陈默**（`chen@mora.travel` / 旅客号 `1234 567890`）
- **苏婉清**（`su@mora.travel` / 旅客号 `9876 543210`）

```bash
# 开发前端热更新（自动代理 /api 到 8012）
npm --prefix frontend run dev

# 可选：启动命令行交互
poetry run python -m customer_support_chat.app.main
```

</details>

### 5. 实用脚本与可选配置

<details>
<summary>演示日期刷新、航班全网扩充与旧库迁移</summary>

```bash
# 将数据库演示日期平移到当天起
poetry run python scripts/update_business_dates.py --database customer_support_chat/data/travel2.sqlite --base-date "$(date +%F)"

# 为 8 大核心城市补全 56 条航线未来 14 天演示航班
poetry run python scripts/expand_demo_flights.py --start-date "$(date +%F)" --days 14

# 旧酒店数据库迁移（自动备份）
poetry run python scripts/migrate_hotel_bookings.py
```

</details>

<details>
<summary>外部业务接口与 LangSmith 可选配置</summary>

在根目录 `.env` 中按需添加：

```dotenv
WOOCOMMERCE_API_URL=https://your-store.example.com
WOOCOMMERCE_CONSUMER_KEY=your_consumer_key
WOOCOMMERCE_CONSUMER_SECRET=your_consumer_secret
BLOG_SEARCH_API_URL=https://your-store.example.com/wp-json/wp/v2/posts
FORM_SUBMISSION_API_URL=https://your-service.example.com/form

LANGCHAIN_TRACING_V2=true
LANGCHAIN_API_KEY=your_langsmith_api_key
LANGCHAIN_PROJECT=mora
```

</details>

## 测试与评测

<details>
<summary>展开单元测试与评测运行命令</summary>

```bash
# 运行全套 100 项单元测试
poetry run python -m unittest discover -s tests -v

# FAQ：BM25 / Dense / Hybrid RRF 检索对比
poetry run python -m evaluation rag

# 业务查询结果与 SQLite 动态状态的一致性
poetry run python -m evaluation dynamic

# 汇总端到端任务成功率、FAQ Recall@K 与动态状态一致率
poetry run python -m evaluation all --k 2 --repeats 3
```

报告输出到 `evaluation/reports/`，动态状态与端到端写操作使用临时数据库副本。

</details>
