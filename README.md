# OpenFin

开源的个人股票 AI 研究工作台：自选股行情、个股研究、每日速读、数据分类与对话式助手，数据来自公开接口，本地运行、数据不出本机。

![License](https://img.shields.io/badge/license-MIT-green)

## 功能

- **我的个股**：自选股列表（A股/港股/美股），分时/五日/日K/周K/月K，成交量与均线，数据来源与获取时间标注
- **个股研究**：最新动态、财务报表、滚动估值分位、港股通持股、公司一页纸、观察清单、笔记
- **每日速读**：指数概览、市场宽度、财经快讯等栏目
- **数据分类**：股票/基金/理财/大盘/板块/债券/宏观/外汇/大宗/期货/资讯/工具/期权/ESG 等 18 类公开数据，可逐项开关 Agent 调用权限
- **OpenFin 助手**：对话提问，Agent 按需调用本地工具取数并标注溯源；可接入任意 OpenAI 兼容模型接口
- **页面获取**：内置浏览器打开东方财富/同花顺/巨潮/雪球等网站，页内搜索、点击、滚动，提取正文/表格行/链接/截图（页面级数据获取，带 SSRF 防护；需本机 Chrome + Playwright）
- **知识库**：导入 PDF/Word/Excel/PPT/图片（OCR）等文档，本地检索
- 自选、持仓、文档与对话仅保存在当前浏览器

## 快速开始

需要 Python 3.11+ 与 Node.js 18+。

```bash
# 1. 在项目根目录安装 Python 依赖
pip install -r requirements.txt

# 2. 构建前端（产物输出到 frontend/dist/）
cd frontend
npm ci
npm run build
cd ..

# 3. 在项目根目录启动
python -m backend.server
```

打开 http://127.0.0.1:8000 。

Windows 用户可直接双击 `start.bat`（首次自动建虚拟环境、装依赖并打开浏览器；前端需先按上面第 2 步构建一次，产物在 `frontend/dist/`）。

## 配置（可选）

助手默认使用本地规则回答。接入大模型（任意 OpenAI 兼容接口）：

```bash
export OPENFIN_BASE_URL="https://your-provider.example/v1"
export OPENFIN_API_KEY="sk-..."
export OPENFIN_MODEL="your-model"
python -m backend.server
```

其他环境变量：`HOST`（默认 `127.0.0.1`）、`PORT`（默认 `8000`）。

> 安全提示：OpenFin 没有登录鉴权，请勿把端口直接暴露到公网。远程访问请走 SSH 隧道或 VPN（如 Tailscale）。

## 数据来源

行情与研究数据来自腾讯证券、新浪财经、东方财富、巨潮资讯等公开接口，以及 AKShare 聚合的公开数据；可选 WeStock 通道需本机自行安装对应 CLI 并完成授权。所有数据标注来源与时间，拉不到时如实显示暂无数据，不生成模拟行情。

## 目录结构

- `frontend/`：React + TypeScript 源码、Vite 配置、静态资源，构建产物输出到 `frontend/dist/`
- `backend/`：Flask 服务与行情、研究、助手等 Python 模块
- `tests/`：后端单元测试

## 开发

```bash
# 前端开发服务器
cd frontend
npm run dev

# 后端测试（在项目根目录运行）
python -m unittest
```

技术栈：React + TypeScript + Vite（前端），Flask（后端）。

## 免责声明

仅供个人研究学习，不构成投资建议。公开行情可能延迟，请以交易所与券商数据为准。

## License

[MIT](LICENSE)
