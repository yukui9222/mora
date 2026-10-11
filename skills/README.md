# 动态任务 Skill

Skill 只提供任务做法。现有 Agent、Python 工具、工具参数、LangGraph 路由和敏感操作审批继续由代码定义。修改 Markdown 不会注册工具或增加 Agent。

## 选择与加载

主助手使用固定职责和委派 Prompt，不读取 skill 目录、不注入 skill 摘要或正文。主助手继续通过 `ToHotelBookingAssistant` 等 tool call 委派；`enter_*` 入口返回对应 ToolMessage，并把本轮委派领域、参数和调用 ID 保存到 `skill_delegation`。所有领域入口都先进入共享的 `prepare_skill` 节点，再进入对应专业助手。

`prepare_skill` 按 `assistant` 筛选元信息，只向模型提供本领域 skill 的 `name` 和 `description`，以及当前用户请求、本轮委派参数、已有任务摘要和有限的近期上下文。选择模型使用已有配置的对话模型，通过 tool calling 返回结构化的 `load`、`reuse` 或 `clarify` 决定；不会执行业务工具，也不会把选择过程写入共享消息历史。没有关键词匹配或向量检索。

`load` 最多选择两个不同的 skill；程序校验名称存在且属于当前领域，再读取全部选中正文并保存快照，成功后才允许进入专业助手。无效选择、格式解析失败或文件加载失败会重试一次，仍失败则告知本次未执行操作并结束本轮。`clarify` 直接向用户询问任务意图，不进入业务执行。流程缺少日期等业务参数时，应加载相应 skill，由专业助手收集参数。`default` 不再自动兜底，避免未知意图被误当成酒店搜索或新建预订。

新任务会增加一次 skill 选择的模型调用；未完成任务收到新的用户补充时，模型判断复用原任务或加载新流程。同一轮同一委派的重复准备、业务工具循环和审批恢复直接复用快照，不重复选择。选择摘要也占上下文，因此只展示当前领域的目录。描述应明确任务适用场景与边界，例如“调整已有酒店预订的入住、退房日期或房间数，不用于新建预订”。

固定 Prompt 保留助手职责、身份与 ID 约束、工具使用边界、真实结果要求和审批要求。查询、预订、修改、取消等步骤保存在独立的 `SKILL.md` 中，避免每次把全部流程塞进 Prompt。Skill 内容通过 `{skill_context}` 注入临时系统消息，不追加到聊天历史。

例如查询北京到上海的航班：主助手固定 Prompt → `ToFlightBookingAssistant` → `enter_update_flight` → `prepare_skill` 选择并加载 `flight-search` → `update_flight` 从快照注入本次 Prompt → 航班助手调用 `search_flights` → 工具结果返回 `update_flight`，继续使用快照 → 完成后通过 `CompleteOrEscalate` 返回主助手汇总。主助手返回时仍使用固定 Prompt。

加载逻辑由图节点主动执行，专业助手不需要自行决定是否调用 `load_skill`。专业助手调用前还检查当前任务是否存在有效快照，避免直接调用、旧检查点或准备失败时绕过加载阶段。

## 新增或修改文件

默认读取项目根目录 `skills/*/SKILL.md`，路径不依赖启动目录。也可以设置 `SKILLS_DIR` 指向另一目录；相对配置路径按进程启动目录解析。进程启动后自动检查文件新增、修改和删除，无需为 Markdown 更新重启服务。

例如 `skills/hotel-cancellation/SKILL.md`：

```yaml
---
name: hotel-cancellation
description: 取消当前用户已有的酒店预订；不用于仅询问退订政策、修改日期或新建预订
assistant: book_hotel
---
```

紧接着写 Markdown 正文，描述查询预订、澄清取消对象、调用现有工具、等待审批以及解释实际执行结果的步骤。

| 字段 | 用途 |
| --- | --- |
| `name` | 全局唯一的 skill 名称 |
| `description` | 模型选择的主要依据，说明做什么、何时使用及与相邻流程的边界 |
| `assistant` | 已有助手的标识，见下表 |
| `keywords` / `exclude_keywords` | 兼容旧文件的可选列表，不参与选择 |
| `default` | 兼容旧文件的可选布尔值，不再自动选择默认流程 |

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

选中的正文、内容版本、本轮用户消息标识和委派调用 ID 保存到 LangGraph State 的 `skill_sessions`。同一轮工具循环、审批暂停和恢复使用已保存的版本。新的用户补充由选择模型判定 `reuse`，继续使用原快照；新任务或变更任务类型使用 `load`，即使选择的名称相同也重新读取文件。切换领域会结束前一领域的任务范围。助手调用 `CompleteOrEscalate`，或者在预订等任务的终结工具返回后结束回复时，会结束对应任务范围。主助手经过时不读写专业助手的 Skill 状态。

Web 审批确认后恢复原工具节点，将真实执行结果写回图状态，再继续专业助手的流程。酒店助手还校验本轮查询是否已取得工具结果；仅有历史搜索结果时，会要求模型重新调用相应读工具，无法取得最新数据时明确说明未完成。Skill 负责任务步骤，这项校验由运行代码保障。

文件更新对新任务和新会话生效，不会替换正在执行的任务正文。元信息格式错误的文件记录告警并跳过；选中正文为空、读取失败或元信息在选择期间改变时，加载失败并阻止业务执行。已保存的有效任务版本仍可使用，即使原文件已更新或删除。Skill 不会新增或修改工具，也不能使未经审批的写操作直接执行。

首次部署需要安装新增的 `PyYAML` 依赖（`poetry install`）。Docker 镜像已包含 `skills/` 目录。
