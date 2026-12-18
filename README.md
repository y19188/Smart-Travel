# Smart-Travel

**从北京坐高铁到成都，当晚能赶上演唱会吗？** Smart-Travel 把车次、票档和天气放进同一段对话。选好车次后，继续补充人数与预算，就能比较开销、安排后续行程。

[功能演示](#功能演示) · [本地运行](#本地运行) · [接口示例](#接口示例) · [测试](#测试)

![Smart-Travel 旅行助手首页](docs/home.png)

## 功能演示

**免配置体验**　下载仓库后用浏览器打开 [docs/demo.html](docs/demo.html)。切换车次、票档和人数，查看总价和到站后剩余的时间。离线页直接使用 [示例数据](sql/insert_may01_data.sql)，不连接模型或数据库。

**多轮对话示例**　启动完整服务后，在同一会话依次输入以下问题。下面按样例库演算，实际回复会随模型和数据变化。

> 2026 年 5 月 1 日从北京去成都，想看晚上 7 点的薛之谦演唱会。帮我比较高铁二等座，留出至少两小时转场。

| 车次 | 出发 → 到达 | 距开演 | 满足要求 |
| --- | --- | --- | --- |
| G351 | 06:30 → 14:45 | 4 小时 15 分 | 是 |
| G349 | 08:00 → 16:20 | 2 小时 40 分 | 是 |
| G89 | 10:15 → 18:30 | 30 分 | 否 |

> 选 G349，两个人坐看台 B 区。单程车票和演唱会门票加起来，3000 元够吗？

二等座每人 796 元，看台 B 区每人 580 元。两人合计 **2,752 元**，剩余 248 元，尚未计算市内交通和住宿。

> 再查一下成都的天气，安排第二天的户外活动。如果下雨，给一个室内备选。

## 请求如何执行

```mermaid
flowchart LR
  UI[旅行网页] <-->|SSE 流式回复| API[FastAPI]
  API --> P[对话与任务编排]
  P <--> M[(MySQL 会话与偏好)]
  P --> T[A2A 票务助手] --> X[MCP 票务工具]
  P --> W[A2A 天气助手] --> Y[MCP 天气工具]
  P --> R[A2A 行程助手] --> Z[MCP 行程工具]
  Z --> V[(Milvus 跟团线路)]
```

## 功能

- 在对话框里选择目的地、出发日期和人数，或直接输入旅行计划。
- 将复杂请求拆成独立查询，并行获取结果。需要前置结果的步骤按依赖顺序执行。
- 用 Markdown 表格展示票档、每日天气和租车报价，手机上可横向滑动宽表。
- 用 MySQL 保存近期对话与偏好，用 Milvus 检索跟团线路。

票务、租车和跟团游使用示例数据。预订只返回模拟结果，不会实际出票、扣款或占位。

## 本地运行

开发环境为 Python 3.12、MySQL 和 Milvus。请在项目根目录执行命令。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

仅首次创建配置时复制模板。将实际配置写入本机的 `.env`，不要提交该文件。

| 功能 | 配置 |
| --- | --- |
| 对话模型 | 设置 `SV_BASE_URL`、`SV_API_KEY` 和 `SV_MODEL_NAME`，选择支持工具调用的 OpenAI 兼容模型 |
| MySQL | 填写 `SV_MYSQL_HOST`、`SV_MYSQL_USER`、`SV_MYSQL_PASSWORD`，示例库名为 `travel_rag` |
| 天气 | 默认 `database` 使用样例天气。若切换到 `api`，填写和风天气的主机名、预报接口完整地址和密钥 |
| 旅游团 | 设置 Milvus 地址、端口和 `SV_EMBEDDING_URL`，接口需支持 `text-embedding-v3` 的 1024 维向量。向量服务可单独配置 `SV_EMBEDDING_API_KEY` |

### 准备数据

**仅在空白测试环境中执行建表脚本。** `sql/create_all_tables.sql` 会删除并重建整个 `travel_rag` 数据库。已有数据时请跳过这一步。

1. 在新的 MySQL 测试实例中依次执行 `sql/create_all_tables.sql` 和 `sql/insert_may01_data.sql`。样例车次使用 2026 年 5 月 1 日。
2. 启动 Milvus 后，执行 `python -m sql.init_tour_group_rag` 初始化跟团游线路。这一步会调用向量服务。

### 启动服务

在不同终端中激活同一虚拟环境，分别启动下列服务。先启动 MCP 工具，再启动 A2A 助手，最后启动网页。

| 工具 | MCP 服务 | A2A 助手 |
| --- | --- | --- |
| 票务 | `python -m mcp_server.mcp_ticket_server` | `python -m a2a_server.ticket_server` |
| 天气 | `python -m mcp_server.mcp_weather_server` | `python -m a2a_server.weather_server` |
| 行程 | `python -m mcp_server.mcp_trip_server` | `python -m a2a_server.trip_server` |

执行 `python api_server.py`，打开 [旅行首页](http://127.0.0.1:8080/) 或 [接口文档](http://127.0.0.1:8080/docs)。

## 接口示例

在服务启动后执行以下 PowerShell 命令。使用 UTF-8 发送中文问题。

```powershell
$body = @{ message = '查询 2026 年 5 月 1 日从北京到成都的高铁二等座' } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8080/api/chat -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($body))
```

网页使用同样的请求体调用 `POST /api/chat/stream`，逐段接收 `data: {"chunk":"…"}`，以 `data: [DONE]` 结束。可通过 `GET /api/agents` 查看助手信息。

## 测试

```powershell
python -m unittest discover -s tests
```

## 第三方组件

网页使用 Marked 解析 Markdown，并通过 DOMPurify 过滤生成的 HTML。组件和许可文件见 [static/vendor](static/vendor)。

