# OpenFin

开源的个人股票 AI 研究工作台：自选股行情、个股研究、每日速读、数据分类、知识库与对话式助手。数据来自公开接口，本地运行，自选、持仓、笔记与对话仅保存在当前浏览器。

## 功能

- **我的个股**：A 股 / 港股 / 美股自选列表，分时、五日、日 K / 周 K / 月 K、成交量与均线，标注数据来源与获取时间
- **个股研究**：最新动态、财务报表、滚动估值分位、港股通持股、公司一页纸与观察清单
- **每日速读**：指数概览、市场宽度、趋势与财经快讯
- **数据分类**：股票、基金、理财、大盘、板块、债券、宏观、外汇、大宗商品、期货、财经资讯、公共工具、期权、ESG、微信公众号等公开数据，可逐项开关 Agent 调用权限；支持可选的本机 WeStock CLI 通道
- **OpenFin 助手**：对话式提问，Agent 按需调用本地工具取数并标注溯源；默认使用本地规则，可接入任意 OpenAI 兼容模型
- **知识库**：本地导入 PDF、Office 新格式、文本、ZIP 与图片（OCR），支持手动引用片段给助手解读

## 快速开始

需要 Python 3.11.5+（AKShare 依赖的最低版本）与 Node.js 18+。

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

也可以直接用启动脚本完成上面三步：

- Windows：双击 `start.bat`（自动创建虚拟环境、安装依赖、构建前端并打开浏览器）。
- macOS / Linux：`./start.sh`（同上，首次运行需要几分钟）。
- 脚本用 `.venv/.deps-installed` 记录依赖是否装过；修改 `requirements.txt` 后删除该文件重新运行即可。

若忘记构建前端，服务仍会启动，首页会提示需要执行的命令，终端也会打印同样提示。

前端开发时可在 `frontend/` 下运行 `npm run dev`，`/api` 请求会代理到 `http://127.0.0.1:8000`。

## 模型环境变量（可选）

助手默认使用本地规则回答。接入 OpenAI 兼容的 Chat Completions 接口：

```bash
export OPENFIN_BASE_URL="https://your-provider.example/v1"
export OPENFIN_API_KEY="sk-..."
export OPENFIN_MODEL="your-model"
python -m backend.server
```

Windows PowerShell 可用 `$env:OPENFIN_BASE_URL="..."` 设置。也可以复制 `.env.example` 为 `.env`，服务启动时会自动读取；已存在的环境变量优先，留空的项视为未设置。其他可选变量：`HOST`（默认 `127.0.0.1`）、`PORT`（默认 `8000`）。

启用模型后，问题、标的、周期、手动附加片段与公开工具结果会发送至所配置的模型服务；可在「本地工作区」设置中关闭模型调用。

## 安全提示

- 服务没有登录鉴权，仅面向本机使用，**请勿将 8000 端口直接暴露到公网**；远程访问请使用 SSH 隧道或 VPN（如 Tailscale）。
- 不要把真实 API Key 写入代码或提交到仓库；建议通过环境变量注入，并按服务商要求限制额度。
- WeStock 等本机 CLI 凭证由 CLI 自身管理，请勿在对话中粘贴密钥。
- 上传的文档只发送给本机运行的 OpenFin 服务解析，不转发外部接口；解析出的文字保存在浏览器本地存储中。

## 数据来源

公开行情与研究数据来自腾讯证券、新浪财经、东方财富、巨潮资讯等公开接口，以及 AKShare 聚合的公开数据；可选 WeStock 通道需自行安装对应 CLI 并完成授权。所有数据均标注来源与时间，拉取失败时如实显示暂无数据或历史缓存，不生成模拟行情。

## 目录结构

```
.
├── frontend/          # React + TypeScript 源码、index.html、Vite/TS 配置、public/
├── backend/           # Flask 服务与行情、研究、助手等 Python 模块
├── tests/             # 后端单元测试 (test_openfin.py)
├── README.md
├── LICENSE
├── requirements.txt
├── start.bat          # Windows 一键启动
├── start.sh           # macOS / Linux 一键启动
├── .gitignore
└── .env.example
```

## 测试

```bash
python -m unittest discover -s tests
```

## 常见问题

- **首页提示「前端尚未构建」**：在 `frontend/` 下执行 `npm ci && npm run build`，产物会写入 `backend/dist/`，刷新即可。
- **`pip install -r requirements.txt` 报找不到 akshare**：Python 版本低于 3.11.5，升级解释器后重试。
- **端口被占用**：先停止占用 8000 的进程，或用 `PORT=8001 python -m backend.server` 换一个端口。
- **某类数据一直「暂无数据」**：多为上游公开接口限流或改版，页面与助手都会如实标注暂不可用或历史缓存，不会填充模拟数据；可稍后点击刷新重试，或查看运行服务的终端日志定位原因。
- **`npm ci` 下载缓慢**：仓库内的 `package-lock.json` 指向 npm 官方源，如需镜像可临时用 `npm ci --registry=<镜像地址>`。

## 免责声明

本软件仅供个人研究学习使用，不构成任何投资建议。公开行情可能延迟或存在误差，请以交易所、券商及官方披露数据为准；据此操作风险自负。

## License

[MIT](LICENSE) © 2026 maxing
