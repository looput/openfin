import { useEffect, useState, type PointerEvent } from 'react'
import { createRoot } from 'react-dom/client'
import {
  BookOpenText,
  CandlestickChart,
  ChartSpline,
  ChevronRight,
  CircleUserRound,
  Copy,
  Database,
  Globe,
  Lightbulb,
  List,
  Menu,
  MessageCircle,
  MessageSquareText,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
  Sparkles,
  SquarePen,
  Trash2,
} from 'lucide-react'
import Agent from './agent'
import { Catalog, Library } from './pages'
import Daily from './daily'
import PageFetch from './pagefetch'
import { Logo, Modal, pages, patchView, periods, ticker, useStored } from './shared'
import { SearchModal, StockPanel, Watch } from './stock'
import { Context, copy, useApp, useController } from './workspace'
import './style.css'
import './layout.css'
import './daily.css'

const navIcons = {
  daily: Lightbulb,
  stock: CandlestickChart,
  chat: MessageSquareText,
  catalog: Database,
  library: BookOpenText,
  pagefetch: Globe,
}
function Sidebar() {
  const a = useApp(),
    compact = a.left && !a.mobile
  const nav = (key: keyof typeof navIcons) => {
    const Icon = navIcons[key]
    return (
      <button
        key={key}
        title={pages[key]}
        className={a.w.page === key ? 'active' : ''}
        onClick={() => a.navigate(key)}
      >
        <Icon size={17} />
        <span>{pages[key]}</span>
      </button>
    )
  }
  return (
    <aside className="sidebar">
      <div className="brand">
        <button title="我的个股" onClick={() => (compact ? a.collapse(false) : a.navigate('stock'))}>
          <Logo />
          <strong>OpenFin</strong>
        </button>
        <button title="收起侧栏" onClick={() => (a.mobile ? a.drawer('') : a.collapse(true))}>
          <PanelLeftClose size={17} />
        </button>
      </div>
      <small>看市场</small>
      {nav('daily')}
      {nav('stock')}
      <small>问 OpenFin</small>
      {nav('chat')}
      {nav('catalog')}
      {nav('library')}
      {nav('pagefetch')}
      <div className="history-head">
        <small>历史对话</small>
        <button title="新建对话" onClick={() => a.start()}>
          <SquarePen size={15} />
        </button>
      </div>
      <div className="recents">
        {a.sessions.map((s) => (
          <button key={s.id} onClick={() => a.start(s.id)} title={s.messages[0]?.question}>
            <MessageCircle size={14} />
            <span>{s.messages[0]?.question}</span>
          </button>
        ))}
      </div>
      <div className="sidebar-bottom">
        <button title="本地工作区设置" onClick={() => a.show('settings')}>
          <span className="avatar">
            <CircleUserRound size={19} />
          </span>
          <span>本地工作区</span>
          <Settings size={16} />
        </button>
      </div>
      {compact && (
        <button title="展开侧栏" onClick={() => a.collapse(false)}>
          <PanelLeftOpen size={16} />
        </button>
      )}
    </aside>
  )
}
function Modals() {
  const a = useApp(),
    { modal, close, w } = a
  const [query, search] = useState('')
  if (!modal) return null
  if (modal === 'search' || modal === 'add') return <SearchModal />
  if (modal === 'settings')
    return (
      <Modal title="本地工作区" close={close}>
        <h3>Agent 与隐私</h3>
        <p>
          默认使用本地工具规划和计算。只传递当前标的、周期、问题、数据开关和手动附加的文字，不会抓取整个页面、持仓、历史对话或知识库。
        </p>
        <div className="row permission">
          <span>使用模型 · {a.available || '未配置'}</span>
          <input
            aria-label="使用模型"
            type="checkbox"
            disabled={!a.available}
            checked={!!a.model}
            onChange={(e) => a.enable(e.target.checked)}
          />
        </div>
        <p className="muted">
          启用后会将问题、标的、周期、附加片段与公开工具结果发送至配置的模型服务。服务端通过
          OPENFIN_BASE_URL、OPENFIN_MODEL 和可选 OPENFIN_API_KEY 连接兼容 Chat Completions 的接口。
        </p>
        <h3>腾讯自选股 · WeStock</h3>
        <p>
          {a.providers
            ? a.providers.westock
              ? '已检测到 CLI，授权待检查。'
              : '未检测到本机 CLI。'
            : '服务状态未知。'}
          在股票数据库的 WeStock 标签页查看授权步骤。Agent 仅在明确点名 WeStock
          且允许股票查询时调用，不向外部模型转发结果。
        </p>
        <button className="outline" onClick={() => a.navigate('catalog')}>
          <Database size={15} />
          管理数据分类
        </button>
        <h3>关于 OpenFin</h3>
        <p>
          仅供个人研究。公开行情可能延迟，点击刷新获取最新快照。数据异常时标记历史缓存，不生成模拟行情。自选、持仓、文档和对话仅存于当前浏览器。
        </p>
      </Modal>
    )
  if (modal === 'history')
    return (
      <Modal title="历史对话" close={close}>
        {!a.sessions.length && <p className="muted">暂无历史对话</p>}
        {a.sessions.map((s) => (
          <button className="history-row" key={s.id} onClick={() => a.start(s.id)}>
            {s.messages[0]?.question}
            <ChevronRight size={15} />
          </button>
        ))}
      </Modal>
    )
  if (modal === 'excerpt')
    return (
      <Modal title="引用知识库" close={close}>
        <input
          className="field"
          placeholder="筛选标题或正文，引用匹配段落"
          value={query}
          onChange={(e) => search(e.target.value)}
        />
        <p className="muted">选择一篇资料，最多附加匹配处附近 3000 字，发送前可移除。</p>
        {a.docs
          .filter((d) => (d.text + d.title).includes(query))
          .map((d) => (
            <button
              className="history-row"
              key={d.id}
              onClick={() => {
                a.attach(d.text.slice(Math.max(0, d.text.indexOf(query) - 500)).slice(0, 3000))
                close()
              }}
            >
              {d.title}
              <ChevronRight size={15} />
            </button>
          ))}
        <button className="link" onClick={() => a.navigate('library')}>
          前往知识库管理资料
        </button>
      </Modal>
    )
  if (modal === 'holding') {
    const pos = a.positions[w.symbol]
    return (
      <Modal title={'分组与持仓 · ' + (a.q?.name || ticker(w.symbol))} close={close}>
        <form
          className="form"
          onSubmit={(e) => {
            e.preventDefault()
            const d = new FormData(e.currentTarget)
            a.holdings({
              ...a.positions,
              [w.symbol]: {
                group: String(d.get('group')).trim(),
                shares: String(d.get('shares')),
                cost: String(d.get('cost')),
              },
            })
            if (!w.watch.includes(w.symbol)) a.toggle(w.symbol)
            a.filter('')
            close()
          }}
        >
          <label>
            分组
            <input name="group" maxLength={10} defaultValue={pos?.group} placeholder="如：互联网" />
          </label>
          <label>
            股数
            <input type="number" min={0} step="any" name="shares" defaultValue={pos?.shares} />
          </label>
          <label>
            每股成本 · {a.q?.currency}
            <input type="number" min={0} step="any" name="cost" defaultValue={pos?.cost} />
          </label>
          <p className="muted">保存后加入自选，在公司一页纸查看持仓盈亏。仅用于研究记录，不连接交易账户。</p>
          <button className="solid">保存</button>
        </form>
      </Modal>
    )
  }
  if (modal === 'views')
    return (
      <Modal title="个人视图" close={close}>
        <p className="muted">
          保存周期、均线、行情展开和自选排序设置，也可以直接告诉助手“切换周K，显示MA60，保存为长线视图”。
        </p>
        <form
          className="row"
          onSubmit={(e) => {
            e.preventDefault()
            const name = String(new FormData(e.currentTarget).get('name')).trim()
            if (name) a.patch({ views: { ...w.views, [name]: patchView(w) } })
            e.currentTarget.reset()
          }}
        >
          <input className="field" name="name" required maxLength={16} placeholder="视图名称" />
          <button className="solid">保存当前视图</button>
        </form>
        {Object.entries(w.views).map(([key, v]) => (
          <div className="stock-result" key={key}>
            <button
              onClick={() => {
                a.patch({ ...v, tab: 'quote' })
                close()
              }}
            >
              {key}
              <small>
                {periods[v.period]} · MA {v.mas.join('/')}
              </small>
            </button>
            <button
              title="删除视图"
              onClick={() => {
                const views = { ...w.views }
                delete views[key]
                a.patch({ views })
              }}
            >
              <Trash2 size={14} />
            </button>
          </div>
        ))}
      </Modal>
    )
  return null
}
function App() {
  const a = useController(),
    { w } = a
  const [side, width] = useStored('sideWidth', 190),
    [agent, resize] = useStored('agentWidth', 0)
  const [selected, select] = useState({ text: '', x: 0, y: 0 })
  const stock = w.page === 'stock'
  function drag(e: PointerEvent, chat: boolean) {
    const move = (e: globalThis.PointerEvent) =>
      chat
        ? resize(Math.min(580, Math.max(320, window.innerWidth - e.clientX)))
        : width(Math.min(260, Math.max(162, e.clientX)))
    document.addEventListener('pointermove', move)
    document.addEventListener('pointerup', () => document.removeEventListener('pointermove', move), {
      once: true,
    })
  }
  function selection() {
    const range = window.getSelection()
    const text = range?.toString().trim() || ''
    if (!text || !range?.rangeCount) return select({ text: '', x: 0, y: 0 })
    const rect = range.getRangeAt(0).getBoundingClientRect()
    select({ text, x: Math.max(6, Math.min(rect.x, innerWidth - 226)), y: Math.max(6, rect.y - 47) })
  }
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        a.drawer('')
        select({ text: '', x: 0, y: 0 })
      }
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [])
  return (
    <Context.Provider value={a}>
      <div
        className={'app ' + (a.left ? 'compact ' : '') + (a.right ? 'hide-agent ' : '') + 'panel-' + a.panel}
        style={
          {
            '--sidebar': side + 'px',
            '--agent': agent ? agent + 'px' : 'clamp(336px,27.5vw,430px)',
          } as React.CSSProperties
        }
        onMouseUp={selection}
      >
        <div className="mobile-bar">
          <button title="菜单" onClick={() => a.drawer('nav')}>
            <Menu size={21} />
          </button>
          <Logo />
          <b>OpenFin</b>
          <div className="spacer" />
          {stock && (
            <>
              <button title="自选列表" onClick={() => a.drawer('watch')}>
                <List size={21} />
              </button>
              <button title="打开助手" onClick={a.chat}>
                <Sparkles size={20} />
              </button>
            </>
          )}
        </div>
        {a.panel && <div className="scrim" onClick={() => a.drawer('')} />}
        <Sidebar />
        {!a.left && (
          <div className="handle" title="拖拽调整左侧栏宽度" onPointerDown={(e) => drag(e, false)} />
        )}
        {stock ? (
          <>
            <Watch />
            <StockPanel />
            {!a.right && (
              <div className="handle" title="拖拽调节对话面板宽度" onPointerDown={(e) => drag(e, true)} />
            )}
            {!a.right || a.panel === 'agent' ? (
              <Agent />
            ) : (
              <button className="float-agent" title="展开对话面板" onClick={a.chat}>
                <Sparkles size={19} />
              </button>
            )}
          </>
        ) : w.page === 'catalog' ? (
          <Catalog />
        ) : w.page === 'library' ? (
          <Library />
        ) : w.page === 'pagefetch' ? (
          <PageFetch />
        ) : w.page === 'daily' ? (
          <Daily />
        ) : (
          <Agent />
        )}
        <Modals />
        {selected.text && (
          <div
            className="selection"
            style={{ top: selected.y, left: selected.x }}
            onMouseDown={(e) => e.preventDefault()}
            onMouseUp={(e) => {
              e.stopPropagation()
              select({ text: '', x: 0, y: 0 })
            }}
          >
            <button onMouseDown={() => a.discuss(selected.text)}>
              <ChartSpline size={14} />
              带原文解读
            </button>
            <button onMouseDown={() => copy(selected.text, a.notify)}>
              <Copy size={13} />
              复制
            </button>
          </div>
        )}
        {a.toast && (
          <div className="toast" role="status">
            {a.toast}
          </div>
        )}
      </div>
    </Context.Provider>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
