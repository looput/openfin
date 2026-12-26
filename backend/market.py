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
    try:
        old = json.loads(path.read_text())
    except (OSError, ValueError):
        old = None
    # 缓存文件可能被旧版本或手工编辑写坏，读取失败时按未缓存处理，不阻断接口。
    if not isinstance(old, dict) or not isinstance(old.get('fetched'), (int, float)):
        old = None
    if old and not refresh and time.time() - old['fetched'] < ttl:
        return old

    def download():
        data = dict(loader(), fetched=int(time.time()))
        name = None
        try:
            with NamedTemporaryFile('w', dir=CACHE, delete=False) as f:
                name = f.name
                json.dump(data, f, ensure_ascii=False, allow_nan=False)
            Path(name).replace(path)
        except Exception:
            # 序列化失败时清掉半成品，避免上游返回异常值时在缓存目录堆积临时文件。
            if name:
                Path(name).unlink(missing_ok=True)
            raise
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


def quotes(symbols, refresh=False):
    if not symbols or len(symbols) > 50 or not all(SYMBOL.fullmatch(i) for i in symbols):
        raise ValueError('股票代码无效或一次查询超过 50 个标的')
    codes = list(dict.fromkeys(i.split('.')[0] if i.startswith('us') else i for i in symbols))
    url = QUOTES + ','.join(codes)
    def load():
        r = requests.get(url, timeout=5)
        r.raise_for_status()
        text = r.content.decode('gb18030', errors='replace')
        items = [parse_quote(k, v) for k, v in re.findall(r'v_(\w+)="([^"]+)"', text) if k in codes]
        if not any(items):
            raise ValueError('无行情')
        return dict(items=list(filter(None, items)), source='腾讯证券', url=url)
    def load_with_fallback():
        try:
            return load()
        except Exception:
            return _sina_quotes(codes)
    return cached(url, 40, load_with_fallback, refresh)


def search(query):
    query = query.strip()[:32]
    if not query:
        return []
    if SYMBOL.fullmatch(query):
        return [{'symbol': q['symbol'], 'name': q['name']} for q in quotes([query])['items']]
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


def intraday(days):
    result = []
    for day in sorted(days, key=lambda d: d['date']):
        d = day['date']
        volume = 0
        for record in day['data']:
            parts = record.split()
            if len(parts) < 3:
                continue
            t = parts[0]
            try:
                p, total = float(parts[1]), float(parts[2])
            except ValueError:
                continue
            if not (math.isfinite(p) and math.isfinite(total)) or p <= 0:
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


def chart(symbol, period, refresh=False):
    if not SYMBOL.fullmatch(symbol) or period not in PERIODS:
        raise ValueError('无效的行情请求')
    us = symbol.startswith('us')
    line = period in ('minute', 'five') and not (period == 'five' and us)
    origin = 'month' if period in ('quarter', 'year') else 'day' if not line and period == 'five' else period
    if line:
        endpoint = 'usMinute' if us else 'day' if period == 'five' else 'minute'
        url = HISTORY + f'{endpoint}/query?code={symbol}'
    else:
        market = symbol[:2] if symbol[:2] in ('hk', 'us') else ''
        url = HISTORY + f'{market}fqkline/get?param={symbol},{origin},,,320,qfq'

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
            points = []
            for r in rows:
                try:
                    values = [float(v) for v in r[1:6]]
                except (TypeError, ValueError):
                    continue
                # 丢掉非有限值，避免把 NaN 写进缓存和图表 JSON。
                if len(values) == 5 and all(map(math.isfinite, values)):
                    points.append([r[0], *values])
            note = '前复权' if payload.get('qfq' + origin) else '未复权'
            if period == 'five':
                points = points[-5:]
                note += ' · 美股五日收盘价'
            elif period in ('quarter', 'year'):
                points = aggregate(points, period)
        if not points:
            raise ValueError('空行情')
        return dict(points=points, source='腾讯证券', url=url, status=status[1] if status else '', note=note)

    def load_index_day():
        try:
            return load()
        except (requests.RequestException, ValueError, KeyError, TypeError, IndexError):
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

    if period == 'day' and symbol in INDICES[:4]:
        return cached(period + url, 600, load_index_day, refresh, 15)
    return cached(period + url, 60 if line else 600, load, refresh)


def research(kind, symbol, name, refresh=False):
    from .research import news, finance, valuation, southbound
    fn = {'news': news, 'finance': finance, 'valuation': valuation, 'southbound': southbound}[kind]
    return cached(kind + symbol, 1200 if kind == 'news' else 21600, lambda: fn(symbol, name), refresh, 15)


def fund(code, refresh=False):
    if not re.fullmatch(r'\d{6}', code):
        raise ValueError('请填写六位基金代码')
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


def dataset(key, refresh=False, *, page=1, code=''):
    if key not in DATASETS:
        raise ValueError('无效的数据分类')
    if not 1 <= page <= (1000 if key in {'esg', 'msci'} else 1):
        raise ValueError('页码超出范围')
    if code and (key not in {'holders', 'repurchase'} or not re.fullmatch(r'[0-9]{6}', code)):
        raise ValueError('此项仅支持六位A股代码')
    if key in {'bond', 'us_bond', 'spread'}:
        report = cached('treasury-report', 1800, treasury_report, refresh, 15)
        return dict(load_category(key, report=report), fetched=report['fetched'], stale=report.get('stale', False))
    if key == 'sector':
        return cached('sector:all', 120, lambda: load_category(key), refresh, 15)
    return cached(f'dataset:{key}:{page}:{code}', 1800, lambda: load_category(key, page, code), refresh, 15)
