import { useEffect, useRef, useState } from 'react'
import { ChevronDown, Maximize2, Minimize2, Minus, Plus, Settings2 } from 'lucide-react'
import {
  type Quote,
  type Source,
  type View,
  color,
  amount,
  Credit,
  decimals,
  Pending,
  percent,
  periods,
  price,
  useData,
} from './shared'

type Point = [string, number, number, number, number, number]
type ChartData = Source & { points: Point[]; status: string; note: string }
const palette: Record<number, string> = {
  5: '#e0924e',
  10: '#8c70de',
  20: '#5f86e2',
  30: '#dc6db3',
  60: '#45b7c2',
}
const maValues = [5, 10, 20, 30, 60]
const rising = '#e04853',
  falling = '#0d9c78'
function Plot({ data, q, view, limit }: { data: ChartData; q: Quote; view: View; limit: number }) {
  const box = useRef<HTMLDivElement>(null)
  const [{ w, h }, size] = useState({ w: 500, h: 350 })
  const [cursor, hover] = useState<number | null>(null)
  useEffect(() => {
    const obs = new ResizeObserver(([e]) => size({ w: e.contentRect.width, h: e.contentRect.height }))
    obs.observe(box.current!)
    return () => obs.disconnect()
  }, [])
  const minute = view.period === 'minute',
    five = view.period === 'five',
    line = minute || five
  const all = data.points
  const rows = line ? all : all.slice(-limit)
  const start = all.length - rows.length
  const n = rows.length
  const ma = (i: number, k: number) =>
    i + start + 1 >= k ? all.slice(i + start + 1 - k, i + start + 1).reduce((sum, a) => sum + a[2], 0) / k : null
  let money = 0,
    volume = 0,
    date = ''
  const avg = rows.map(([d, , c, , , v]) => {
    if (d.slice(0, 10) !== date) {
      money = 0
      volume = 0
      date = d.slice(0, 10)
    }
    money += c * v
    volume += v
    return volume ? money / volume : c
  })
  const support = line
    ? []
    : view.mas.flatMap((k) => rows.map((_, i) => ma(i, k)).filter((a): a is number => a != null))
  const high = Math.max(...rows.map((a) => a[3]), ...support),
    low = Math.min(...rows.map((a) => a[4]), ...support)
  const base = minute && q.prev ? q.prev : rows[0][2]
  const range = Math.max(Math.abs(high - base), Math.abs(low - base), base * 0.001) * 1.06
  const gap = Math.max(0.01, high - low) * 0.07
  const top = minute ? base + range : high + gap,
    bottom = minute ? base - range : low - gap
  const left = 46,
    right = w - (line ? 45 : 4),
    width = right - left,
    y1 = 10,
    y2 = h * 0.65,
    v1 = y2 + 49,
    v2 = h - 7
  const x = (i: number) => left + (line ? i / Math.max(1, n - 1) : (i + 0.5) / n) * width
  const y = (p: number) => y1 + ((top - p) / (top - bottom)) * (y2 - y1)
  const maxVol = Math.max(1, ...rows.map((a) => a[5]))
  const sqrtScale = line && maxVol > 12 * meanVolume(rows)
  function meanVolume(arr: Point[]) {
    return arr.reduce((sum, row) => sum + row[5], 0) / arr.length
  }
  const ix = cursor === null ? n - 1 : Math.min(n - 1, Math.max(0, Math.round(cursor * (n - 1))))
  const [stamp, o, c, hi, lo, v] = rows[ix]
  const path = (get: (i: number) => number | null) => {
    let d = ''
    rows.forEach((_, i) => {
      const value = get(i)
      if (value != null) d += `${d ? 'L' : 'M'}${x(i).toFixed(1)} ${y(value).toFixed(1)}`
    })
    return d
  }
  const stroke = line && rows[n - 1][2] < base ? falling : rising
  const pricePath = path((i) => rows[i][2])
  const days = Array.from(new Set(rows.map((a) => a[0].slice(0, 10))))
  const ticks = five
    ? days.map((d) => rows.findIndex((r) => r[0].startsWith(d)))
    : Array.from(new Set([0, 0.25, 0.5, 0.75, 1].map((t) => Math.round(t * (n - 1)))))
  const tickLabel = (i: number) =>
    minute ? rows[i][0].slice(-5) : five ? rows[i][0].slice(5, 10) : rows[i][0].slice(2, 10)
  const digits = decimals(q.symbol)
  const active = cursor != null
  return (
    <>
      <div className="legend">
        {line ? (
          <>
            <span style={{ color: stroke }}>
              <i />
              价格 {price(q, c)}
            </span>
            <span style={{ color: palette[5] }} title="按分钟成交价和成交量加权估算">
              <i />
              均价 {price(q, avg[ix])}
            </span>
          </>
        ) : (
          view.mas.map((k) => (
            <span key={k} style={{ color: palette[k] }}>
              MA{k} {price(q, ma(ix, k))}
            </span>
          ))
        )}
        <small>{active ? stamp : data.note}</small>
      </div>
      <div
        className="plot"
        ref={box}
        onPointerMove={(e) => hover((e.clientX - e.currentTarget.getBoundingClientRect().left - left) / width)}
        onPointerLeave={() => hover(null)}
      >
        <svg
          width="100%"
          height="100%"
          role="img"
          aria-label={q.name + periods[view.period] + '价格与成交量，' + n + ' 个数据点'}
        >
          <defs>
            <linearGradient id="area" x1="0" x2="0" y1="0" y2="1">
              <stop stopColor={stroke} stopOpacity=".19" />
              <stop offset="1" stopColor={stroke} stopOpacity=".008" />
            </linearGradient>
          </defs>
          {[0, 0.25, 0.5, 0.75, 1].map((t, i) => {
            const value = top - (top - bottom) * t,
              py = y(value),
              ref = minute && i === 2
            return (
              <g key={i}>
                <line
                  x1={left}
                  x2={right}
                  y1={py}
                  y2={py}
                  stroke={ref ? '#a39cad' : '#e7e4ed'}
                  strokeDasharray={ref ? '4,3' : '2,3'}
                />
                <text x={0} y={py + 3} fill={minute && !ref ? (value > base ? rising : falling) : '#7b7487'}>
                  {value.toFixed(digits)}
                </text>
                {line && (
                  <text x={w} y={py + 3} textAnchor="end" fill={ref ? '#7b7487' : value > base ? rising : falling}>
                    {percent((value / base - 1) * 100)}
                  </text>
                )}
              </g>
            )
          })}
          {ticks.map((i, j) => (
            <g key={i}>
              <line x1={x(i)} x2={x(i)} y1={y1} y2={y2} stroke="#efedf3" strokeDasharray="3,4" />
              <text
                x={x(i)}
                y={y2 + 17}
                textAnchor={j === 0 ? 'start' : j === ticks.length - 1 && !five ? 'end' : 'middle'}
                fill="#a39cad"
              >
                {tickLabel(i)}
              </text>
            </g>
          ))}
          {line ? (
            <>
              <path d={pricePath + `L${right} ${y2} L${left} ${y2}Z`} fill="url(#area)" />
              <path d={path((i) => avg[i])} stroke={palette[5]} strokeWidth="1.4" fill="none" />
              <path d={pricePath} stroke={stroke} strokeWidth="1.65" strokeLinejoin="round" fill="none" />
              <circle cx={right - 2} cy={y(rows[n - 1][2])} r="3" fill={stroke} />
            </>
          ) : (
            <>
              {rows.map(([, op, cl, high, low], i) => {
                const fill = cl >= op ? rising : falling
                return (
                  <g key={i}>
                    <line x1={x(i)} x2={x(i)} y1={y(high)} y2={y(low)} stroke={fill} />
                    <rect
                      x={x(i) - (width / n) * 0.35}
                      y={y(Math.max(op, cl))}
                      width={(width / n) * 0.7}
                      height={Math.max(1, Math.abs(y(op) - y(cl)))}
                      fill={fill}
                    />
                  </g>
                )
              })}
              {view.mas.map((k) => (
                <path key={k} d={path((i) => ma(i, k))} fill="none" strokeWidth="1.35" stroke={palette[k]} />
              ))}
            </>
          )}
          <text x="0" y={v1 - 8} fill="#7b7487">
            成交量　{amount(active ? v : rows.reduce((sum, a) => sum + a[5], 0))}
            {q.unit}
            {active ? '' : ' · 区间'}
          </text>
          {sqrtScale && (
            <text x={w} y={v1 - 8} fill="#a39cad" textAnchor="end">
              平方根刻度
            </text>
          )}
          {[v1, (v1 + v2) / 2, v2].map((py) => (
            <line key={py} x1={left} x2={right} y1={py} y2={py} stroke="#efedf3" />
          ))}
          {rows.map(([, op, cl, , , vol], i) => {
            const bh = Math.max(0, (sqrtScale ? Math.sqrt(vol / maxVol) : vol / maxVol) * (v2 - v1))
            return (
              <rect
                key={i}
                x={x(i) - (width / n) * 0.35}
                width={Math.max(0.5, (width / n) * 0.75)}
                y={v2 - bh}
                height={bh}
                fill={cl >= (line ? (i ? rows[i - 1][2] : base) : op) ? rising : falling}
                opacity=".85"
              />
            )
          })}
          {active && (
            <g stroke="#8b83a0" strokeDasharray="3 2">
              <path d={`M${x(ix)} 0 V${v2}M0 ${y(c)} H${w}`} />
              <circle cx={x(ix)} cy={y(c)} r="4" stroke="white" fill="#6d4bd8" />
            </g>
          )}
        </svg>
        {active && (
          <div className="chart-tip" style={ix < n / 2 ? { right: 8 } : { left: 8 }}>
            <b>{stamp}</b>
            <div>
              {line ? '价格' : '收盘'} <strong className={color(c - base)}>{price(q, c)}</strong>
            </div>
            {!line && (
              <>
                开盘 {price(q, o)}
                <br />
                最高 {price(q, hi)}
                <br />
                最低 {price(q, lo)}
                <br />
              </>
            )}
            成交量 {amount(v)}
            {q.unit}
          </div>
        )}
      </div>
    </>
  )
}
export default function Chart({
  q,
  view,
  patch,
  revision,
}: {
  q: Quote
  view: View
  patch: (v: Partial<View>) => void
  revision: number
}) {
  const [menu, setMenu] = useState(''),
    [full, maximize] = useState(false),
    [limit, zoom] = useState(78)
  const res = useData<ChartData>(`chart/${q.symbol}/${view.period}`, revision)
  const candles = !['minute', 'five'].includes(view.period)
  useEffect(() => {
    const exit = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        maximize(false)
        setMenu('')
      }
    }
    window.addEventListener('keydown', exit)
    return () => window.removeEventListener('keydown', exit)
  }, [])
  const select = (period: string) => {
    patch({ period })
    setMenu('')
  }
  return (
    <div className={'chart ' + (full ? 'full' : '')}>
      <div className="period-bar">
        {Object.keys(periods)
          .slice(0, 5)
          .map((k) => (
            <button key={k} className={k === view.period ? 'active' : ''} onClick={() => select(k)}>
              {periods[k]}
            </button>
          ))}
        <button
          className={['quarter', 'year'].includes(view.period) ? 'active' : ''}
          onClick={() => setMenu(menu === 'time' ? '' : 'time')}
        >
          {['quarter', 'year'].includes(view.period) ? periods[view.period] : '更多'}
          <ChevronDown size={12} />
        </button>
        <div className="spacer" />
        {candles && (
          <>
            <button title="缩小" disabled={limit >= 320} onClick={() => zoom(Math.min(320, limit + 32))}>
              <Minus size={15} />
            </button>
            <button title="放大" disabled={limit <= 24} onClick={() => zoom(Math.max(24, limit - 32))}>
              <Plus size={15} />
            </button>
            <button title="均线设置" onClick={() => setMenu(menu === 'ma' ? '' : 'ma')}>
              <Settings2 size={15} />
            </button>
          </>
        )}
        <button title={full ? '退出全屏' : '全屏图表'} onClick={() => maximize(!full)}>
          {full ? <Minimize2 size={15} /> : <Maximize2 size={15} />}
        </button>
        {menu && (
          <div className="popup">
            {menu === 'time'
              ? ['quarter', 'year'].map((p) => (
                  <button key={p} onClick={() => select(p)}>
                    {periods[p]}
                  </button>
                ))
              : maValues.map((k) => (
                  <label key={k}>
                    <input
                      type="checkbox"
                      checked={view.mas.includes(k)}
                      onChange={(e) =>
                        patch({
                          mas: e.target.checked
                            ? [...view.mas, k].sort((a, b) => a - b)
                            : view.mas.filter((a) => a !== k),
                        })
                      }
                    />
                    MA{k}
                  </label>
                ))}
            <button className="link" onClick={() => setMenu('')}>
              关闭
            </button>
          </div>
        )}
      </div>
      {res.data ? (
        <>
          <div className="market-time">
            <span>
              <i />
              {res.data.status} · {q.time.slice(5)}
            </span>
            <span>
              单位：{({ HKD: '港元', CNY: '元', USD: '美元' } as Record<string, string>)[q.currency] || q.currency}
            </span>
          </div>
          <Plot data={res.data} view={view} limit={limit} q={q} />
          <Credit data={res.data} />
        </>
      ) : (
        <Pending {...res} />
      )}
    </div>
  )
}
