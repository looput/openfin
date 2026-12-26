"""页面级数据获取：内置浏览器打开金融网站，提取正文/链接/表格行/截图。

移植自 FinPilot 的浏览器探索能力（Playwright + SSRF 防护 + 会话保持）。
Playwright 为可选依赖：未安装时接口如实报错，不影响其他功能。
浏览器优先用本机 Chrome（channel=chrome），可用 OPENFIN_CHROME 指定可执行文件，
或 OPENFIN_CHROMIUM 使用 Playwright 自带 Chromium。
"""
import base64
import ipaddress
import os
import socket
import threading
import time
from urllib.parse import urlparse

_lock = threading.Lock()
_browser = None
_playwright = None
_sessions = {}
SESSION_TTL = 600
MAX_SESSIONS = 6

EXTRACT_JS = """() => {
  const links = Array.from(document.links)
    .filter(a => /^https?:/.test(a.href) && a.textContent?.trim())
    .slice(0, 500)
    .map(a => [a.textContent.trim().slice(0, 100), a.href]);
  const rows = Array.from(document.querySelectorAll('tr,[role=row]'))
    .filter(e => e.getBoundingClientRect().height > 0 && !e.querySelector('tr'))
    .slice(0, 300)
    .map(e => Array.from(e.children).slice(0, 20)
      .map(c => (c.innerText || '').trim().slice(0, 120)))
    .filter(a => a.length > 1 && a.some(Boolean));
  return {
    title: document.title,
    url: location.href,
    text: (document.body?.innerText || '').slice(0, 60000),
    links, rows,
    search: !!document.querySelector(
      'input[type=search],input[type=text],input[placeholder],textarea,[contenteditable=true]'),
  };
}"""


def _safe_url(url):
    try:
        u = urlparse(url)
        if u.scheme not in ('http', 'https') or u.port or u.username or u.password:
            return False
        infos = socket.getaddrinfo(u.hostname, None)
        if not infos:
            return False
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_global:
                continue
            # 仅测试环境：fake-IP 代理 DNS 把公网域名解析到 198.18.0.0/15
            if os.getenv('OPENFIN_ALLOW_FAKEIP') == '1' and \
                    ip in ipaddress.ip_network('198.18.0.0/15'):
                continue
            return False
        return True
    except Exception:
        return False


def _launch():
    global _browser, _playwright
    if _browser is not None:
        return _browser
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise ValueError('页面获取需要 Playwright：pip install playwright 后重启服务')
    _playwright = sync_playwright().start()
    exe = os.getenv('OPENFIN_CHROME')
    env = {k: v for k, v in os.environ.items()
           if k.lower() not in ('http_proxy', 'https_proxy', 'all_proxy')}
    kwargs = {'headless': True, 'env': env,
              'args': ['--disable-gpu', '--disable-dev-shm-usage', '--no-proxy-server']}
    if exe:
        kwargs['executable_path'] = exe
    elif os.getenv('OPENFIN_CHROMIUM'):
        pass  # Playwright 自带 Chromium
    else:
        kwargs['channel'] = 'chrome'  # 本机 Chrome，无需下载浏览器
    try:
        _browser = _playwright.chromium.launch(**kwargs)
    except Exception as e:
        _playwright.stop()
        _playwright = None
        raise ValueError(f'内置浏览器启动失败：{str(e)[:140]}（可装 Chrome，或设 OPENFIN_CHROME 指向浏览器可执行文件）')
    return _browser


def _session(key):
    now = time.time()
    for k in list(_sessions):
        if now - _sessions[k]['time'] > SESSION_TTL or _sessions[k]['page'].is_closed():
            try:
                _sessions[k]['ctx'].close()
            except Exception:
                pass
            del _sessions[k]
    if key in _sessions:
        _sessions[key]['time'] = now
        return _sessions[key]
    if len(_sessions) >= MAX_SESSIONS:
        old = min(_sessions, key=lambda k: _sessions[k]['time'])
        try:
            _sessions[old]['ctx'].close()
        except Exception:
            pass
        del _sessions[old]
    browser = _launch()
    ctx = browser.new_context(viewport={'width': 1280, 'height': 900},
                              locale='zh-CN', service_workers='block')
    ctx.set_default_timeout(8000)

    def guard(route):
        if _safe_url(route.request.url):
            route.continue_()
        else:
            route.abort()

    ctx.route('**/*', guard)
    page = ctx.new_page()
    _sessions[key] = {'ctx': ctx, 'page': page, 'time': now}
    return _sessions[key]


def page_op(key, op, value='', x=None, y=None):
    """执行一次页面操作并返回提取结果。op: open/search/click/scroll/link/back/reload"""
    if not key or len(str(key)) > 64:
        raise ValueError('会话标识不正确')
    value = str(value or '')[:3500]
    with _lock:
        try:
            return _page_op_locked(key, op, value, x, y)
        except ValueError:
            raise
        except Exception as e:
            raise ValueError(f'页面访问失败（真实原因）：{str(e)[:160]}')


def _page_op_locked(key, op, value, x, y):
        s = _session(str(key))
        page = s['page']
        if op == 'open':
            if not _safe_url(value):
                raise ValueError('目标地址被拦截：仅允许可解析的公网 HTTP/HTTPS 网址')
            page.goto(value, wait_until='commit', timeout=20000)
            try:
                page.wait_for_load_state('domcontentloaded', timeout=5000)
            except Exception:
                pass
            page.wait_for_timeout(1600)
        elif op == 'search':
            box = page.locator(
                'input[type=search]:visible,input[placeholder*=搜]:visible,'
                'input[placeholder*=代码]:visible,input[placeholder*=Search]:visible,'
                'input[type=text]:visible,input:not([type]):visible,'
                'textarea:visible,[contenteditable=true]:visible')
            if box.count() == 0:
                raise ValueError('未检测到可用输入框，请先打开站点首页或检查登录状态')
            box.first.click()
            page.wait_for_timeout(200)
            page.keyboard.press('Control+a')
            page.keyboard.insert_text(value)
            page.wait_for_timeout(850)
            page.keyboard.press('Enter')
            page.wait_for_timeout(2200)
        elif op == 'click':
            page.mouse.click(float(x or 0), float(y or 0))
            page.wait_for_timeout(1200)
        elif op == 'link':
            if not _safe_url(value):
                raise ValueError('链接地址被拦截')
            page.goto(value, wait_until='commit', timeout=20000)
            page.wait_for_timeout(1600)
        elif op == 'scroll':
            page.mouse.wheel(0, float(y or 700))
            page.wait_for_timeout(600)
        elif op == 'back':
            page.go_back(wait_until='commit')
            page.wait_for_timeout(1000)
        elif op == 'reload':
            page.reload(wait_until='commit')
            page.wait_for_timeout(1400)
        else:
            raise ValueError('不支持的操作')
        try:
            page.wait_for_function(
                "() => document.body && document.body.innerText.trim().length > 80",
                timeout=3000)
        except Exception:
            pass
        data = page.evaluate(EXTRACT_JS)
        try:
            shot = page.screenshot(type='jpeg', quality=80, timeout=6000)
            data['image'] = base64.b64encode(shot).decode()
        except Exception:
            data['image'] = ''
        data['source'] = '内置浏览器页面提取'
        data['fetched_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
        return data
