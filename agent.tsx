import { useEffect, useRef, useState } from 'react'
import {
  ArrowUp,
  BookmarkPlus,
  ChartNoAxesCombined,
  Check,
  ChevronDown,
  ChevronRight,
  CircleStop,
  Copy,
  Cpu,
  FilePlus2,
  History,
  Mic,
  Newspaper,
  PanelRightClose,
  Plus,
  ShieldAlert,
  Sparkles,
  SquarePen,
  WandSparkles,
  X,
} from 'lucide-react'
import { Link, Logo, ticker } from './shared'
import { copy, formats, useApp } from './workspace'

function Composer() {
  const a = useApp()
  const [listening, listen] = useState(false)
  const file = useRef<HTMLInputElement>(null)
  const editor = useRef<HTMLTextAreaElement>(null)
  const mic = useRef<{ stop: () => void } | null>(null)
  const [extras, menu] = useState(false)
  useEffect(() => {
    if (a.excerpt) editor.current?.focus()
  }, [a.excerpt])
  useEffect(() => () => mic.current?.stop(), [])
  function voice() {
    if (listening) {
      mic.current?.stop()
      return
    }
    const browser = window as any
    const Speech = browser.SpeechRecognition || browser.webkitSpeechRecognition
    if (!Speech) {
      a.notify('当前浏览器不支持语音输入')
      return
    }
    const recog = new Speech()
    mic.current = recog
    recog.lang = 'zh-CN'
    recog.onresult = (e: any) => a.write((p) => p + e.results[0][0].transcript)
    recog.onend = () => listen(false)
    recog.onerror = () => {
      listen(false)
      a.notify('语音输入不可用，请检查浏览器权限')
    }
    try {
      recog.start()
      listen(true)
    } catch {
      a.notify('启动语音输入失败')
    }
  }
  return (
    <div className="composer-area">
      <div className="composer">
        {a.excerpt && (
          <div className="attachment">
            <div>
              <b>随问题发送 · {a.excerpt.length} 字</b>
              <p>{a.excerpt}</p>
            </div>
            <button title="移除引用" onClick={() => a.attach('')}>
              <X size={14} />
            </button>
          </div>
        )}
        <textarea
          ref={editor}
          aria-label="问 OpenFin"
          placeholder={listening ? '请说话…' : '问 OpenFin，或让它操作工作台…'}
          value={a.prompt}
          maxLength={2000}
          onChange={(e) => a.write(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault()
              a.send()
            }
          }}
        />
        <div className="composer-tools">
          <input
            ref={file}
            type="file"
            accept={formats}
            hidden
            onChange={(e) => {
              const f = e.target.files?.[0]
              if (f) a.upload(f, true)
              e.target.value = ''
            }}
          />
          <button title="添加附件或引用" className="add" onClick={() => menu(!extras)}>
            <Plus size={17} />
          </button>
          {extras && (
            <div className="popup extras">
              <button
                onClick={() => {
                  file.current?.click()
                  menu(false)
                }}
              >
                <FilePlus2 size={15} />
                上传文档或图片
              </button>
              <button
                onClick={() => {
                  a.show('excerpt')
                  menu(false)
                }}
              >
                <BookmarkPlus size={15} />
                引用知识库
              </button>
              <button
                onClick={() => {
                  a.show('settings')
                  menu(false)
                }}
              >
                <Cpu size={15} />
                模型与权限
              </button>
            </div>
          )}
          <button className="mode" onClick={() => a.show('settings')}>
            <Sparkles size={13} />
            {a.model || '本地 Agent'}
            <ChevronDown size={12} />
          </button>
          <div className="spacer" />
          <button
            title={listening ? '结束语音' : '开始语音输入'}
            onClick={voice}
            className={listening ? 'up' : ''}
          >
            <Mic size={18} />
          </button>
          {a.busy ? (
            <button className="send" title="停止" onClick={a.stop}>
              <CircleStop size={18} />
            </button>
          ) : (
            <button
              className="send"
              title="发送"
              disabled={!a.prompt.trim()}
              onClick={() => {
                menu(false)
                a.send()
              }}
            >
              <ArrowUp size={18} />
            </button>
          )}
        </div>
      </div>
      <small>内容由 AI 或本地工具生成，不构成投资建议</small>
    </div>
  )
}

export default function Agent() {
  const a = useApp(),
    primary = a.w.page === 'chat'
  const name = a.q?.name || ticker(a.w.symbol)
  const bottom = useRef<HTMLDivElement>(null)
  const [actions, toggle] = useState(false)
  useEffect(() => {
    bottom.current?.scrollIntoView({ block: 'end' })
  }, [a.messages.length, a.busy, a.sid])
  const prompts = actions
    ? ([
        ['切换周K，显示 MA20，展开行情', ChartNoAxesCombined],
        ['按涨跌幅降序排列我的自选', WandSparkles],
        ['切换日K，显示 MA60，保存为趋势视图', BookmarkPlus],
      ] as const)
    : ([
        [`${name}近期有哪些核心催化和最新动态？`, Newspaper],
        [`拆解${name}最新的财务质量与估值水位`, ChartNoAxesCombined],
        [`${name}的主要风险和跟踪指标是什么？`, ShieldAlert],
      ] as const)
  return (
    <section className={'agent ' + (primary ? 'primary' : '')}>
      <header className="agent-head">
        <Sparkles className="purple" size={18} fill="#e2d8ff" />
        <b>{primary ? '主对话' : 'OpenFin 助手'}</b>
        <span className="spacer" />
        <button title="历史对话" onClick={() => a.show('history')}>
          <History size={17} />
        </button>
        <button title="新建对话" onClick={() => a.start()}>
          <SquarePen size={17} />
        </button>
        {!primary && (
          <button
            title="收起对话面板"
            onClick={() => {
              a.hide(true)
              a.drawer('')
            }}
          >
            <PanelRightClose size={17} />
          </button>
        )}
      </header>
      {!a.messages.length ? (
        <div className="welcome">
          <div>
            <img src="/orbit.svg" alt="OpenFin" />
            <h2>Hi，今天想研究点什么？</h2>
            <div className="prompts">
              {prompts.map(([t, Icon], i) => (
                <button key={t} onClick={() => a.send(t)}>
                  <Icon size={17} className={'suggest-icon i' + i} />
                  <span>{t}</span>
                  <ChevronRight size={15} />
                </button>
              ))}
            </div>
            <button className="change-prompts" onClick={() => toggle(!actions)}>
              <WandSparkles size={14} />
              {actions ? '看看研究问题' : '试试操作工作台'}
            </button>
          </div>
        </div>
      ) : (
        <div className="conversation">
          <div>
            {a.messages.map((m, i) => (
              <article key={i}>
                <div className="user-msg">{m.question}</div>
                <div className="bot-heading">
                  <Logo />
                  OpenFin <small>{ticker(m.symbol)}</small>
                </div>
                {m.reply ? (
                  <>
                    <div className="steps">
                      {m.reply.steps.map((k) => (
                        <small key={k}>
                          <Check size={12} />
                          {k}
                        </small>
                      ))}
                    </div>
                    <div className="answer">{m.reply.answer}</div>
                    {!!m.reply.actions.length && (
                      <div className="action-list">
                        {m.reply.actions.map((item, j) => (
                          <span key={j}>
                            <Check size={13} />
                            {item.label}
                          </span>
                        ))}
                      </div>
                    )}
                    {!!m.reply.sources.length && (
                      <details>
                        <summary>溯源 · {m.reply.sources.length} 条</summary>
                        {m.reply.sources.map((s, j) => (
                          <Link key={j} url={s.url}>
                            {s.title}
                          </Link>
                        ))}
                      </details>
                    )}
                    <div className="row">
                      <button title="复制回答" onClick={() => copy(m.reply!.answer, a.notify)}>
                        <Copy size={14} />
                      </button>
                      <button
                        title="存为笔记"
                        onClick={() => {
                          a.addDoc(
                            m.question,
                            m.reply!.answer,
                            '笔记',
                            (m.reply!.actions.find((x) => x.kind === 'stock')?.value as string) || m.symbol,
                          )
                          a.notify('已存为个股笔记')
                        }}
                      >
                        <BookmarkPlus size={15} />
                      </button>
                      <small>{m.reply.model}</small>
                    </div>
                  </>
                ) : m.error ? (
                  <div className="muted">
                    {m.error}{' '}
                    <button className="link" onClick={() => a.send(m.question)}>
                      重试
                    </button>
                  </div>
                ) : (
                  <div className="muted">{a.busy ? '正在查询并核对来源…' : '会话已中断'}</div>
                )}
              </article>
            ))}
            <div ref={bottom} />
          </div>
        </div>
      )}
      <Composer />
    </section>
  )
}
