import hashlib
import json
import math
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import NamedTemporaryFile

import requests

from .catalog import SERIES, load_category, treasury_report
from .registry import Provider, registry

CACHE = Path(__file__).parent / '.cache' / 'public'
CACHE.mkdir(parents=True, exist_ok=True)
POOL = ThreadPoolExecutor(10)
LOCK = threading.Lock()
# AKShare 的新浪指数和基金净值共用 MiniRacer，并发创建首批 V8 实例会导致进程退出。
AK_JS_LOCK = threading.Lock()
PENDING = {}
SYMBOL = re.compile(r'(?:sh|sz|bj)\d{6}|hk(?:\d{5}|[A-Z]{2,9})|us[.A-Z0-9-]{1,18}')
QUOTES = 'https://qt.gtimg.cn/q='
HISTORY = 'https://web.ifzq.gtimg.cn/appstock/app/'
PERIODS = ['minute', 'five', 'day', 'week', 'month', 'quarter', 'year']
DATASETS = set(SERIES)
INDICES = ['sh000001', 'sz399001', 'sz399006', 'sh000300', 'hkHSI', 'hkHSTECH', 'usDJI', 'usIXIC']


def cached(key, ttl, loader, refresh=False, timeout=10):
    path = CACHE / (hashlib.sha256(key.encode()).hexdigest() + '.json')
    old = None
    if path.exists():
        old = json.loads(path.read_text())
        if not refresh and time.time() - old['fetched'] < ttl:
            return old

    def download():
        data = dict(loader(), fetched=int(time.time()))
        with NamedTemporaryFile('w', dir=CACHE, delete=False) as f:
            json.dump(data, f, ensure_ascii=False, allow_nan=False)
        Path(f.name).replace(path)
        return data

    with LOCK:
        if key not in PENDING or PENDING[key].done():
            PENDING[key] = POOL.submit(download)
        task = PENDING[key]
    try:
        return task.result(timeout=timeout)
    except Exception as exc:
        if old:
            return dict(old, stale=True)
        raise ValueError('上游暂无可用数据，请稍后重试') from exc
    finally:
        with LOCK:
            if task.done() and PENDING.get(key) is task:
                del PENDING[key]


def number(v):
    try:
        n = float(v)
        return n if math.isfinite(n) else None
    except (TypeError, ValueError):
        return None


def parse_quote(code, raw):
    f = raw.split('~')
    if len(f) < 46 or not f[1] or number(f[3]) is None:
        return
    hk, us = code.startswith('hk'), code.startswith('us')
    mainland = not (hk or us)
    if us and '.' in f[2] and not f[2].startswith('.'):
        code = 'us' + f[2]
    stamp = f[30].replace('/', '-')
    if stamp.isdigit() and len(stamp) == 14:
        stamp = f'{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]} {stamp[8:10]}:{stamp[10:12]}:{stamp[12:]}'
    def val(i):
        return number(f[i]) if len(f) > i else None
    index = code in INDICES or 'ZS' in f
    amount = val(37)
    return dict(symbol=code, name=f[1].strip(), time=stamp, price=val(3), prev=val(4),
                open=val(5), high=val(33), low=val(34), diff=val(31), pct=val(32),
                amount=None if index and not mainland or amount is None else amount * (10000 if mainland else 1),
                volume=val(6), unit='手' if mainland else '股', amp=val(43), cap=val(45) or None,
                floatCap=val(44) or None, pe=val(39) or None, pb=(val(46 if mainland else 58) or None) if not us else None,
                turnover=val(59 if hk else 38) if not index else None,
                currency='点' if index else 'HKD' if hk else 'USD' if us else 'CNY')

def _sina_quotes(codes):
    """qt.gtimg.cn 不可达时的新浪备用报价（沪深京+港股），字段对齐 parse_quote 输出。"""
    r = requests.get('https://hq.sinajs.cn/list=' + ','.join(codes), timeout=8,
                     headers={'Referer': 'https://finance.sina.com.cn', 'User-Agent': 'Mozilla/5.0'})
    r.raise_for_status()
    text = r.content.decode('gb18030', errors='replace')
    items = []
    for code, raw in re.findall(r'var hq_str_(\w+)="([^"]*)"', text):
        f = raw.split(',')
        if code not in codes or len(f) < 10:
            continue
        hk = code.startswith('hk')
        if hk:
            name, open_, prev, high, low, price, diff, pct = f[1], *map(number, f[2:9])
            amount, volume = number(f[11]), number(f[12])
            stamp = f'{f[17]} {f[18]}' if len(f) > 18 else ''
        elif code.startswith('us'):
            continue
        else:
            name = f[0]
            open_, prev, price, high, low = map(number, f[1:6])
            volume, amount = number(f[8]), number(f[9])
            diff = None if price is None or prev is None else round(price - prev, 4)
            pct = None if not prev or diff is None else round(diff / prev * 100, 4)
            stamp = f'{f[30]} {f[31]}' if len(f) > 31 else ''
        if price is None or not name:
            continue
        index = code in INDICES
        items.append(dict(symbol=code, name=name.strip(), time=stamp.replace('/', '-'), price=price,
                          prev=prev, open=open_, high=high, low=low, diff=diff, pct=pct,
                          amount=amount, volume=volume, unit='股', amp=None,
                          cap=None, floatCap=None, pe=None, pb=None, turnover=None,
                          currency='点' if index else 'HKD' if hk else 'CNY'))
    if not items:
        raise ValueError('无行情')
    return dict(items=items, source='新浪财经（备用）', url='https://hq.sinajs.cn/list=' + ','.join(codes))


def _quotes_tx(codes, refresh=False):
    url = QUOTES + ','.join(codes)
    def load():
        r = requests.get(url, timeout=5)
        r.raise_for_status()
        text = r.content.decode('gb18030', errors='replace')
        items = [parse_quote(k, v) for k, v in re.findall(r'v_(\w+)="([^"]+)"', text) if k in codes]
        if not any(items):
            raise ValueError('无行情')
        return dict(items=list(filter(None, items)), source='腾讯证券', url=url)
    data = cached(url, 40, load, refresh)
    if refresh and data.get('stale'):
        raise ValueError('腾讯报价刷新失败')
    return data


def _quotes_sina(codes, refresh=False):
    return cached('sina:' + ','.join(codes), 40, lambda: _sina_quotes(codes), refresh)


registry.register(Provider('tx_quote', 'quote', '腾讯证券', QUOTES + '<batch>',
                           lambda args, timeout=5, refresh=False: _quotes_tx(args['codes'], refresh),
                           {'codes': ['sh600519']}, timeout=5))
registry.register(Provider('sina_quote', 'quote', '新浪财经', 'hq.sinajs.cn/list=',
                           lambda args, timeout=8, refresh=False: _quotes_sina(args['codes'], refresh),
                           {'codes': ['sh600519']}, timeout=8))


def quotes(symbols, refresh=False):
    if not symbols or len(symbols) > 50 or not all(SYMBOL.fullmatch(i) for i in symbols):
        raise ValueError('股票代码无效或一次查询超过 50 个标的')
    codes = list(dict.fromkeys(i.split('.')[0] if i.startswith('us') else i for i in symbols))
    result = registry.call('quote', {'codes': codes, '_refresh': refresh}, refresh=refresh, swr=not refresh)
    if not result.get('ok', True):
        raise ValueError('上游暂无可用数据，请稍后重试')
    return result


def _search_tx(query):
    r = requests.get('https://smartbox.gtimg.cn/s3/', params={'q': query, 't': 'all'}, timeout=5)
    r.raise_for_status()
    text = r.content.decode('gb18030', errors='replace').partition('="')[2].split('"')[0]
    text = re.sub(r'\\u([a-fA-F0-9]{4})', lambda m: chr(int(m[1], 16)), text)
    items = []
    for entry in text.split('^'):
        fields = entry.split('~')
        if len(fields) < 4:
            continue
        exchange, ticker, name = fields[:3]
        symbol = exchange + ticker.upper()
        if SYMBOL.fullmatch(symbol) and fields[-1] != 'QZ':
            items.append(dict(symbol=symbol, name=name))
    return sorted(items, key=lambda x: (x['symbol'][2:].split('.')[0] != query.upper(), not x['name'].startswith(query)))


def search(query):
    query = query.strip()[:32]
    if not query:
        return []
    if SYMBOL.fullmatch(query):
        return [{'symbol': q['symbol'], 'name': q['name']} for q in quotes([query])['items']]
    result = registry.call('search', {'query': query}, swr=True)
    if not result.get('ok', True):
        raise ValueError('搜索服务暂不可用')
    return result['items']


def intraday(days):
    result = []
    for day in sorted(days, key=lambda d: d['date']):
        d = day['date']
        volume = 0
        for record in day['data']:
            parts = record.split()
            if len(parts) < 3:
                continue
            t, p, total = parts[0], float(parts[1]), float(parts[2])
            if p <= 0:
                continue
            stamp = f'{d[:4]}-{d[4:6]}-{d[6:8]} {t[:2]}:{t[2:]}'
            result.append([stamp, p, p, p, p, max(0, total - volume)])
            volume = total
    return result


def aggregate(rows, period):
    result = []
    last = None
    for d, o, c, h, low, v in rows:
        key = (d[:4], (int(d[5:7]) - 1) // 3 if period == 'quarter' else 0)
        if key != last:
            result.append([d, o, c, h, low, v])
        else:
            _, first, _, high, bottom, total = result[-1]
            result[-1] = [d, first, c, max(high, h), min(bottom, low), total + v]
        last = key
    return result


def _chart_url(symbol, period):
    us = symbol.startswith('us')
    line = period in ('minute', 'five') and not (period == 'five' and us)
    origin = 'month' if period in ('quarter', 'year') else 'day' if not line and period == 'five' else period
    if line:
        endpoint = 'usMinute' if us else 'day' if period == 'five' else 'minute'
        url = HISTORY + f'{endpoint}/query?code={symbol}'
    else:
        prefix = symbol[:2] if symbol[:2] in ('hk', 'us') else ''
        url = HISTORY + f'{prefix}fqkline/get?param={symbol},{origin},,,320,qfq'
    return url, line, origin


def _chart_tx(symbol, period, refresh=False):
    url, line, origin = _chart_url(symbol, period)
    def load():
        r = requests.get(url, timeout=6)
        r.raise_for_status()
        payload = r.json()['data'][symbol]
        status = re.search(r'\|' + symbol[:2].upper() + r'_\w+?_([^|]+)', str(payload.get('qt', {}).get('market', [''])[0]))
        note = '分时成交价'
        if line:
            points = intraday(payload['data'] if period == 'five' else [payload['data']])
        else:
            rows = payload.get('qfq' + origin) or payload[origin]
            points = [[r[0], *map(float, r[1:6])] for r in rows]
            note = '前复权' if payload.get('qfq' + origin) else '未复权'
            if period == 'five':
                points = points[-5:]
                note += ' · 美股五日收盘价'
            elif period in ('quarter', 'year'):
                points = aggregate(points, period)
        if not points:
            raise ValueError('空行情')
        return dict(points=points, source='腾讯证券', url=url, status=status[1] if status else '', note=note)
    data = cached(period + url, 60 if line else 600, load, refresh)
    if refresh and data.get('stale'):
        raise ValueError('腾讯K线刷新失败')
    return data


def _chart_ak_index(symbol, period, refresh=False):
    url, _, _ = _chart_url(symbol, period)
    def load():
        import akshare as ak
        with AK_JS_LOCK:
            rows = ak.index_zh_daily_sina(symbol=symbol).iloc[-320:]
        # 新浪指数成交量以股计，行情图以手计。
        points = [[r.date.isoformat(), r.open, r.close, r.high, r.low, r.volume / 100]
                  for r in rows.itertuples()]
        if not points or any(min(row[1:5]) <= 0 or row[5] < 0 for row in points):
            raise ValueError('无效的指数日线')
        return dict(points=points, source='AKShare · 新浪财经', status='日线', note='未复权',
                    url=f'https://finance.sina.com.cn/realstock/company/{symbol}/nc.shtml')
    return cached(period + url, 600, load, refresh, 15)


registry.register(Provider('tx_chart', 'chart', '腾讯证券', HISTORY + 'fqkline/get',
                           lambda args, timeout=6, refresh=False: _chart_tx(args['symbol'], args['period'], refresh),
                           {'symbol': 'sh600519', 'period': 'day'}, timeout=6))
registry.register(Provider('ak_index', 'chart', 'AKShare · 新浪财经', 'index_zh_daily_sina',
                           lambda args, timeout=15, refresh=False: _chart_ak_index(args['symbol'], args['period'], refresh),
                           {'symbol': 'sh000001', 'period': 'day'},
                           applies=lambda args: args.get('period') == 'day' and args.get('symbol') in INDICES[:4],
                           local=True, timeout=15))


def chart(symbol, period, refresh=False):
    if not SYMBOL.fullmatch(symbol) or period not in PERIODS:
        raise ValueError('无效的行情请求')
    result = registry.call('chart', {'symbol': symbol, 'period': period, '_refresh': refresh},
                           refresh=refresh, swr=not refresh)
    if not result.get('ok', True):
        raise ValueError('上游暂无可用数据，请稍后重试')
    return result


def _research_load(kind, symbol, name, refresh=False):
    from . import research as research_module
    fn = {'news': research_module.news, 'finance': research_module.finance,
          'valuation': research_module.valuation, 'southbound': research_module.southbound}[kind]
    return cached(kind + symbol, 1200 if kind == 'news' else 21600, lambda: fn(symbol, name), refresh, 15)


def research(kind, symbol, name, refresh=False):
    result = registry.call('research', {'kind': kind, 'symbol': symbol, 'name': name, '_refresh': refresh},
                           refresh=refresh, swr=not refresh)
    if not result.get('ok', True):
        raise ValueError('上游暂无可用数据，请稍后重试')
    return result


def _fund_ak(code, refresh=False):
    def load():
        import akshare as ak
        with AK_JS_LOCK:
            table = ak.fund_open_fund_info_em(symbol=code, indicator='单位净值走势')
        rows = [[str(row['净值日期']), str(row['单位净值']), str(row['日增长率']) + '%']
                for _, row in table.sort_values('净值日期', ascending=False).dropna().iloc[:20].iterrows()]
        return dict(source='AKShare · 天天基金', url=f'https://fund.eastmoney.com/{code}.html',
                    asof=rows[0][0], columns=['净值日期', '单位净值(元)', '日增长率'], rows=rows,
                    note=f'开放式基金 {code} 最近披露的单位净值，非盘中估值。货币基金等特殊类型可能无此序列。')
    return cached('fund:' + code, 3600, load, refresh, 12)


def fund(code, refresh=False):
    if not re.fullmatch(r'\d{6}', code):
        raise ValueError('请填写六位基金代码')
    result = registry.call('fund', {'code': code, '_refresh': refresh}, refresh=refresh, swr=not refresh)
    if not result.get('ok', True):
        raise ValueError('上游暂无可用数据，请稍后重试')
    return result


def _dataset_load(key, refresh=False, page=1, code=''):
    if key in {'bond', 'us_bond', 'spread'}:
        report = cached('treasury-report', 1800, treasury_report, refresh, 15)
        return dict(load_category(key, report=report), fetched=report['fetched'], stale=report.get('stale', False))
    if key == 'sector':
        return cached('sector:all', 120, lambda: load_category(key), refresh, 15)
    return cached(f'dataset:{key}:{page}:{code}', 1800, lambda: load_category(key, page, code), refresh, 15)


def dataset(key, refresh=False, *, page=1, code=''):
    if key not in DATASETS:
        raise ValueError('无效的数据分类')
    if not 1 <= page <= (1000 if key in {'esg', 'msci'} else 1):
        raise ValueError('页码超出范围')
    if code and (key not in {'holders', 'repurchase'} or not re.fullmatch(r'[0-9]{6}', code)):
        raise ValueError('此项仅支持六位A股代码')
    result = registry.call('dataset', {'key': key, 'page': page, 'code': code, '_refresh': refresh},
                           refresh=refresh, swr=not refresh)
    if not result.get('ok', True):
        raise ValueError('上游暂无可用数据，请稍后重试')
    return result


registry.register(Provider('tx_search', 'search', '腾讯证券', 'smartbox.gtimg.cn/s3/',
                           lambda args, timeout=5, refresh=False: {'items': _search_tx(args['query'])},
                           {'query': '贵州茅台'}, timeout=5))
registry.register(Provider('ak_fund', 'fund', 'AKShare · 天天基金', 'fund_open_fund_info_em',
                           lambda args, timeout=12, refresh=False: _fund_ak(args['code'], refresh),
                           {'code': '110022'}, local=True, timeout=12))
registry.register(Provider('em_dataset', 'dataset', '东方财富等公开源', 'catalog.load_category',
                           lambda args, timeout=15, refresh=False: _dataset_load(
                               args['key'], refresh, page=args.get('page', 1), code=args.get('code', '')),
                           {'key': 'sector', 'page': 1, 'code': ''}, timeout=15))
registry.register(Provider('local_research', 'research', '公开接口与 AKShare',
                           'research.news / finance / valuation / southbound',
                           lambda args, timeout=15, refresh=False: _research_load(
                               args['kind'], args['symbol'], args['name'], refresh),
                           {'kind': 'news', 'symbol': 'sh600519', 'name': '贵州茅台'}, local=True, timeout=15))
