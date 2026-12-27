import { useState } from 'react'
import { Activity, ArrowDown, ArrowUp, RefreshCw, ShieldCheck, Zap } from 'lucide-react'
import { api, useData } from './shared'

type Provider = {
  id: string
  family: string
  endpoint: string
  ok: boolean | null
  latency_ms: number | null
  runtime_ok: number
  runtime_fail: number
  runtime_avg_ms: number | null
  selected: boolean
  circuit_open: boolean
}
type Capability = {
  capability: string
  selected: string[]
  has_policy: boolean
  providers: Provider[]
}
type Catalog = {
  probed_at: string | null
  capabilities: Capability[]
  stats: {
    calls: number
    cache_hits: number
    coalesced: number
    swr_served: number
    hit_rate: number
    avg_latency_ms: number
    circuit_open: string[]
  }
}

const labels: Record<string, string> = {
  quote: '实时报价',
  chart: 'K 线与分时',
  search: '代码搜索',
  fund: '基金净值',
  dataset: '公开数据分类',
  headlines: '财经快讯',
  breadth: '市场宽度',
  westock: 'WeStock 通道',
}

export default function Sources() {
  const [revision, setRevision] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const { data, error: loadError, busy: loading } = useData<Catalog>('providers', revision)
  const reload = () => setRevision((n) => n + 1)

  async function save(policy: Record<string, string[]>) {
    setError('')
    try {
      await api('providers', { policy })
      reload()
    } catch (e) {
      setError((e as Error).message)
    }
  }
  async function probe() {
    setBusy(true)
    setError('')
    try {
      await api('providers', { probe: true })
      reload()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  async function reset() {
    setError('')
    try {
      await api('providers', { policy: {} })
      reload()
    } catch (e) {
      setError((e as Error).message)
    }
  }
  function ordered(cap: Capability) {
    return [...cap.providers].sort((a, b) => {
      const ia = cap.selected.indexOf(a.id), ib = cap.selected.indexOf(b.id)
      return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib)
    })
  }
  function toggle(cap: Capability, id: string) {
    const next = cap.selected.includes(id)
      ? cap.selected.filter((x) => x !== id)
      : [...cap.selected, id]
    save({ ...Object.fromEntries(data!.capabilities.filter((c) => c.has_policy).map((c) => [c.capability, c.selected])),
      [cap.capability]: next })
  }
  function move(cap: Capability, id: string, delta: number) {
    const next = [...cap.selected]
    const i = next.indexOf(id)
    const j = i + delta
    if (i < 0 || j < 0 || j >= next.length) return
    ;[next[i], next[j]] = [next[j], next[i]]
    save({ ...Object.fromEntries(data!.capabilities.filter((c) => c.has_policy).map((c) => [c.capability, c.selected])),
      [cap.capability]: next })
  }

  const stats = data?.stats
  return (
    <div className="page">
      <div className="page-heading">
        <h1>数据源</h1>
        <div className="source-actions">
          <button className="outline" disabled={busy || loading || !data?.capabilities.some((c) => c.has_policy)} onClick={reset}>
            恢复默认
          </button>
          <button className="outline" disabled={busy || loading} onClick={probe}>
            <RefreshCw size={14} className={busy ? 'rotate' : ''} /> {busy ? '探测中…' : '探测全部'}
          </button>
        </div>
      </div>
      <p className="muted">
        按能力选择数据源与调用优先级；点选顺序即降级顺序。探测结果用于自动排序，手动选择保存在本机并优先于探测结果。
      </p>
      {(error || loadError) && <div className="notice">{error || loadError}</div>}
      {data && stats && (
        <>
          <div className="source-metrics">
            <span><Zap size={14} /> 缓存命中 {stats.hit_rate}%</span>
            <span><Activity size={14} /> 平均耗时 {stats.avg_latency_ms} ms</span>
            <span><ShieldCheck size={14} /> 熔断中 {stats.circuit_open.length} 个</span>
            <span className="muted">探测时间：{data.probed_at ? data.probed_at.replace('T', ' ').replace('Z', ' UTC') : '未探测'}</span>
          </div>
          {data.capabilities.map((cap) => (
            <div className="card source-cap" key={cap.capability}>
              <div className="source-cap-head">
                <strong>{labels[cap.capability] || cap.capability}</strong>
                <span className="muted">{cap.capability}</span>
              </div>
              {ordered(cap).map((p) => {
                const rank = cap.selected.indexOf(p.id)
                return (
                  <div className="source-row" key={p.id}>
                    <button
                      className={p.selected ? 'source-dot on' : 'source-dot'}
                      title={p.selected ? '停用此源' : '启用此源'}
                      onClick={() => toggle(cap, p.id)}
                    />
                    <div className="source-name">
                      <strong>{p.family}</strong>
                      <small>{p.id} · {p.endpoint}</small>
                    </div>
                    <span className={p.circuit_open ? 'source-bad off' : p.ok === false ? 'source-bad off' : p.ok || p.runtime_ok ? 'source-bad on' : 'source-bad'}>
                      {p.circuit_open ? '熔断中'
                        : p.ok === false ? '不可用'
                        : p.ok ? '可用'
                        : p.runtime_ok ? `运行 ${p.runtime_ok}/${p.runtime_fail}`
                        : '未探测'}
                      {p.latency_ms != null ? ` · ${Math.round(p.latency_ms)}ms`
                        : p.runtime_avg_ms != null ? ` · ${Math.round(p.runtime_avg_ms)}ms` : ''}
                    </span>
                    <div className="source-move">
                      <button title="上移优先级" disabled={rank <= 0 || !p.selected} onClick={() => move(cap, p.id, -1)}>
                        <ArrowUp size={13} />
                      </button>
                      <button title="下移优先级" disabled={rank < 0 || rank >= cap.selected.length - 1} onClick={() => move(cap, p.id, 1)}>
                        <ArrowDown size={13} />
                      </button>
                    </div>
                  </div>
                )
              })}
            </div>
          ))}
        </>
      )}
    </div>
  )
}
