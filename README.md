# AutoPostBlog

基于 **LangGraph** 的后端冷启动自动化 Agent：解析 API 文档、交互配置目标，自动注册/登录并为账号完成资料完善、商铺创建、内容发布等业务链路。

## 流程概览

```
人机配置(账号数 / 关注点)
  → 解析 Swagger → 接口 summary 索引(可缓存)
  → 注册 / 登录
  → Master 规划 → Branch 规划 → ReAct 执行(call_api)
  → 保存进度，处理下一账号
```

- **HITL**：关键节点 `interrupt`，可暂停续跑
- **Planner–Executor**：目标拆解与 Tool Calling 落地解耦
- **批处理**：单账号失败可跳过，继续处理批次

## 环境要求

- Python ≥ 3.13
- [uv](https://github.com/astral-sh/uv)
- 可访问的 OpenAI 兼容 LLM（如 DeepSeek）
- 目标后端服务已启动，并能提供 Swagger/OpenAPI JSON

## 快速开始

```bash
# 1. 安装依赖
uv sync

# 2. 配置环境变量
cp .env.example .env
# 编辑 .env：填入 API Key、SQL_PATH、API 文档路径等

# 3. 放置 API 文档
# 默认路径：resources/api-docs.json
# 或在 .env 中设置 API_DOC_PATH

# 4. 启动
uv run coldinit
# 或：uv run python -m agent
```

运行后按提示输入：生成/处理账号数量、冷启动关注功能。

## 主要环境变量

| 变量 | 说明 |
|------|------|
| `DEEPSEEK_API_KEY` | LLM API Key |
| `DEEPSEEK_BASE_URL` | 兼容接口 Base URL |
| `DEEPSEEK_MODEL` | 模型名 |
| `SQL_PATH` | SQLite 路径（如 `resources/accounts.db`，不存在会自动创建） |
| `API_DOC_PATH` | Swagger JSON 路径，默认 `resources/api-docs.json` |
| `SMS_CODE` | 验证码兜底，默认 `000000` |

可选：`EXECUTOR_MAX_ROUNDS`、`EXECUTOR_FORCE_DONE_AFTER`、`MATCH_BATCH_SIZE` 等，见 `config/config.py`。

## 目录结构（简）

```
agent/          # LangGraph 图、CLI、规划与执行
config/         # 配置与数据库初始化
util/           # API 文档解析、调用、账号与索引存储
resources/      # 本地文档与缓存（默认 gitignore，需自行放入 api-docs.json）
```

## 说明

本项目面向「新业务系统缺存量数据」的冷启动场景，通过文档驱动调用真实 HTTP API，而非模拟数据写入。请确保目标服务可访问，且不要将 `.env`、密钥或本地数据库提交到仓库。
