import { useEffect, useState } from 'react'
import {
  ArrowDownUp,
  Bell,
  Check,
  ChevronDown,
  ChevronRight,
  Heart,
  Info,
  ListFilter,
  PencilLine,
  Plus,
  RefreshCw,
  Search,
  Settings2,
  Trash2,
  X,
} from 'lucide-react'
import Chart from './chart'
import {
  amount,
  color,
  Credit,
  decimals,
  Link,
  Modal,
  Pending,
  percent,
  price,
  signed,
  Table,
  ticker,
  useData,
  type News,
  type Quote,
  type Stock,
  type TableData,
} from './shared'
import { useApp } from './workspace'

export function SearchModal() {
  const a = useApp(),
    [term, type] = useState(''),
    [query, search] = useState('')
  useEffect(() => {
    const id = setTimeout(() => search(term.trim()), 250)
    return () => clearTimeout(id)
  }, [term])
  const res = useData<{ items: Stock[] }>(query ? 'search?q=' + encodeURIComponent(query) : '')
  const stocks = query ? res.data?.items : a.quotes
  return (
    <Modal title={a.modal === 'add' ? '添加个股' : '搜索个股'} close={a.close}>
      <label className="search">
        <Search size={16} />
        <input
          autoFocus
          placeholder="股票名称 / 代码 / 拼音"
          value={term}
          onChange={(e) => type(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && query === term.trim() && stocks?.length) a.open(stocks[0].symbol)
          }}
        />
      </label>
      <p className="muted">{query ? '搜索结果 · 腾讯证券' : '当前标的与自选'}</p>
      {query && !stocks ? (
        <Pending {...res} />
      ) : stocks?.length ? (
        stocks.map((s) => (
          <div className="stock-result" key={s.symbol}>
            <button onClick={() => a.open(s.symbol)}>
              {s.name}
              <small>{ticker(s.symbol)}</small>
            </button>
            <button
              title={a.w.watch.includes(s.symbol) ? '移出自选' : '加入自选'}
              onClick={() => a.toggle(s.symbol)}
            >
              {a.w.watch.includes(s.symbol) ? <Check size={17} /> : <Plus size={17} />}
            </button>
          </div>
        ))
      ) : (
        <p>暂无匹配的股票</p>
      )}
    </Modal>
  )
}
export function Watch() {
  const a = useApp(),
    { w } = a
  const groups = Array.from(new Set(w.watch.map((s) => a.positions[s]?.group).filter(Boolean)))
  const [select, pick] = useState(false)
  const symbols = w.watch.filter((s) => !a.group || a.positions[s]?.group === a.group)
  const items = symbols.map((s) => a.quotes.find((i) => i.symbol === s)).filter((i): i is Quote => !!i)
  const key = w.sort.startsWith('price') ? 'price' : 'pct'
  if (w.sort) items.sort((x, y) => (x[key] - y[key]) * (w.sort.endsWith('Asc') ? 1 : -1))
  const order = (k: string) =>
    a.patch({ sort: w.sort === k + 'Desc' ? k + 'Asc' : w.sort === k + 'Asc' ? '' : k + 'Desc' })
  return (
    <aside className="watch">
      <header>
        <b>{a.group || '我的个股'}</b>
        <div className="spacer" />
        <button title="搜索" onClick={() => a.show('search')}>
          <Search size={16} />
        </button>
        <button title="添加个股" onClick={() => a.show('add')}>
          <Plus size={18} />
        </button>
      </header>
      <div className="sort">
        <button title="自选分组" onClick={() => pick(!select)}>
          股票({symbols.length})<ChevronDown size={11} />
        </button>
        <button
          title="按最新价排序"
          className={w.sort.startsWith('price') ? 'purple' : ''}
          onClick={() => order('price')}
        >
          最新价
          <ArrowDownUp size={10} />
        </button>
        <button
          title="按涨跌幅排序"
          className={w.sort.startsWith('pct') ? 'purple' : ''}
          onClick={() => order('pct')}
        >
          涨跌幅
          <ArrowDownUp size={10} />
        </button>
        {select && (
          <div className="popup">
            <button
              onClick={() => {
                a.filter('')
                pick(false)
              }}
            >
              全部自选
            </button>
            {groups.map((g) => (
              <button
                key={g}
                onClick={() => {
                  a.filter(g)
                  pick(false)
                }}
              >
                {g}
              </button>
            ))}
            <button
              onClick={() => {
                a.show('holding')
                pick(false)
              }}
            >
              编辑当前分组与持仓
            </button>
          </div>
        )}
      </div>
      <div className="watch-items">
        {!a.prices.data ? (
          <Pending {...a.prices} />
        ) : (
          items.map((i) => (
            <button
              key={i.symbol}
              className={'stock-item ' + (i.symbol === w.symbol ? 'chosen' : '')}
              title={i.name + ' ' + ticker(i.symbol)}
              onClick={() => a.open(i.symbol)}
            >
              <span>
                <strong>{i.name}</strong>
                <b className={color(i.pct)}>{percent(i.pct)}</b>
              </span>
              <span>
                <small>{ticker(i.symbol)}</small>
                <small>{price(i, i.price)}</small>
              </span>
            </button>
          ))
        )}
        {symbols
          .filter((s) => a.prices.data && !items.some((i) => i.symbol === s))
          .map((s) => (
            <button className="stock-item" key={s} onClick={() => a.open(s)}>
              {ticker(s)} · 暂无数据
            </button>
          ))}
        {!symbols.length && <div className="empty">暂无股票</div>}
        <button className="add-stock" onClick={() => a.show('add')}>
          <Plus size={14} />
          添加个股
        </button>
      </div>
      <div className="watch-foot">
        <button onClick={() => a.show('holding')}>
          <ListFilter size={14} />
          分组与持仓
        </button>
      </div>
    </aside>
  )
}
export function NewsList({ symbol }: { symbol: string }) {
  const a = useApp(),
    res = useData<News>('research/news/' + symbol, a.rev)
  return res.data ? (
    <>
      <Credit data={res.data} />
      {res.data.items.map((n, i) => (
        <article className="story" key={i}>
          <small>
            {n.date}　{n.source}
          </small>
          <h3>
            <Link url={n.url}>{n.title}</Link>
          </h3>
          <p>{n.summary}</p>
          <button className="link" onClick={() => a.discuss([n.date, n.source, n.title, n.summary].join('\n'))}>
            带原文解读
            <ChevronRight size={13} />
          </button>
        </article>
      ))}
    </>
  ) : (
    <Pending {...res} />
  )
}
function ExtraReport({ kind, symbol }: { kind: 'valuation' | 'southbound'; symbol: string }) {
  const a = useApp(),
    res = useData<TableData>(`research/${kind}/${symbol}`, a.rev)
  return (
    <>
      <h3>{kind === 'valuation' ? '估值水位 · 近一年' : '港股通持股变动'}</h3>
      {res.data ? <Table data={res.data} /> : <Pending {...res} />}
    </>
  )
}
function Finance({ q }: { q: Quote }) {
  const a = useApp(),
    res = useData<TableData>('research/finance/' + q.symbol, a.rev)
  const pos = a.positions[q.symbol]
  return (
    <>
      <h3>{q.name} · 估值概览</h3>
      <p className="muted">
        {ticker(q.symbol)}　{q.time}　{q.currency}
      </p>
      <div className="metrics">
        {[
          ['总市值', q.cap ? Math.round(q.cap) + '亿' : '—'],
          ['市盈率', q.pe ?? '—'],
          ['市净率', q.pb ?? '—'],
          ['成交额', amount(q.amount)],
          ['换手率', q.turnover == null ? '—' : q.turnover + '%'],
          ['振幅', q.amp == null ? '—' : q.amp + '%'],
        ].map(([k, v]) => (
          <div key={k}>
            <span>{k}</span>
            <b>{v ?? '—'}</b>
          </div>
        ))}
      </div>
      <button className="link" onClick={() => a.show('holding')}>
        {pos?.shares
          ? `我的持仓 ${pos.shares} 股 · 浮动盈亏 ${Number(pos.cost) > 0 && Number(pos.shares) > 0 ? signed((q.price - Number(pos.cost)) * Number(pos.shares)) : '—'}`
          : '编辑分组与持仓'}
        <PencilLine size={14} />
      </button>
      <ExtraReport kind="valuation" symbol={q.symbol} />
      <h3>财务摘要</h3>
      {res.data ? <Table data={res.data} /> : <Pending {...res} />}
      {q.symbol.startsWith('hk') && <ExtraReport kind="southbound" symbol={q.symbol} />}
    </>
  )
}
function Monitor({ q }: { q: Quote }) {
  const a = useApp(),
    [op, operator] = useState('>'),
    [value, type] = useState('')
  const list = a.w.monitors[q.symbol] || []
  const update = (rows: string[]) => a.patch({ monitors: { ...a.w.monitors, [q.symbol]: rows } })
  return (
    <>
      <h3>价格观察</h3>
      <p className="muted">获取该股最新报价时检查条件，仅在工作台内提示，不会后台推送。</p>
      <form
        className="row monitor"
        onSubmit={(e) => {
          e.preventDefault()
          if (Number(value) > 0) {
            update(Array.from(new Set([...list, op + Number(value)])))
            type('')
          }
        }}
      >
        <select value={op} onChange={(e) => operator(e.target.value)}>
          <option value=">">高于</option>
          <option value="<">低于</option>
        </select>
        <input
          type="number"
          required
          step="any"
          min="0.0001"
          placeholder={'价格 · ' + q.currency}
          value={value}
          onChange={(e) => type(e.target.value)}
        />
        <button className="solid">添加观察</button>
      </form>
      {list.map((v) => {
        const hit = v[0] === '>' ? q.price > Number(v.slice(1)) : q.price < Number(v.slice(1))
        return (
          <div className="stock-result" key={v}>
            <Bell size={15} />
            <span>
              价格 {v} {q.currency}
            </span>
            <div className="spacer" />
            <span className={hit ? 'purple' : 'muted'}>{hit ? '已达到' : '观察中'}</span>
            <button title="删除条件" onClick={() => update(list.filter((i) => i !== v))}>
              <Trash2 size={15} />
            </button>
          </div>
        )
      })}
    </>
  )
}
function Notes({ q }: { q: Quote }) {
  const a = useApp(),
    [text, type] = useState('')
  const notes = a.docs.filter((d) => d.symbol === q.symbol && d.type === '笔记')
  return (
    <>
      <h3>我的笔记 · {notes.length}</h3>
      <textarea
        className="field"
        rows={4}
        placeholder="记录研究思路、关键假设和待验证的问题…"
        value={text}
        onChange={(e) => type(e.target.value)}
      />
      <button
        className="solid"
        disabled={!text.trim()}
        onClick={() => {
          a.addDoc(text.slice(0, 28), text, '笔记', q.symbol)
          type('')
        }}
      >
        保存笔记
      </button>
      {notes.map((d) => (
        <article className="story" key={d.id}>
          <small>{d.date}</small>
          <p>{d.text}</p>
          <div className="row">
            <button className="link" onClick={() => a.discuss(d.text)}>
              带原文解读
            </button>
            <button title="删除笔记" onClick={() => a.documents(a.docs.filter((i) => i.id !== d.id))}>
              <Trash2 size={14} />
            </button>
          </div>
        </article>
      ))}
    </>
  )
}
function QuotePanel({ q }: { q: Quote }) {
  const a = useApp(),
    { w } = a,
    [dismiss, close] = useState(false)
  const cap = (n: number | null) => (n == null ? '—' : Math.round(n) + '亿')
  const fields = [
    ['今开', price(q, q.open), color(q.open - q.prev)],
    ['昨收', price(q, q.prev)],
    ['总市值', cap(q.cap)],
    ['成交额', amount(q.amount)],
    ['换手率', q.turnover == null ? '—' : q.turnover + '%'],
    ['流通市值', cap(q.floatCap)],
    ['最高', price(q, q.high), color(q.high - q.prev)],
    ['最低', price(q, q.low), color(q.low - q.prev)],
    ['成交量', amount(q.volume) + q.unit],
    ['市盈率', q.pe ?? '—'],
    ['市净率', q.pb ?? '—'],
    ['振幅', q.amp == null ? '—' : q.amp + '%'],
  ]
  return (
    <>
      {q.symbol.startsWith('hk') && !dismiss && (
        <div className="notice">
          <Info size={14} />
          港股行情可能延迟，点击右上角刷新报价
          <div className="spacer" />
          <button title="关闭提示" onClick={() => close(true)}>
            <X size={14} />
          </button>
        </div>
      )}
      <div className="quote-card card">
        <div className="row">
          <h3>当日行情</h3>
          <div className="spacer" />
          <button className="muted" onClick={() => a.patch({ expanded: !w.expanded })}>
            {w.expanded ? '收起' : '展开'}
            <ChevronDown className={w.expanded ? 'rotate' : ''} size={13} />
          </button>
        </div>
        <div className="metrics">
          {fields.slice(0, w.expanded ? 12 : 6).map(([k, v, style]) => (
            <div key={k}>
              <span>{k}</span>
              <b className={String(style || '')}>{v}</b>
            </div>
          ))}
        </div>
        <Chart q={q} view={w} patch={a.patch} revision={a.rev} />
      </div>
    </>
  )
}
export function StockPanel() {
  const a = useApp(),
    { q, w } = a
  const fav = w.watch.includes(w.symbol)
  if (!q)
    return (
      <main className="stock-panel">
        <Pending error={a.prices.error || (a.prices.data ? '该标的暂无报价' : undefined)} retry={a.prices.retry} />
        <button className="link" onClick={() => a.show('search')}>
          搜索其他标的
        </button>
      </main>
    )
  const tabs = { quote: '行情', news: '最新动态', finance: '公司一页纸', monitor: '观察清单', notes: '笔记' }
  return (
    <main className="stock-panel">
      <div className="stock-head">
        <div className="row title">
          <h1>{q.name}</h1>
          <small>{ticker(q.symbol)}</small>
          <button title={fav ? '移出自选' : '加入自选'} onClick={() => a.toggle(q.symbol)}>
            <Heart size={18} color={fav ? '#f25560' : '#999'} fill={fav ? '#f25560' : 'none'} />
          </button>
          <div className="spacer" />
          <button title="个人视图" onClick={() => a.show('views')}>
            <Settings2 size={16} /> <span>视图</span>
          </button>
          <button title="刷新行情" onClick={() => a.refresh((n) => n + 1)}>
            <RefreshCw className={a.prices.busy ? 'spin' : ''} size={16} />
          </button>
        </div>
        <div className={'row price ' + color(q.pct)}>
          <strong>{price(q, q.price)}</strong>
          <small>{q.currency}</small>
          <b>{signed(q.diff, decimals(q.symbol))}</b>
          <b>{percent(q.pct)}</b>
          {a.prices.data?.stale && <small className="warn">历史缓存</small>}
        </div>
        <nav>
          {Object.entries(tabs).map(([key, label]) => (
            <button key={key} className={w.tab === key ? 'active' : ''} onClick={() => a.patch({ tab: key })}>
              {label}
              {key === 'monitor' && !!w.monitors[q.symbol]?.length && <i />}
            </button>
          ))}
        </nav>
      </div>
      <div className="stock-body" key={q.symbol + w.tab}>
        <div>
          {w.tab === 'quote' ? (
            <QuotePanel q={q} />
          ) : (
            <div className="card research">
              {w.tab === 'news' ? (
                <NewsList symbol={q.symbol} />
              ) : w.tab === 'finance' ? (
                <Finance q={q} />
              ) : w.tab === 'monitor' ? (
                <Monitor q={q} />
              ) : (
                <Notes q={q} />
              )}
            </div>
          )}
        </div>
      </div>
    </main>
  )
}
