import { useState } from 'react'
import {
  Activity,
  ArrowUpRight,
  ChartNoAxesCombined,
  ChevronRight,
  Globe2,
  LayoutGrid,
  Newspaper,
  RefreshCw,
  Sparkles,
  Star,
} from 'lucide-react'
import {
  color,
  Credit,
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
  type Prices,
  type Quote,
  type Source,
  type TableData,
} from './shared'
import { NewsList } from './stock'
import { useApp } from './workspace'

type Overview = Prices & {
  turnover: number | null
  regions: { label: string; day: string; title: string; text: string }[]
}
type Breadth = Source & {
  asof: string
  ratio: number
  up: number
  down: number
  flat: number
  paused: number
  limitUp: number
  limitDown: number
}
type Trend = Source & { dates: string[]; values: number[]; changes: Record<number, number> }
type Board = { name: string; pct: number; amount: number; count: number; leader: string; symbol: string }
type Sectors = Source & { boards: Board[]; up: number; down: number }

function Switch({ labels, index, select }: { labels: string[]; index: number; select: (n: number) => void }) {
  return (
    <div className="brief-switch">
      {labels.map((label, i) => (
        <button key={label} aria-pressed={index === i} onClick={() => select(i)}>
          {label}
        </button>
      ))}
    </div>
  )
}

function Summary({ data, breadth }: { data: Overview; breadth?: Breadth }) {
  const cn = data.regions.find((r) => r.label === 'A股')
  const sameDay = cn?.day && cn.day === breadth?.asof.slice(0, 10) && !data.stale && !breadth.stale
  const sh = data.items.find((q) => q.symbol === 'sh000001')
  let title = data.regions
    .filter((r) => r.title)
    .map((r) => (r.title.startsWith('沪') ? '' : r.label) + r.title)
    .join('，')
  if (sameDay && sh) {
    const { up, down, flat } = breadth
    if (sh.pct > 0 && down > up + flat)
      title = `沪指上涨，但沪深有 ${((100 * down) / (up + down + flat)).toFixed(1)}% 的个股下跌`
    if (sh.pct < 0 && up > down + flat) title = `沪指下跌，但沪深有 ${breadth.ratio}% 的个股上涨`
  }
  return (
    <>
      <div className="brief-heading">
        <h2>
          <Activity size={17} />
          市场综述
        </h2>
        {data.stale && <b className="warn">历史缓存</b>}
      </div>
      <h3>{title || '部分指数报价缺失或日期不一致'}</h3>
      {data.regions.map((r) => (
        <div key={r.label} className="region">
          <b>{r.label}</b>
          <span>{r.text}</span>
          <small>{r.day.slice(5)}</small>
        </div>
      ))}
      {data.turnover != null && (
        <p className="muted">
          沪深成交额约 <b>{data.turnover.toLocaleString('zh-CN')} 亿元</b> ·
          上证指数与深证成指成交额合计，不含北交所
        </p>
      )}
    </>
  )
}

function Distribution({ data: d }: { data: Breadth }) {
  return (
    <>
      <div className="brief-heading">
        <h2>
          <ChartNoAxesCombined size={17} />
          沪深市场广度
        </h2>
        <small>{d.asof}</small>
      </div>
      <div className="participation">
        <strong>
          {d.ratio.toFixed(1)}
          <span>%</span>
        </strong>
        个股上涨<small>不含停牌 {d.paused} 家</small>
      </div>
      <div className="distribution" aria-hidden="true">
        <i style={{ flex: d.up }} />
        <i style={{ flex: d.flat }} />
        <i style={{ flex: d.down }} />
      </div>
      <div className="spread-labels">
        <span className="up">
          上涨 <b>{d.up}</b>
        </span>
        <span>
          平盘 <b>{d.flat}</b>
        </span>
        <span className="down">
          下跌 <b>{d.down}</b>
        </span>
      </div>
      <div className="limits">
        <span>
          涨停 <b className="up">{d.limitUp}</b>
        </span>
        <span>
          跌停 <b className="down">{d.limitDown}</b>
        </span>
        <small>沪深样本 · 单位：家</small>
      </div>
      <Credit data={d} />
    </>
  )
}

function Sparkline({ trend, days }: { trend: Trend; days: number }) {
  const values = trend.values.slice(-days - 1)
  const low = Math.min(...values),
    high = Math.max(...values)
  const y = (n: number) => (high === low ? 17 : 32 - ((n - low) / (high - low)) * 30)
  const points = values.map((v, i) => `${(i * 100) / days},${y(v)}`).join(' ')
  return (
    <svg viewBox="0 0 100 34" preserveAspectRatio="none" aria-hidden="true">
      <polygon points={`0,34 ${points} 100,34`} fill="currentColor" opacity="0.09" />
      <line
        x1="0"
        x2="100"
        y1={y(values[0])}
        y2={y(values[0])}
        stroke="currentColor"
        opacity=".4"
        strokeDasharray="3 3"
      />
      <polyline
        points={points}
        vectorEffect="non-scaling-stroke"
        stroke="currentColor"
        strokeWidth="1.6"
        fill="none"
        strokeLinejoin="round"
      />
    </svg>
  )
}

function IndexGrid({ data, rev }: { data: Overview; rev: number }) {
  const a = useApp(),
    history = useData<Record<string, Trend | null>>('daily/trends', rev)
  const [period, choose] = useState(1)
  const days = period ? 20 : 5
  const domestic = data.items.filter((q) => /^(sh|sz)/.test(q.symbol))
  const sample = domestic
    .flatMap((q) => {
      const t = history.data?.[q.symbol]
      if (!t || t.stale || t.changes[days] == null || t.dates.at(-1) !== q.time.slice(0, 10)) return []
      return [{ name: q.name, pct: t.changes[days], window: t.dates.slice(-days - 1).join('/') }]
    })
    .sort((a, b) => b.pct - a.pct)
  const aligned = !data.stale && sample.length === 4 && sample.every((q) => q.window === sample[0].window)
  const missing = data.items.some((q) => {
    const t = history.data?.[q.symbol]
    return !t || t.stale || t.dates.at(-1) !== q.time.slice(0, 10) || t.changes[days] == null
  })
  return (
    <>
      <div className="brief-heading">
        <h2>
          <Globe2 size={17} />
          主要指数
        </h2>
        <small className="brief-hint">各市场当地时间 · 点位旁为日涨跌幅</small>
        <Switch labels={['近5日', '近20日']} index={period} select={choose} />
      </div>
      <div className="index-grid">
        {data.items.map((q) => {
          const t = history.data?.[q.symbol]
          const change = t && t.dates.at(-1) === q.time.slice(0, 10) ? t.changes[days] : null
          return (
            <button
              key={q.symbol}
              onClick={() => {
                a.open(q.symbol)
                a.patch({ period: 'day' })
              }}
              title={`${q.name} · ${q.time} · 打开日K`}
            >
              <span className="index-line">
                <b>{q.name}</b>
                <small>{q.time.slice(5, 16)}</small>
              </span>
              <span className="index-line">
                <strong>{q.price.toFixed(2)}</strong>
                <b className={color(q.pct)}>{percent(q.pct)}</b>
              </span>
              {t && change != null ? (
                <span
                  className={'index-trend ' + color(change)}
                  title={`${t.dates.at(-days - 1)} 至 ${t.dates.at(-1)} · ${t.source}日线`}
                >
                  <Sparkline trend={t} days={days} />
                  <span>
                    <small>
                      {t.stale ? '历史缓存' : `${days}日${t.source.includes('新浪') ? ' · 新浪' : ''}`}
                    </small>
                    {percent(change)}
                  </span>
                </span>
              ) : (
                <small className="index-trend">{history.busy ? '读取趋势…' : '暂无同期日线'}</small>
              )}
            </button>
          )
        })}
      </div>
      <div className="index-foot">
        <small>
          {aligned && sample[0].pct !== sample[3].pct && (
            <b>
              近{days}日 A股四指中，{sample[0].name}表现最强，领先{sample[3].name}{' '}
              {(sample[0].pct - sample[3].pct).toFixed(2)} 个百分点。
            </b>
          )}
          按近 {days} 个交易日日线计算，盘中末值会变化。
          {data.items.length < 8 && `仅取得 ${data.items.length}/8 个指数。`}
        </small>
        {!history.busy && missing && (
          <button className="link" onClick={history.retry}>
            重试日线
          </button>
        )}
        <Credit data={data} />
      </div>
    </>
  )
}

function SectorPanel({ res }: { res: ReturnType<typeof useData<Sectors>> }) {
  const a = useApp()
  const [tab, change] = useState(0),
    [name, select] = useState('')
  const [all, expand] = useState(false)
  const heading = (
    <h2>
      <LayoutGrid size={17} />
      板块强弱
    </h2>
  )
  if (!res.data)
    return (
      <>
        {heading}
        <Pending {...res} />
      </>
    )
  const { boards, up, down } = res.data
  const sorted =
    tab === 0 ? boards : tab === 1 ? [...boards].reverse() : [...boards].sort((a, b) => b.amount - a.amount)
  const current = sorted.find((b) => b.name === name) || sorted[0]
  const metric = (b: Board) => (tab === 2 ? b.amount : Math.abs(b.pct))
  const max = Math.max(...boards.map(metric)) || 1
  const row = (b: Board) => (
    <button
      className="board"
      key={b.name}
      aria-pressed={current.name === b.name}
      onClick={() => select(b.name)}
    >
      <span>{b.name}</span>
      <i>
        <i className={tab === 2 ? 'purple' : color(b.pct)} style={{ width: `${(metric(b) / max) * 100}%` }} />
      </i>
      {tab === 2 && <span>{b.amount.toFixed(1)} 亿</span>}
      <b className={color(b.pct)}>{percent(b.pct)}</b>
    </button>
  )
  return (
    <>
      <div className="brief-heading">
        {heading}
        <Switch
          labels={['强弱对照', '跌幅优先', '成交额']}
          index={tab}
          select={(i) => {
            change(i)
            select('')
            expand(false)
          }}
        />
      </div>
      <div className="board-overview">
        {boards.length} 个板块 <b className="up">{up} 涨</b> {boards.length - up - down} 平{' '}
        <b className="down">{down} 跌</b>
        <button
          className="link"
          onClick={() => {
            expand(!all)
            select('')
          }}
        >
          {all ? '收起' : '查看全部'}
          <ChevronRight size={13} />
        </button>
      </div>
      {tab === 0 && !all ? (
        <div className="board-pair">
          <div>
            <small>领涨板块</small>
            {up ? boards.slice(0, Math.min(up, 5)).map(row) : <p>暂无上涨</p>}
          </div>
          <div>
            <small>领跌板块</small>
            {down ? [...boards].reverse().slice(0, Math.min(down, 5)).map(row) : <p>暂无下跌</p>}
          </div>
        </div>
      ) : (
        <div className="board-list" key={tab + String(all)}>
          {sorted.slice(0, all ? undefined : 5).map(row)}
        </div>
      )}
      <div className="board-detail">
        <b>{current.name}</b>
        <span>{current.count} 家</span>
        <span>成交 {current.amount.toFixed(2)} 亿</span>
        {current.leader && /^(sh|sz|bj)\d{6}$/.test(current.symbol) && (
          <button className="link" onClick={() => a.open(current.symbol)}>
            领涨股 · {current.leader}
            <ArrowUpRight size={14} />
          </button>
        )}
      </div>
      <p className="muted">含主题板块，来源未标行情时间。成交额不是净流入。</p>
      <Credit data={res.data} />
    </>
  )
}

function benchmark(q: Quote, indices?: Overview) {
  const code = q.symbol.startsWith('hk') ? 'hkHSI' : q.symbol.startsWith('us') ? 'usIXIC' : 'sh000300'
  return indices?.items.find((b) => b.symbol === code)
}

function WatchPerformance({ indices }: { indices?: Overview }) {
  const a = useApp(),
    [tab, change] = useState(0)
  const heading = (
    <h2>
      <Star size={17} />
      自选表现
    </h2>
  )
  if (!a.w.watch.length || !a.prices.data)
    return (
      <>
        {heading}
        {a.w.watch.length ? (
          <Pending {...a.prices} />
        ) : (
          <div className="empty">
            还没有自选股。
            <button className="link" onClick={() => a.show('search')}>
              搜索并添加
            </button>
          </div>
        )}
      </>
    )
  const stocks = a.quotes
    .filter((q) => a.w.watch.includes(q.symbol) && Number.isFinite(q.pct) && q.price > 0)
    .map((q) => {
      const base = benchmark(q, indices)
      const gap =
        base && q.time.slice(0, 10) === base.time.slice(0, 10) && !indices?.stale && !a.prices.data?.stale
          ? Math.round((q.pct - base.pct) * 100) / 100
          : null
      return { q, base, gap }
    })
  const compared = stocks.filter((i) => i.gap != null)
  const sorted = tab
    ? [...compared].sort((a, b) => b.gap! - a.gap!)
    : stocks.sort((a, b) => b.q.pct - a.q.pct)
  const up = stocks.filter((i) => i.q.pct > 0).length,
    down = stocks.filter((i) => i.q.pct < 0).length
  return (
    <>
      <div className="brief-heading">
        {heading}
        <Switch labels={['涨跌幅', '相对强弱']} index={tab} select={change} />
      </div>
      <div className="board-overview">
        <b className="up">{up} 涨</b>
        {stocks.length - up - down} 平<b className="down">{down} 跌</b>
        <span>
          {compared.length
            ? `${compared.filter((i) => i.gap! > 0).length}/${compared.length} 跑赢基准`
            : '无同期可比报价'}
        </span>
      </div>
      <div className="watch-perf">
        <small>名称 / 交易日</small>
        <small>最新价</small>
        <small>日涨跌</small>
        <small>差值 (百分点)</small>
      </div>
      <div className="watch-rows">
        {sorted.map(({ q, base, gap }) => (
          <button
            className="watch-perf"
            key={q.symbol}
            onClick={() => a.open(q.symbol)}
            title={`${ticker(q.symbol)} · ${q.time} · ${base?.name || '暂无基准'}`}
          >
            <span>
              <b>{q.name}</b>
              <small>
                {q.time.slice(5, 10)} · {base?.name || ticker(q.symbol)}
              </small>
            </span>
            <span>{price(q, q.price)}</span>
            <b className={color(q.pct)}>{percent(q.pct)}</b>
            {gap == null ? <span>—</span> : <b className={color(gap)}>{signed(gap)}</b>}
          </button>
        ))}
        {!sorted.length && <p className="empty">暂无{tab ? '可比较的' : ''}报价</p>}
      </div>
      <p className="muted">
        {a.w.watch.length > stocks.length && `${a.w.watch.length - stocks.length} 支缺少有效报价。`}
        差值为个股减同日基准，不是持仓收益。跨日或历史缓存不比较。
      </p>
      <Credit data={a.prices.data} />
    </>
  )
}

const contextKeys = {
  spread: '中美 10 年期国债利差',
  commodity: '大宗商品价格指数',
  forex: '美元现汇卖出价',
  macro: '全国 CPI 同比',
}
function ContextRow({ id, rev }: { id: keyof typeof contextKeys; rev: number }) {
  const res = useData<TableData>('data/' + id, rev),
    [open, show] = useState(false)
  const label = contextKeys[id],
    d = res.data
  if (!d)
    return (
      <div className="context-row">
        {label}
        <Pending {...res} />
      </div>
    )
  const r = id === 'forex' ? d.rows.find((row) => row[0] === '美元') : d.rows[0]
  if (!r) return <div className="context-row">{label} 暂无数据</div>
  const value =
    id === 'forex'
      ? `${r[3] || '—'} 元 / 百美元`
      : id === 'spread'
        ? `${r[3]} bp`
        : id === 'commodity'
          ? `${r[1]}  ${r[2] ? percent(Number(r[2])) : ''}`
          : `${r[1]}%`
  return (
    <>
      <button className="context-row" onClick={() => show(true)}>
        <span>
          {label}
          <small>
            {id === 'forex' ? r[6].slice(0, 16) : r[0]} · {d.source}{' '}
            {d.stale && <b className="warn">历史缓存</b>}
          </small>
        </span>
        <b>{value}</b>
        <ChevronRight size={14} />
      </button>
      {open && (
        <Modal title={label} close={() => show(false)} wide>
          <Table data={d} />
        </Modal>
      )}
    </>
  )
}

function Headlines({ rev }: { rev: number }) {
  const a = useApp(),
    res = useData<News>('daily/headlines', rev)
  if (!res.data) return <Pending {...res} />
  return (
    <>
      <div className="flash-list">
        {res.data.items.map((n) => (
          <article key={n.url}>
            <small>{n.date.slice(5, 16)}</small>
            <Link url={n.url}>{n.title}</Link>
            <button
              className="link"
              title="引用此条快讯"
              onClick={() => a.discuss([n.date, n.source, n.title, n.summary].join('\n'))}
            >
              解读
            </button>
          </article>
        ))}
      </div>
      <Credit data={res.data} />
    </>
  )
}

function NewsPanel({ rev }: { rev: number }) {
  const a = useApp(),
    [tab, change] = useState(0)
  return (
    <section className="card brief-news">
      <div className="brief-heading">
        <h2>
          <Newspaper size={17} />
          财经动态
        </h2>
        {a.q && a.q.currency !== '点' && (
          <Switch labels={['市场快讯', a.q.name]} index={tab} select={change} />
        )}
      </div>
      {tab && a.q && a.q.currency !== '点' ? (
        <div className="flash-stock">
          <NewsList symbol={a.w.symbol} />
        </div>
      ) : (
        <Headlines rev={rev} />
      )}
    </section>
  )
}

export default function Daily() {
  const a = useApp(),
    [start] = useState(a.rev),
    rev = a.rev - start
  const overview = useData<Overview>('daily/indices', rev),
    breadth = useData<Breadth>('daily/breadth', rev),
    sectors = useData<Sectors>('data/sector', rev)
  const busy = overview.busy || breadth.busy || a.prices.busy
  return (
    <main className="page daily-page">
      <div className="brief-wrap">
        <div className="page-heading">
          <h1>每日速读</h1>
          <small>各市场最近报价 · 数据可能延迟</small>
          <div className="row">
            <button className="outline" disabled={busy} onClick={() => a.refresh((x) => x + 1)}>
              <RefreshCw className={busy ? 'spin' : ''} size={14} />
              刷新
            </button>
            <button
              className="solid"
              onClick={() => a.discuss('', '分析市场整体表现、沪深涨跌分布和板块强弱，哪些信号值得跟踪？')}
            >
              <Sparkles size={15} />
              追问市场
            </button>
          </div>
        </div>
        <div className="brief-pair opening">
          <section className="card brief-summary">
            {overview.data ? (
              <Summary data={overview.data} breadth={breadth.data} />
            ) : (
              <>
                <h2>市场综述</h2>
                <Pending {...overview} />
              </>
            )}
          </section>
          <section className="card breadth">
            {breadth.data ? (
              <Distribution data={breadth.data} />
            ) : (
              <>
                <h2>沪深市场广度</h2>
                <Pending {...breadth} />
                {breadth.error && sectors.data && (
                  <div className="fallback">
                    <p>个股家数暂缺。以下仅为新浪板块分布，不是个股统计。</p>
                    <span>
                      <strong>
                        {sectors.data.up} / {sectors.data.boards.length}
                      </strong>
                      个板块上涨
                    </span>
                    <small>含主题板块 · 来源未标行情时间</small>
                    <Credit data={sectors.data} />
                  </div>
                )}
              </>
            )}
          </section>
        </div>
        {overview.data && (
          <section className="card daily-indices">
            <IndexGrid data={overview.data} rev={rev} />
          </section>
        )}
        <div className="brief-pair">
          <section className="card brief-sectors">
            <SectorPanel res={sectors} />
          </section>
          <section className="card brief-watch">
            <WatchPerformance indices={overview.data} />
          </section>
        </div>
        <div className="brief-pair">
          <NewsPanel rev={rev} />
          <section className="card brief-context">
            <div className="brief-heading">
              <h2>
                <ArrowUpRight size={17} />
                跨资产与宏观
              </h2>
              <small>按各自披露日期</small>
            </div>
            {(Object.keys(contextKeys) as (keyof typeof contextKeys)[]).map((id) => (
              <ContextRow key={id} id={id} rev={rev} />
            ))}
          </section>
        </div>
      </div>
    </main>
  )
}
