import { useState } from 'react'
import {
  Banknote,
  Bell,
  BookOpen,
  BriefcaseBusiness,
  Building2,
  CalendarDays,
  CandlestickChart,
  ChartNoAxesCombined,
  ChevronRight,
  CircleDollarSign,
  Coins,
  Earth,
  FileText,
  FolderOpen,
  Gem,
  GraduationCap,
  HandCoins,
  Landmark,
  Leaf,
  Library as LibraryIcon,
  LineChart,
  LockKeyhole,
  MessagesSquare,
  Newspaper,
  Plus,
  Search,
  ShieldCheck,
  Star,
  Trash2,
  Upload,
  Users,
  Wallet,
} from 'lucide-react'
import {
  api,
  color,
  Credit,
  Link,
  Modal,
  Pending,
  percent,
  price,
  Table,
  ticker,
  type Doc,
  type Prices,
  type Source,
  type TableData,
  useData,
} from './shared'
import { formats, useApp } from './workspace'
import { NewsList } from './stock'

const categories = [
  ['stock', '股票数据库', '行情财报 · 股东与回购 · WeStock', CandlestickChart],
  ['fund', '基金数据库', '基金净值 · 业绩表现 · 持仓配置', HandCoins],
  ['wealth', '理财数据库', '产品档案 · 单位净值 · 收益表现', Wallet],
  ['indices', '大盘数据库', '指数涨跌 · 行业分布 · 成分权重', FolderOpen],
  ['sector', '板块数据库', '涨跌排行 · 产业链条 · 行业研报', BriefcaseBusiness],
  ['bond', '债券数据库', '中美国债 · 利差 · 可转债行情', Landmark],
  ['macro', '宏观数据库', '居民消费价格 · M0 / M1 / M2', Building2],
  ['forex', '外汇数据库', '外汇报价 · 参考汇率 · 按日查询', Earth],
  ['commodity', '大宗商品数据库', '品牌金价 · 现货报价 · 历史行情', Gem],
  ['futures', '期货数据库', '合约行情 · 持仓增减 · 仓单日报', CircleDollarSign],
  ['news', '财经资讯', '公司新闻 · 行业动态 · 市场要闻', Newspaper],
  ['tools', '公共工具', '交易日历 · 休市安排 · 市场筛选', CalendarDays],
  ['option', '期权数据库', '期权行情 · 成交持仓 · 交易规则', Coins],
  ['esg', 'ESG数据库', '华证 · MSCI · 环境社会治理评分', Leaf],
  ['wechat', '微信公众号', '财经文章 · 视频内容 · 互动热度', MessagesSquare],
  ['watch', '我的自选股', '自选分组 · 持仓记录', Star],
  ['subscriptions', '我关注的公众号', '订阅号文章 · 历史检索', Bell],
  ['reports', '我的研报库', '上传研报 · 收藏文档 · 投研笔记', GraduationCap],
] as const
const groups = ['全部', '官方', '自定义']
const group = (i: number) => (i < 15 ? 1 : 2)
const tones = [
  'red',
  'orange',
  'orange',
  'blue',
  'blue',
  'green',
  'green',
  'green',
  'red',
  'red',
  'blue',
  'orange',
  'red',
  'orange',
  'green',
  'red',
  'green',
  'purple',
]
function Dataset({ id, initialCode }: { id: string; initialCode: string }) {
  const [code, lookup] = useState(initialCode)
  const [page, change] = useState(1)
  const fund = id === 'fund'
  const path = fund && code ? 'fund/' + code : `data/${id}?page=${page}&code=${encodeURIComponent(code)}`
  const res = useData<TableData>(path)
  return (
    <>
      {(fund || id === 'holders' || id === 'repurchase') && (
        <form
          className="row"
          onSubmit={(e) => {
            e.preventDefault()
            lookup(String(new FormData(e.currentTarget).get('code')).trim())
          }}
        >
          <input
            name="code"
            className="field"
            defaultValue={initialCode}
            inputMode="numeric"
            pattern="[0-9]{6}"
            placeholder={fund ? '输入六位开放式基金代码' : '六位 A 股代码，留空看市场样本'}
          />
          <button className="solid">{fund ? '查询净值' : '查询'}</button>
        </form>
      )}
      {res.data?.pages && (
        <div className="row pagination">
          <button className="outline" disabled={page === 1} onClick={() => change(page - 1)}>
            上一页
          </button>
          <span>
            第 {page} / {res.data.pages} 页
          </span>
          <button className="outline" disabled={page >= res.data.pages} onClick={() => change(page + 1)}>
            下一页
          </button>
        </div>
      )}
      {res.data ? <Table key={path} data={res.data} /> : <Pending {...res} />}
      {page > 1 && res.error && (
        <button className="outline" onClick={() => change(1)}>
          返回首页
        </button>
      )}
    </>
  )
}

function WeStock() {
  const a = useApp()
  const [kind, select] = useState('rating')
  const [pending, wait] = useState(false)
  const [message, notify] = useState('')
  const [result, show] = useState<Source & { title: string; text: string }>()
  async function run(check: boolean) {
    wait(true)
    show(undefined)
    notify('')
    try {
      if (check) notify((await api<{ status: string }>('westock', { kind: 'status' })).status)
      else show(await api('westock', { kind, symbol: a.w.symbol }))
    } catch (e) {
      notify((e as Error).message)
    } finally {
      wait(false)
    }
  }
  return (
    <div className="westock">
      <div className="row">
        <b>腾讯自选股 · WeStock Data</b>
        <span className="muted">{a.providers?.westock ? '已检测到 CLI' : '未检测到 CLI'}</span>
      </div>
      <p>
        请在运行 OpenFin 的系统账号下，按{' '}
        <Link url="https://skillhub.cn/skills/tencent-adm/westock-data">腾讯发布页</Link> 安装 CLI 并加入
        PATH。终端运行 <code>westock auth status</code>，如需授权，用系统浏览器打开返回的链接，运行{' '}
        <code>westock auth fetch --wait 300</code> 并在 5 分钟内扫码确认。完成后刷新本页。
      </p>
      <p className="muted">
        凭证由本机 CLI 管理，请勿在对话中粘贴密钥。仅手动查询或明确要求 Agent 使用 WeStock
        时调用，结果不进入公共缓存或外部模型。
      </p>
      <div className="row">
        <button className="outline" disabled={pending} onClick={() => run(true)}>
          检查授权
        </button>
        <select
          aria-label="WeStock 数据类型"
          className="field"
          value={kind}
          disabled={pending}
          onChange={(e) => {
            select(e.target.value)
            show(undefined)
            notify('')
          }}
        >
          {Object.entries(a.providers?.queries || {}).map(([k, name]) => (
            <option key={k} value={k}>
              {name}
            </option>
          ))}
        </select>
        <button className="solid" disabled={pending || !a.providers?.westock} onClick={() => run(false)}>
          查询 {ticker(a.w.symbol)}
        </button>
      </div>
      {pending && <p>正在调用本机 CLI…</p>}
      {message && <p role="status">{message}</p>}
      {result && (
        <>
          <p>{result.title} · 以原表日期和币种为准</p>
          <pre>{result.text}</pre>
          <Credit data={result} />
        </>
      )}
    </div>
  )
}

function DataSeries({ parent, selected, code }: { parent: string; selected: string; code: string }) {
  const a = useApp()
  const [id, pick] = useState(selected)
  const items = a.providers?.series.filter((s) => s.parent === parent) || []
  if (parent === 'stock') {
    items.unshift({ id: 'stock', label: '行情与财报', parent })
    items.push({ id: 'westock', label: 'WeStock · 需授权', parent })
  }
  return (
    <>
      {items.length > 1 && (
        <div className="filters series">
          {items.map((item) => (
            <button key={item.id} className={id === item.id ? 'active' : ''} onClick={() => pick(item.id)}>
              {item.label}
            </button>
          ))}
        </div>
      )}
      {id === 'westock' ? (
        <WeStock />
      ) : id === 'stock' ? (
        <>
          <p>
            已接入腾讯证券报价、分时与 K
            线，以及部分标的财务、滚动估值和港股通持股变化。持股变动并非全市场资金净流向。
          </p>
          <button className="solid" onClick={() => a.open(a.w.symbol)}>
            查看 {a.q?.name} 行情
          </button>
        </>
      ) : (
        <Dataset key={id} id={id} initialCode={id === selected ? code : ''} />
      )}
    </>
  )
}
function Indices() {
  const a = useApp(),
    res = useData<Prices>('quotes?symbols=indices', a.rev)
  return res.data ? (
    <>
      <div className="index-grid">
        {res.data.items.map((i) => (
          <button key={i.symbol} onClick={() => a.open(i.symbol)}>
            <span>{i.name}</span>
            <b className={color(i.pct)}>{price(i, i.price)}</b>
            <strong className={color(i.pct)}>{percent(i.pct)}</strong>
            <small>{i.time.slice(5, 16)}</small>
          </button>
        ))}
      </div>
      <Credit data={res.data} />
    </>
  ) : (
    <Pending {...res} />
  )
}
export function Catalog() {
  const a = useApp(),
    [filter, change] = useState(0),
    [query, search] = useState('')
  const [, dataset, code = ''] = a.modal.startsWith('dataset:') ? a.modal.split(':') : []
  const series = a.providers?.series || []
  const parent = series.find((s) => s.id === dataset)?.parent ?? dataset
  const selected = categories.findIndex(([id]) => id === parent)
  const matches = categories
    .map((_, i) => i)
    .filter(
      (i) =>
        (!filter || group(i) === filter) &&
        [
          ...categories[i].slice(0, 3),
          ...series.filter((s) => s.parent === categories[i][0]).map((s) => s.label),
        ]
          .join('')
          .toLowerCase()
          .includes(query.trim().toLowerCase()),
    )
  const key = categories[selected]?.[0],
    available = group(selected) === 1 && key !== 'wechat'
  const card = (i: number) => {
    const [id, name, desc, Icon] = categories[i],
      g = group(i)
    return (
      <button
        key={id}
        className="category"
        onClick={() => a.show('dataset:' + id)}
      >
        <span className={'category-icon ' + tones[i]}>
          <Icon size={20} />
        </span>
        <span>
          <b>
            {name}
            {g === 1 ? (
              id === 'wechat' ? (
                <LockKeyhole size={13} />
              ) : a.blocked.includes(id) ? (
                <small>未开启</small>
              ) : (
                <ShieldCheck size={14} color="#40ba7c" />
              )
            ) : (
              <small>自定义</small>
            )}
          </b>
          <p>{desc}</p>
        </span>
        <ChevronRight size={16} />
      </button>
    )
  }
  return (
    <main className="page catalog">
      <div className="page-heading">
        <h1>数据分类</h1>
        <label className="search">
          <Search size={15} />
          <input placeholder="搜索名称或数据内容" value={query} onChange={(e) => search(e.target.value)} />
        </label>
      </div>
      <p className="muted">已开启的数据由 OpenFin 按问题调用 · 点击查看实际覆盖范围</p>
      <div className="filters">
        {groups.map((name, i) => (
          <button key={name} className={filter === i ? 'active' : ''} onClick={() => change(i)}>
            {name} <span>{categories.filter((_, j) => !i || group(j) === i).length}</span>
          </button>
        ))}
      </div>
      <div className="catalog-grid">{matches.map(card)}</div>
      {!matches.length && <p className="empty">没有匹配的数据分类</p>}
      {selected >= 0 && (
        <Modal title={categories[selected][1]} close={a.close} wide>
          {available ? (
            <>
              <div className="row permission">
                <span>允许 Agent 按需查询此类公开数据</span>
                <input
                  aria-label="允许 Agent 调用"
                  type="checkbox"
                  checked={!a.blocked.includes(key)}
                  onChange={(e) =>
                    a.block(e.target.checked ? a.blocked.filter((k) => k !== key) : [...a.blocked, key])
                  }
                />
              </div>
              {key === 'news' ? (
                <NewsList symbol={a.w.symbol} />
              ) : key === 'indices' ? (
                <Indices />
              ) : (
                <DataSeries key={dataset} parent={key} selected={dataset} code={code} />
              )}
            </>
          ) : group(selected) === 2 || key === 'wechat' ? (
            <>
              <p>
                {key === 'watch'
                  ? '自选、分组和持仓保存在本浏览器。'
                  : key === 'reports'
                    ? '可导入文档、手动记录或收藏助手回复。'
                    : '未连接微信私有数据，可手动导入获授权的文章，再在知识库检索。'}
              </p>
              <button className="solid" onClick={() => a.navigate(key === 'watch' ? 'stock' : 'library')}>
                前往{key === 'watch' ? '我的个股' : '知识库'}
              </button>
            </>
          ) : null}
        </Modal>
      )}
    </main>
  )
}
export function Library() {
  const a = useApp(),
    [scope, tab] = useState('全部'),
    [query, search] = useState(''),
    [doc, read] = useState<Doc | null>(null),
    [create, edit] = useState(false)
  const filtered = a.docs.filter(
    (d) =>
      (scope === '全部' || d.type === scope) &&
      (d.title + d.text).toLowerCase().includes(query.trim().toLowerCase()),
  )
  return (
    <main className="page">
      <div className="page-heading">
        <h1>知识库</h1>
        <div className="row">
          <button className="outline" onClick={() => edit(true)}>
            <Plus size={15} />
            新建文档
          </button>
          <label className="solid">
            <Upload size={15} />
            上传研报
            <input
              type="file"
              hidden
              accept={formats}
              onChange={(e) => {
                const f = e.target.files?.[0]
                if (f) a.upload(f)
                e.target.value = ''
              }}
            />
          </label>
        </div>
      </div>
      <p className="muted">
        本地解析，文字仅保存在本浏览器，手动引用后助手才可读取片段。支持文字版 PDF 前 40 页、Office
        新格式、文本、文本 ZIP 和 PNG、JPEG、WebP 图片。单文件小于 8 MB，图片识别结果请核对原图。
      </p>
      <label className="search">
        <Search size={16} />
        <input placeholder="搜索标题或正文" value={query} onChange={(e) => search(e.target.value)} />
      </label>
      <div className="filters">
        {['全部', '研报', '公众号', '笔记'].map((t) => (
          <button key={t} onClick={() => tab(t)} className={scope === t ? 'active' : ''}>
            {t}
          </button>
        ))}
      </div>
      <div className="docs">
        {filtered.map((d) => (
          <button key={d.id} className="card" onClick={() => read(d)}>
            <FileText size={20} />
            <h3>{d.title}</h3>
            <p>{d.text.slice(0, 110)}</p>
            <small>
              {d.type}　{d.symbol ? ticker(d.symbol) : ''}　{d.date}
            </small>
          </button>
        ))}
      </div>
      {!filtered.length && (
        <div className="empty library-empty">
          <LibraryIcon size={38} />
          <h2>{a.docs.length ? '没有匹配的资料' : '建立你的研究资料库'}</h2>
          <p>导入研报、公众号文章或个股笔记，把需要的片段交给助手解读。</p>
        </div>
      )}
      {doc && (
        <Modal title={doc.title} close={() => read(null)} wide>
          <div className="row">
            <button className="solid" onClick={() => a.discuss(doc.text)}>
              <BookOpen size={15} />
              引用前 3000 字
            </button>
            <button
              className="outline"
              onClick={() => {
                a.documents(a.docs.filter((d) => d.id !== doc.id))
                read(null)
              }}
            >
              <Trash2 size={14} />
              删除
            </button>
          </div>
          <p className="prose">{doc.text}</p>
        </Modal>
      )}
      {create && (
        <Modal title="新建文档" close={() => edit(false)}>
          <form
            className="form"
            onSubmit={(e) => {
              e.preventDefault()
              const data = new FormData(e.currentTarget),
                kind = data.get('kind') as Doc['type']
              a.addDoc(
                String(data.get('title')),
                String(data.get('body')),
                kind,
                kind === '笔记' ? a.w.symbol : undefined,
              )
              edit(false)
              tab('全部')
            }}
          >
            <select name="kind">
              <option>研报</option>
              <option>公众号</option>
              <option>笔记</option>
            </select>
            <input required maxLength={100} name="title" placeholder="标题" />
            <textarea rows={8} required maxLength={100000} name="body" placeholder="粘贴获授权的正文" />
            <button className="solid">保存到知识库</button>
          </form>
        </Modal>
      )}
    </main>
  )
}
