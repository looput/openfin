# OpenFin

开源的个人股票 AI 研究工作台：自选股行情、个股研究、每日速读、数据分类、知识库与对话式助手。数据来自公开接口，本地运行，自选、持仓、笔记与对话仅保存在当前浏览器。

![OpenFin 数据流与本地边界](docs/images/architecture.svg)

## 功能

- **我的个股**：A 股 / 港股 / 美股自选列表，分时、五日、日 K / 周 K / 月 K、成交量与均线，标注数据来源与获取时间
- **个股研究**：最新动态、财务报表、滚动估值分位、港股通持股、公司一页纸与观察清单
- **每日速读**：指数概览、市场宽度、趋势与财经快讯
- **数据分类**：股票、基金、理财、大盘、板块、债券、宏观、外汇、大宗商品、期货、财经资讯、公共工具、期权、ESG、微信公众号等公开数据，可逐项开关 Agent 调用权限；支持可选的本机 WeStock CLI 通道
- **OpenFin 助手**：对话式提问，Agent 按需调用本地工具取数并标注溯源；默认使用本地规则，可接入任意 OpenAI 兼容模型
- **知识库**：本地导入 PDF、Office 新格式、文本、ZIP 与图片（OCR），支持手动引用片段给助手解读
- **数据源治理**：按能力选择 provider 与调用优先级，支持探测排序、TTL 缓存与 SWR、并发合并、按源限流与熔断，并展示命中率、平均耗时与熔断状态

## 界面预览

以下截图来自本机运行的 OpenFin，分别展示自选行情与助手、K 线、个股研究、每日速读、数据分类、数据源与知识库：

| 我的个股 · 分时与助手 | 日 K · 均线 |
| :---: | :---: |
| ![我的个股](docs/images/openfin-home.png) | ![日 K 线](docs/images/openfin-kline.png) |

| 公司一页纸 · 估值分位与财务摘要 | 每日速读 · 市场综述 |
| :---: | :---: |
| ![公司一页纸](docs/images/openfin-dossier.png) | ![每日速读](docs/images/openfin-daily.png) |

| 数据分类 · 18 类公开数据 | 数据源 · 优先级与健康度 |
| :---: | :---: |
| ![数据分类](docs/images/openfin-catalog.png) | ![数据源](docs/images/openfin-sources.png) |

| 知识库 · 本地文档 | 主对话 · 本地 Agent |
| :---: | :---: |
| ![知识库](docs/images/openfin-knowledge.png) | ![主对话](docs/images/openfin-assistant.png) |

## 快速开始

需要 Python 3.11+ 与 Node.js 18+。

```bash
# 1. 安装 Python 依赖
pip install -r requirements.txt

# 2. 构建前端（产物输出到 backend/dist/）
cd frontend
npm ci
npm run build
cd ..

# 3. 启动服务（在项目根目录运行）
python -m backend.server
```

打开 http://127.0.0.1:8000 。

Windows 用户可直接双击 `start.bat`：首次运行时自动创建虚拟环境、安装依赖、构建前端并打开浏览器。

前端开发时可在 `frontend/` 下运行 `npm run dev`，`/api` 请求会代理到 `http://127.0.0.1:8000`。

## 模型环境变量（可选）

助手默认使用本地规则回答。接入 OpenAI 兼容的 Chat Completions 接口：

```bash
export OPENFIN_BASE_URL="https://your-provider.example/v1"
export OPENFIN_API_KEY="sk-..."
export OPENFIN_MODEL="your-model"
python -m backend.server
```

Windows PowerShell 可用 `$env:OPENFIN_BASE_URL="..."` 设置，或复制 `.env.example` 并在启动前设置环境变量。其他可选变量：`HOST`（默认 `127.0.0.1`）、`PORT`（默认 `8000`）。

启用模型后，问题、标的、周期、手动附加片段与公开工具结果会发送至所配置的模型服务；可在「本地工作区」设置中关闭模型调用。

## 安全提示

- 服务没有登录鉴权，仅面向本机使用，**请勿将 8000 端口直接暴露到公网**；远程访问请使用 SSH 隧道或 VPN（如 Tailscale）。
- 不要把真实 API Key 写入代码或提交到仓库；建议通过环境变量注入，并按服务商要求限制额度。
- WeStock 等本机 CLI 凭证由 CLI 自身管理，请勿在对话中粘贴密钥。
- 上传的文档仅在本机解析，文字内容保存在浏览器本地存储中，不上传至 OpenFin 服务。

## 数据来源

公开行情与研究数据来自腾讯证券、新浪财经、东方财富、巨潮资讯等公开接口，以及 AKShare 聚合的公开数据；可选 WeStock 通道需自行安装对应 CLI 并完成授权。所有数据均标注来源与时间，拉取失败时如实显示暂无数据或历史缓存，不生成模拟行情。

## 数据源治理

`backend/registry.py` 为每项能力维护 provider 降级链（capability × provider），借鉴 DSH Finance 的数据源设计：

- **顺序与策略**：默认顺序 → 探测报告 → 用户手动选择；手动选择保存在 `backend/.cache/provider-policy.json`，优先于探测结果，可在「数据源」页点选启停与上下调整优先级。
- **取数保护**：TTL 缓存与陈旧窗口（SWR）、同 key 并发请求合并、HTTP 源串行间隔、本机 AKShare/WeStock 并发闸门、失败短期缓存与连续失败熔断（默认 2 次失败冷却 60 秒）。
- **可观测与探测**：`GET /api/providers` 返回目录、健康与统计，`GET /api/provider-stats` 返回缓存命中率、平均耗时、分源成败与熔断列表；`POST /api/providers` 支持 `{"policy": {...}}` 保存策略或 `{"probe": true}` 探测全部源并写入 `backend/.cache/probe-report.json`（POST 需带 `X-OpenFin: 1`）。

## 目录结构

```
.
├── frontend/          # React + TypeScript 源码、index.html、Vite/TS 配置、public/
├── backend/           # Flask 服务与行情、研究、助手等 Python 模块
├── backend/dist/      # 前端构建产物（由 npm run build 生成）
├── docs/images/       # README 配图（架构图与界面截图）
├── tests/             # 后端单元测试 (test_openfin.py)
├── README.md
├── LICENSE
├── requirements.txt
├── start.bat
├── .gitignore
└── .env.example
```

## 测试

```bash
python -m unittest
```

## 免责声明

本软件仅供个人研究学习使用，不构成任何投资建议。公开行情可能延迟或存在误差，请以交易所、券商及官方披露数据为准；据此操作风险自负。

## License

[MIT](LICENSE) © 2026 maxing
