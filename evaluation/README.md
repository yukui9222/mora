# 自动化评测

本目录只保留三个项目级主指标：

1. `task_success_rate`：端到端用例的全部必要断言均通过；
2. `rag_recall@K`：FAQ 检索的相关父文档是否出现在 Top-K；
3. `dynamic_state_consistency`：业务工具返回的动态字段与 SQLite 是否一致（酒店/航班直接 SQL，租车/行程向量召回后回查）。

## 运行前提

- 已根据根目录 README 启动 Qdrant 并构建所有 collection；
- `.env` 中的对话模型和 Embedding API 可用；
- SQLite 源数据库存在。动态状态和端到端评测会复制数据库到临时目录，不会修改源文件。

## 命令

只比较 BM25、Dense 和 Hybrid RRF 的检索效果：

```bash
poetry run python -m evaluation rag
```

若远端 collection 尚未按当前父子 schema 重建，可不修改远端数据，直接构建一次性本地索引：

```bash
poetry run python -m evaluation rag --index-source temporary
```

默认输出 `Recall@1/2/5`，其中简历建议采用 `Recall@2`。`MRR` 和 `Hit@K` 只作为排错信息。

验证业务查询工具返回的 SQLite 当前状态：

```bash
poetry run python -m evaluation dynamic
```

运行完整 LangGraph 端到端用例（会调用对话模型和 Embedding API）：

```bash
poetry run python -m evaluation e2e --repeats 3
```

如果模型账户有 TPM 限制，可增加用例间隔；runner 对 429 也会自动指数退避：

```bash
poetry run python -m evaluation e2e --repeats 3 --case-delay 2
```

用同一批业务用例运行受控的单 Agent 基线：

```bash
poetry run python -m evaluation e2e --repeats 3 \
  --graph evaluation.baselines.single_agent:single_agent_graph \
  --output evaluation/reports/e2e-single-agent.json
```

该基线使用相同对话模型、业务工具、Qdrant/SQLite 检索链路和敏感工具中断，只移除主控 Agent 到领域 Agent 的委派。端到端标签只检查业务工具与最终结果，不把委派工具作为成功条件。

生成多 Agent 报告后，可以直接计算任务成功率的百分点提升：

```bash
poetry run python -m evaluation e2e --repeats 3 \
  --output evaluation/reports/e2e-multi-agent.json
poetry run python -m evaluation compare \
  evaluation/reports/e2e-single-agent.json \
  evaluation/reports/e2e-multi-agent.json \
  --output evaluation/reports/e2e-comparison.json
```

一次生成三个主指标：

```bash
poetry run python -m evaluation all --k 2 --repeats 3
```

也可以比较任意两个具有相同顶层指标的报告：

```bash
poetry run python -m evaluation compare \
  evaluation/reports/e2e-single-agent.json \
  evaluation/reports/e2e-multi-agent.json
```

## 数据标签

- `rag_recall.jsonl`：每条问题包含一个或多个 `gold` 选择器。选择器可以按 `parent_id`、`source`、`title` 和正文关键词定位相关父文档。
- `dynamic_state.jsonl`：先只修改临时 SQLite 的动态字段，再通过真实业务检索工具检查返回值；酒店/航班可用 `tool_args` 指定结构化查询参数。
- `e2e_tasks.jsonl`：先用 `setup` 的 `where/set` 更新记录或 `insert` 新增预订以固定临时数据库初态，再用 `required_tools`、回复关键词、interrupt 次数和最终数据库字段共同判断任务是否成功。

评测集中的 `_seed` 标签表示仓库自带的起始用例。正式写入简历前，应扩写问题表达并人工复核标签，不要把对同一模板的简单改写当成独立样本。
