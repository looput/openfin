import { useRef, useState } from 'react'
import { ArrowLeft, Globe, RefreshCw, Search } from 'lucide-react'
import { api } from './shared'

type PageData = {
  title: string
  url: string
  text: string
  links: [string, string][]
  rows: string[][]
  image: string
  source: string
  fetched_at: string
}

const SITES: [string, string][] = [
  ['东方财富', 'https://www.eastmoney.com/'],
  ['同花顺', 'https://www.10jqka.com.cn/'],
  ['巨潮资讯', 'https://www.cninfo.com.cn/'],
  ['雪球', 'https://xueqiu.com/'],
  ['TradingView', 'https://cn.tradingview.com/'],
]

export default function PageFetch() {
  const session = useRef(Math.random().toString(36).slice(2) + Date.now().toString(36))
  const [url, setUrl] = useState('')
  const [query, setQuery] = useState('')
  const [data, setData] = useState<PageData | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [tab, setTab] = useState<'text' | 'rows' | 'links'>('text')

  async function run(op: string, value = '', extra: object = {}) {
    setBusy(true)
    setError('')
    try {
      const d = await api<PageData>('page', { session: session.current, op, value, ...extra })
      setData(d)
      setUrl(d.url)
    } catch (e) {
      setError(e instanceof Error ? e.message : '页面获取失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="page">
      <div className="page-heading">
        <h1>页面获取</h1>
      </div>
      <p className="muted">
        内置浏览器打开金融网站，提取正文、表格与链接（页面级数据获取）。需要本机 Chrome 与
        Playwright；拉不到如实报错，不生成模拟数据。
      </p>
      <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
        {SITES.map(([name, href]) => (
          <button key={name} className="outline" disabled={busy} onClick={() => run('open', href)}>
            <Globe size={14} /> {name}
          </button>
        ))}
      </div>
      <form
        className="row"
        style={{ gap: 8, marginTop: 10 }}
        onSubmit={(e) => {
          e.preventDefault()
          run('open', url.startsWith('http') ? url : 'https://' + url)
        }}
      >
        <input
          style={{ flex: 1 }}
          placeholder="输入网址，如 quote.eastmoney.com/sh600519.html"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
        />
        <button className="solid" disabled={busy || !url.trim()}>
          {busy ? '获取中…' : '打开并提取'}
        </button>
        <button type="button" className="outline" disabled={busy || !data} onClick={() => run('back')}>
          <ArrowLeft size={14} /> 后退
        </button>
        <button type="button" className="outline" disabled={busy || !data} onClick={() => run('reload')}>
          <RefreshCw size={14} /> 刷新
        </button>
        <button type="button" className="outline" disabled={busy || !data} onClick={() => run('scroll', '', { y: 800 })}>
          向下滚动
        </button>
      </form>
      <form
        className="row"
        style={{ gap: 8, marginTop: 8 }}
        onSubmit={(e) => {
          e.preventDefault()
          run('search', query)
        }}
      >
        <input
          style={{ flex: 1 }}
          placeholder="在当前页面搜索（如股票代码/名称）"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <button className="outline" disabled={busy || !data || !query.trim()}>
          <Search size={14} /> 页内搜索
        </button>
      </form>
      {error && <p className="empty">{error}</p>}
      {data && (
        <>
          <p className="muted">
            {data.title} · {data.url} · {data.source} · {data.fetched_at}
          </p>
          {data.image && (
            <img
              alt="页面截图"
              src={'data:image/jpeg;base64,' + data.image}
              style={{ maxWidth: '100%', borderRadius: 8, cursor: 'pointer' }}
              onClick={(e) => {
                const r = (e.target as HTMLImageElement).getBoundingClientRect()
                run('click', '', {
                  x: ((e.clientX - r.left) / r.width) * 1280,
                  y: ((e.clientY - r.top) / r.height) * 900,
                })
              }}
            />
          )}
          <div className="filters">
            {(['text', 'rows', 'links'] as const).map((t) => (
              <button key={t} className={tab === t ? 'active' : ''} onClick={() => setTab(t)}>
                {t === 'text' ? '正文' : t === 'rows' ? `表格行 ${data.rows.length}` : `链接 ${data.links.length}`}
              </button>
            ))}
          </div>
          {tab === 'text' && (
            <pre style={{ whiteSpace: 'pre-wrap', maxHeight: 520, overflow: 'auto' }}>{data.text}</pre>
          )}
          {tab === 'rows' && (
            <div style={{ maxHeight: 520, overflow: 'auto' }}>
              <table>
                <tbody>
                  {data.rows.map((row, i) => (
                    <tr key={i}>
                      {row.map((cell, j) => (
                        <td key={j}>{cell}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {tab === 'links' && (
            <div style={{ maxHeight: 520, overflow: 'auto' }}>
              {data.links.map(([text, href], i) => (
                <p key={i}>
                  <button className="link" disabled={busy} onClick={() => run('link', href)}>
                    {text}
                  </button>
                </p>
              ))}
            </div>
          )}
        </>
      )}
    </main>
  )
}
