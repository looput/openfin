import { createContext, useContext, useEffect, useRef, useState } from 'react'
import {
  api,
  apply,
  initial,
  now,
  uid,
  useData,
  useStored,
  type Doc,
  type Holding,
  type Message,
  type Prices,
  type Reply,
  type Session,
  type Workspace,
} from './shared'

export function useController() {
  const [w, set] = useStored('workspace', initial)
  const [docs, documents] = useStored<Doc[]>('docs', [])
  const [blocked, block] = useStored<string[]>('blocked', [])
  const [positions, holdings] = useStored<Record<string, Holding>>('holdings', {})
  const [sessions, saveSessions] = useStored<Session[]>('sessions', [])
  const [sid, session] = useStored('session', uid())
  const [left, collapse] = useStored('compact', false)
  const [right, hide] = useStored('hideChat', false)
  const [panel, drawer] = useState('')
  const [modal, show] = useState('')
  const [rev, refresh] = useState(0)
  const [excerpt, attach] = useState('')
  const [prompt, write] = useState('')
  const [busy, thinking] = useState(false)
  const [useModel, enable] = useStored('useModel', false)
  const [toast, notify] = useState('')
  const [group, filter] = useState('')
  const [mobile, small] = useState(window.innerWidth <= 900)
  const pending = useRef<AbortController | null>(null)
  const status = useData<{
    model: string | null
    westock: boolean
    queries: Record<string, string>
    series: { id: string; parent: string; label: string }[]
  }>('status')
  const model = useModel ? status.data?.model : null
  const symbols = Array.from(new Set([...w.watch, w.symbol]))
  const prices = useData<Prices>('quotes?symbols=' + symbols.join(','), rev)
  const quotes = prices.data?.items || []
  const q = quotes.find((i) => i.symbol === w.symbol)
  const messages = sessions.find((s) => s.id === sid)?.messages ?? []
  const patch = (change: Partial<Workspace>) => set((prev) => ({ ...prev, ...change }))
  const close = () => show('')
  const navigate = (page: string) => {
    drawer('')
    close()
    patch({ page })
  }
  const open = (symbol: string, tab = 'quote') => {
    drawer('')
    close()
    patch({ symbol, page: 'stock', tab })
  }
  const toggle = (symbol: string) => {
    const removing = w.watch.includes(symbol)
    if (!removing && w.watch.length >= 45) {
      notify('自选列表已满（45 支）')
      return
    }
    patch({ watch: removing ? w.watch.filter((s) => s !== symbol) : [symbol, ...w.watch] })
    notify(removing ? '已移出自选' : '已加入自选')
  }
  const chat = () => {
    hide(false)
    if (mobile) drawer('agent')
  }
  const start = (id = uid()) => {
    session(id)
    write('')
    attach('')
    close()
    drawer('')
    if (w.page === 'stock') chat()
    else navigate('chat')
  }
  const addDoc = (title: string, text: string, type: Doc['type'], symbol?: string) => {
    const doc = { id: uid(), title: title.trim(), text: text.trim(), type, date: now(), symbol }
    documents((old) => [doc, ...old])
    return doc
  }
  const discuss = (text: string, question = '请解读这段原文，提炼核心信息') => {
    attach(text.slice(0, 3000))
    write(question)
    close()
    drawer('')
    if (w.page === 'stock') chat()
    else navigate('chat')
  }
  const upload = async (file: File, asAttachment = false) => {
    const form = new FormData()
    form.append('file', file)
    try {
      notify('正在提取文档文字…')
      const { text, truncated } = await api<{ text: string; truncated: boolean }>('document', form)
      if (asAttachment) attach(text.slice(0, 3000))
      else addDoc(file.name, text, '研报')
      notify(
        asAttachment
          ? '已附加前 3000 字以内的文本'
          : truncated
            ? '已存入知识库（前 10 万字）'
            : '已存入知识库',
      )
    } catch (e) {
      notify((e as Error).message)
    }
  }
  const send = async (question = prompt) => {
    if (busy || !question.trim()) return
    const message: Message = { question: question.trim(), symbol: w.symbol }
    function save(m: Message) {
      saveSessions((old) =>
        [{ id: sid, messages: [...messages, m].slice(-50) }, ...old.filter((s) => s.id !== sid)].slice(0, 30),
      )
    }
    save(message)
    thinking(true)
    write('')
    attach('')
    const controller = new AbortController()
    pending.current = controller
    try {
      const reply = await api<Reply>(
        'agent',
        {
          message: message.question,
          symbol: w.symbol,
          period: w.period,
          blocked,
          excerpt,
          useModel: !!model,
        },
        controller.signal,
      )
      const restore = reply.actions.find((action) => action.kind === 'restore')
      if (restore && !Object.hasOwn(w.views, String(restore.value)))
        throw Error('本地未找到该视图，请检查名称')
      const next = apply(w, reply.actions)
      if (reply.actions.some((action) => action.kind === 'watch') && !next.watch.includes(next.symbol))
        throw Error('自选列表已满，未执行操作')
      if (reply.actions.length) {
        if (next.page === 'stock') hide(false)
        if (mobile || next.page !== 'stock') drawer('')
        for (const action of reply.actions) {
          if (action.kind === 'dataset') show('dataset:' + action.value)
          if (action.kind === 'note')
            addDoc(String(action.value).slice(0, 26), String(action.value), '笔记', next.symbol)
        }
        set((prev) => apply({ ...prev, symbol: w.symbol }, reply.actions))
        notify(reply.actions.map((a) => a.label).join(' · '))
      }
      save({ ...message, reply })
    } catch (e) {
      save({ ...message, error: controller.signal.aborted ? '已停止' : (e as Error).message })
    } finally {
      pending.current = null
      thinking(false)
    }
  }
  const stop = () => pending.current?.abort()
  useEffect(() => {
    if (!toast) return
    const t = window.setTimeout(() => notify(''), 3100)
    return () => clearTimeout(t)
  }, [toast])
  useEffect(() => {
    const onSize = () => small(window.innerWidth <= 900)
    const full = () => notify('浏览器存储空间不足，新内容未保存，请清理旧文档')
    window.addEventListener('resize', onSize)
    window.addEventListener('storage-full', full)
    return () => {
      window.removeEventListener('resize', onSize)
      window.removeEventListener('storage-full', full)
    }
  }, [])
  useEffect(() => {
    if (!prices.data || prices.data.stale) return
    const hit = prices.data.items.filter((item) =>
      (w.monitors[item.symbol] || []).some((v) =>
        v[0] === '>' ? item.price > Number(v.slice(1)) : item.price < Number(v.slice(1)),
      ),
    )
    if (hit.length) notify('达到观察条件：' + hit.map((i) => i.name).join('、'))
  }, [prices.data])
  return {
    w,
    patch,
    prices,
    q,
    quotes,
    rev,
    refresh,
    docs,
    documents,
    positions,
    holdings,
    blocked,
    block,
    group,
    filter,
    sessions,
    sid,
    messages,
    start,
    send,
    stop,
    busy,
    excerpt,
    attach,
    prompt,
    write,
    model,
    available: status.data?.model,
    providers: status.data,
    enable,
    modal,
    show,
    close,
    panel,
    drawer,
    left,
    collapse,
    right,
    hide,
    chat,
    navigate,
    open,
    toggle,
    addDoc,
    upload,
    discuss,
    toast,
    notify,
    mobile,
  }
}
export const Context = createContext<ReturnType<typeof useController> | null>(null)
export const useApp = () => useContext(Context)!
export const formats = '.txt,.md,.csv,.json,.pdf,.docx,.xlsx,.pptx,.zip,.png,.jpg,.jpeg,.webp'
export async function copy(text: string, notify: (message: string) => void) {
  try {
    await navigator.clipboard.writeText(text)
    notify('已复制')
  } catch {
    notify('无法访问剪贴板，请手动复制')
  }
}
