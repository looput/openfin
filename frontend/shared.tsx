import { useEffect, useId, useState, type ReactNode } from 'react'
import { ArrowUpRight, LoaderCircle, X } from 'lucide-react'

export type Stock = { symbol: string; name: string }
export type Quote = Stock & {
  price: number
  prev: number
  open: number
  diff: number
  pct: number
  high: number
  low: number
  amount: number | null
  volume: number
  amp: number | null
  cap: number | null
  floatCap: number | null
  pe: number | null
  pb: number | null
  turnover: number | null
  currency: string
  unit: string
  time: string
}
export type Source = { source: string; url: string; stale?: boolean; fetched: number }
export type Prices = Source & { items: Quote[] }
export type TableData = Source & {
  columns: string[]
  rows: string[][]
  asof: string
  note: string
  pages?: number
}
export type News = Source & {
  items: { title: string; source: string; date: string; summary: string; url: string }[]
}
export type Action = { kind: string; value: string | boolean | number; label: string }
export type Reply = {
  answer: string
  actions: Action[]
  sources: { title: string; url: string }[]
  steps: string[]
  model: string
}
export type Message = { question: string; symbol: string; reply?: Reply; error?: string }
export type Session = { id: string; messages: Message[] }
export type Doc = {
  id: string
  title: string
  text: string
  type: '研报' | '公众号' | '笔记'
  date: string
  symbol?: string
}
export type View = { period: string; mas: number[]; expanded: boolean; sort: string }
export type Workspace = View & {
  page: string
  symbol: string
  tab: string
  watch: string[]
  monitors: Record<string, string[]>
  views: Record<string, View>
}
export type Holding = { group: string; shares: string; cost: string }
export const initial: Workspace = {
  page: 'stock',
  symbol: 'hk00700',
  tab: 'quote',
  period: 'minute',
  mas: [5, 10, 20],
  expanded: false,
  sort: '',
  watch: ['hk00700', 'hk09988', 'hk01810', 'hk03690', 'sh600519', 'sz300750', 'usAAPL.OQ'],
  monitors: {},
  views: {},
}
export const periods: Record<string, string> = {
  minute: '分时',
  five: '五日',
  day: '日K',
  week: '周K',
  month: '月K',
  quarter: '季K',
  year: '年K',
}
export const pages: Record<string, string> = {
  daily: '每日速读',
  stock: '我的个股',
  chat: '主对话',
  catalog: '数据分类',
  library: '知识库',
}
export const ticker = (s: string) => s.slice(2).split('.')[0] + '.' + s.slice(0, 2).toUpperCase()
export const decimals = (s: string) => (s.startsWith('hk') ? 3 : 2)
export const price = (q: Stock, value: number | null) =>
  value == null ? '—' : value.toFixed(decimals(q.symbol))
export const signed = (n: number, digits = 2) => (n == null ? '—' : (n > 0 ? '+' : '') + n.toFixed(digits))
export const percent = (n: number) => (n == null ? '—' : signed(n) + '%')
export const color = (n: number) => (n > 0 ? 'up' : n < 0 ? 'down' : 'neutral')
export const amount = (n: number | null) =>
  n == null
    ? '—'
    : n >= 1e8
      ? (n / 1e8).toFixed(2) + '亿'
      : n >= 1e4
        ? (n / 1e4).toFixed(2) + '万'
        : n.toLocaleString()
export const now = () => new Date().toLocaleString('zh-CN', { hour12: false })
export const uid = () => Math.random().toString(36).slice(2) + Date.now().toString(36)
export const patchView = ({ period, mas, expanded, sort }: View) => ({ period, mas, expanded, sort })
export function apply(ws: Workspace, actions: Action[]) {
  let w = { ...ws }
  for (const a of actions) {
    const v = String(a.value)
    switch (a.kind) {
      case 'page':
        if (Object.hasOwn(pages, v)) w.page = v
        break
      case 'dataset':
        w.page = 'catalog'
        break
      case 'stock':
        w = { ...w, symbol: v, page: 'stock', tab: 'quote' }
        break
      case 'tab':
        w = { ...w, tab: v, page: 'stock' }
        break
      case 'period':
        if (Object.hasOwn(periods, v)) w = { ...w, period: v, tab: 'quote', page: 'stock' }
        break
      case 'ma':
        w.mas =
          Number(v) < 0
            ? w.mas.filter((i) => i !== -Number(v))
            : Array.from(new Set([...w.mas, Number(v)])).sort((a, b) => a - b)
        w.page = 'stock'
        w.tab = 'quote'
        break
      case 'watch':
        if (!w.watch.includes(w.symbol) && w.watch.length < 45) w.watch = [w.symbol, ...w.watch]
        break
      case 'expand':
        w.expanded = !!a.value
        w.page = 'stock'
        w.tab = 'quote'
        break
      case 'sort':
        w.sort = v
        w.page = 'stock'
        break
      case 'note':
        w.page = 'stock'
        w.tab = 'notes'
        break
      case 'monitor':
        w.monitors = { ...w.monitors, [w.symbol]: Array.from(new Set([...(w.monitors[w.symbol] || []), v])) }
        w.page = 'stock'
        w.tab = 'monitor'
        break
      case 'view':
        w.views = { ...w.views, [v]: patchView(w) }
        break
      case 'restore':
        if (Object.hasOwn(w.views, v)) w = { ...w, ...w.views[v], page: 'stock', tab: 'quote' }
        break
    }
  }
  return w
}
export function useStored<T>(key: string, defaultValue: T) {
  const id = 'openfin:' + key
  const [value, setValue] = useState<T>(() => {
    try {
      const stored = JSON.parse(localStorage.getItem(id) ?? 'null')
      if (stored === null || stored === undefined) return defaultValue
      // 旧版本保存的对象可能缺少新增字段，按默认值补齐，避免读取 undefined 报错。
      const plain = (v: unknown) => !!v && typeof v === 'object' && !Array.isArray(v)
      return plain(defaultValue) && plain(stored) ? { ...defaultValue, ...stored } : stored
    } catch {
      return defaultValue
    }
  })
  useEffect(() => {
    try {
      localStorage.setItem(id, JSON.stringify(value))
    } catch {
      window.dispatchEvent(new Event('storage-full'))
    }
  }, [id, value])
  return [value, setValue] as const
}
export async function api<T>(path: string, body?: FormData | object, signal?: AbortSignal): Promise<T> {
  const r = await fetch('/api/' + path, {
    signal,
    ...(body
      ? {
          method: 'POST',
          headers: {
            'X-OpenFin': '1',
            ...(body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
          },
          body: body instanceof FormData ? body : JSON.stringify(body),
        }
      : {}),
  })
  if (!r.headers.get('Content-Type')?.includes('application/json'))
    throw Error(
      r.status === 503
        ? '前端尚未构建或服务未就绪，请查看终端提示'
        : `本地服务返回了非 JSON 响应（HTTP ${r.status}），请查看终端日志`,
    )
  const data = await r.json()
  if (!r.ok) throw Error(data.error || '加载失败')
  return data
}
export function useData<T>(path: string, revision = 0) {
  const [record, setRecord] = useState<{ key: string; data?: T; error?: string }>({ key: '' })
  const [busy, setBusy] = useState(true)
  const [attempt, retry] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    if (!path) return
    setBusy(true)
    const suffix = revision || attempt ? (path.includes('?') ? '&' : '?') + 'refresh=1' : ''
    api<T>(path + suffix, undefined, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setRecord({ key: path, data })
      })
      .catch((err) => {
        if (!controller.signal.aborted) setRecord({ key: path, error: err.message })
      })
      .finally(() => {
        if (!controller.signal.aborted) setBusy(false)
      })
    return () => controller.abort()
  }, [path, revision, attempt])
  return {
    data: record.key === path ? record.data : undefined,
    error: record.key === path ? record.error : undefined,
    busy,
    retry: () => retry((n) => n + 1),
  }
}
export function Pending({ error, retry }: { error?: string; retry: () => void }) {
  return (
    <div className="pending">
      {error ? (
        <>
          {error}
          <button className="link" onClick={retry}>
            重新加载
          </button>
        </>
      ) : (
        <>
          <LoaderCircle className="spin" size={17} />
          正在读取数据
        </>
      )}
    </div>
  )
}
export function Link({ url, children }: { url: string; children: ReactNode }) {
  return /^https?:\/\//i.test(url) ? (
    <a href={url} target="_blank" rel="noreferrer">
      {children}
      <ArrowUpRight size={13} />
    </a>
  ) : (
    <span>{children}</span>
  )
}
export function Credit({ data }: { data: Source }) {
  return (
    <div className="credit">
      <Link url={data.url}>{data.source}</Link>
      {data.stale && <b className="warn">历史缓存</b>}
      <span>获取于 {new Date(data.fetched * 1000).toLocaleString('zh-CN', { hour12: false })}</span>
    </div>
  )
}
export function Table({ data }: { data: TableData }) {
  return (
    <>
      {data.asof && <p className="muted">{data.asof}</p>}
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              {data.columns.map((k) => (
                <th key={k}>{k}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.rows.map((row, i) => (
              <tr key={i}>
                {row.map((v, j) => (
                  <td key={j}>{v || '—'}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted">{data.note}</p>
      <Credit data={data} />
    </>
  )
}
export function Modal({
  title,
  children,
  close,
  wide = false,
}: {
  title: string
  children: ReactNode
  close: () => void
  wide?: boolean
}) {
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === 'Escape') close()
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [close])
  return (
    <div
      className="overlay"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) close()
      }}
    >
      <section className={'modal ' + (wide ? 'wide' : '')} role="dialog" aria-modal="true" aria-label={title}>
        <header>
          <h2>{title}</h2>
          <button title="关闭" onClick={close}>
            <X size={19} />
          </button>
        </header>
        {children}
      </section>
    </div>
  )
}
export function Logo() {
  const gradient = useId()
  return (
    <svg width="29" height="29" viewBox="0 0 32 32" fill="none">
      <defs>
        <linearGradient id={gradient} x1="0" y1="1" x2="1" y2="0">
          <stop stopColor="#6452eb" />
          <stop offset=".5" stopColor="#9872f6" />
          <stop offset="1" stopColor="#eda3ec" />
        </linearGradient>
      </defs>
      <g fill={`url(#${gradient})`}>
        <path d="M15.8 0C18 10.2 20 13 31.9 15.8 20.8 18.6 18 21 15.8 32 13 20.4 10.5 18.7 0 15.8 10.8 13.4 13.6 10.1 15.8 0Z" />
        <circle cx="26" cy="5" r="2.5" />
        <circle cx="5" cy="26.5" r="2" />
      </g>
      <path
        d="M10 18.5 14.1 14l3.1 2.1 5-5.4"
        stroke="white"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}
