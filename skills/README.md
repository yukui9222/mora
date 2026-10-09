# 动态任务 Skill

Skill 只提供任务做法。现有 Agent、Python 工具、工具参数、LangGraph 路由和敏感操作审批继续由代码定义。修改 Markdown 不会注册工具或增加 Agent。

## 使用与匹配

主助手使用固定职责和委派 Prompt，不读取 skill 目录、不注入 skill 摘要或正文。图路由进入专业助手后，专业助手调用模型前，运行层按 `assistant` 筛选 skill，再用当前用户消息匹配 `keywords`；英文按单词边界匹配，中文按片段匹配。`exclude_keywords` 用于避免把“取消预订”“预订状态”误判成新建预订。按命中数量排序，最多加载两个相关流程正文。没有命中且没有进行中的任务时，使用该助手的 `default` 流程。

这是关键词规则匹配，不额外调用模型，也不使用向量数据库。可以给现有 skill 增补同义词来覆盖更多表达。专业助手在用户仅提供日期、邮箱等补充信息时，还会参考本轮主助手委派的参数。完整正文仅注入当前专业助手选中的流程。

固定 Prompt 保留助手职责、身份与 ID 约束、工具使用边界、真实结果要求和审批要求。查询、预订、修改、取消等步骤保存在独立的 `SKILL.md` 中，避免每次把全部流程塞进 Prompt。Skill 内容通过 `{skill_context}` 注入临时系统消息，不追加到聊天历史。

例如查询北京到上海的航班：主助手固定 Prompt → `ToFlightBookingAssistant` → `enter_update_flight` → `update_flight` 匹配并加载 `flight-search` → 将正文注入航班助手本次 Prompt → 航班助手调用 `search_flights` → 完成后通过 `CompleteOrEscalate` 返回主助手汇总。主助手返回时仍使用固定 Prompt。

## 新增或修改文件

默认读取项目根目录 `skills/*/SKILL.md`，路径不依赖启动目录。也可以设置 `SKILLS_DIR` 指向另一目录；相对配置路径按进程启动目录解析。进程启动后自动检查文件新增、修改和删除，无需为 Markdown 更新重启服务。

例如 `skills/hotel-cancellation/SKILL.md`：

```yaml
---
name: hotel-cancellation
description: 取消当前用户的酒店预订
assistant: book_hotel
keywords: [cancel, cancellation, 取消, 退订]
---
```

紧接着写 Markdown 正文，描述查询预订、澄清取消对象、调用现有工具、等待审批以及解释实际执行结果的步骤。

| 字段 | 用途 |
| --- | --- |
| `name` | 全局唯一的 skill 名称 |
| `description` | 简短的适用场景说明 |
| `assistant` | 已有助手的标识，见下表 |
| `keywords` | 中英文匹配词列表，可为空 |
| `exclude_keywords` | 可选，命中任一词时不选择该流程 |
| `default` | 可选布尔值，未匹配到流程时使用；每个助手建议只有一个 |

| 助手 | `assistant` |
| --- | --- |
| 酒店 | `book_hotel` |
| 航班 | `update_flight` |
| 租车 | `book_car_rental` |
| 行程 | `book_excursion` |
| 电商 | `woocommerce` |
| 表单 | `form_submission` |
| 博客 | `blog_search` |

## 多轮、更新与审批

选中的正文及其内容版本保存到 LangGraph State 的 `skill_sessions`。同一轮工具循环、审批暂停和恢复使用已保存的版本。专业任务收集补充信息时继续复用原流程；匹配到不同流程或切换业务领域时重新选择。助手调用 `CompleteOrEscalate`，或者在预订等任务的终结工具返回后结束回复时，会结束对应任务范围。主助手经过时不读写专业助手的 Skill 状态。

Web 审批确认后恢复原工具节点，将真实执行结果写回图状态，再继续专业助手的流程。酒店助手还校验本轮查询是否已取得工具结果；仅有历史搜索结果时，会要求模型重新调用相应读工具，无法取得最新数据时明确说明未完成。Skill 负责任务步骤，这项校验由运行代码保障。

文件更新对新任务和新会话生效，不会替换正在执行的任务正文。元信息格式错误或正文为空的文件会记录告警并跳过；已经保存的有效任务版本仍可使用。Skill 不会新增或修改工具，也不能使未经审批的写操作直接执行。

首次部署需要安装新增的 `PyYAML` 依赖（`poetry install`）。Docker 镜像已包含 `skills/` 目录。
