import json
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor

from . import market
from .catalog import _get


def overview(refresh=False):
    data = market.quotes(market.INDICES, refresh)
    quotes = {q['symbol']: q for q in data['items'] if q['pct'] is not None and q['price'] > 0
              and re.match(r'^\d{4}-\d{2}-\d{2}', q['time'])}
    if not quotes:
        raise ValueError('暂无可用的指数涨跌幅')
    regions = []
    turnover = None
    for label, codes, pair in [('A股', market.INDICES[:4], ('sz399006', 'sh000300')),
                                ('港股', market.INDICES[4:6], ('hkHSTECH', 'hkHSI')),
                                ('美股', market.INDICES[6:], ('usIXIC', 'usDJI'))]:
        group = [quotes[c] for c in codes if c in quotes]
        days = {q['time'][:10] for q in group}
        if not group:
            continue
        if len(days) != 1 or len(group) < len(codes):
            text = '、'.join(f"{q['name']} {q['pct']:+.2f}%（{q['time'][:10]}）" for q in group)
            regions.append(dict(label=label, day='', title='', text=text + '。报价不全或交易日不同，不比较。'))
            continue
        first, second = group[:2]
        up = sum(q['pct'] > 0 for q in group)
        down = sum(q['pct'] < 0 for q in group)
        if up == len(group) or down == len(group):
            title = ('四指' if len(group) == 4 else '两指') + ('齐涨' if up else '齐跌')
        elif up and down:
            title = '涨跌互现'
        else:
            title = '全部持平' if not (up or down) else '部分持平'
        if label == 'A股':
            if first['pct'] * second['pct'] < 0:
                title = '沪涨深跌' if first['pct'] > 0 else '沪跌深涨'
            if all(q['amount'] is not None and q['amount'] > 0 for q in (first, second)):
                turnover = round((first['amount'] + second['amount']) / 1e8, 2)
        a, b = (quotes[code] for code in pair)
        gap = round(a['pct'] - b['pct'], 2)
        text = f"{first['name']} {first['pct']:+.2f}%，{second['name']} {second['pct']:+.2f}%。"
        if label != 'A股':
            text += f'两者相差 {abs(gap):.2f} 个百分点。' if gap else '两者涨跌幅相同。'
        elif gap:
            text += f"{a['name']}{'跑赢' if gap > 0 else '跑输'}{b['name']} {abs(gap):.2f} 个百分点。"
        else:
            text += f"{a['name']}与{b['name']}涨跌幅相同。"
        regions.append(dict(label=label, day=first['time'][:10], title=title, text=text))
    return dict(data, regions=regions, turnover=turnover, items=[quotes[c] for c in market.INDICES if c in quotes])


def trend(symbol, refresh=False):
    chart = market.chart(symbol, 'day', refresh)
    rows = chart['points'][-21:]
    dates = [r[0] for r in rows]
    values = [r[2] for r in rows]
    if not rows or dates != sorted(set(dates)) or not all(math.isfinite(v) and v > 0 for v in values):
        raise ValueError('指数日线无效')
    changes = {str(n): round(100 * (values[-1] / values[-n - 1] - 1), 2) for n in (5, 20) if len(rows) > n}
    return dict(dates=dates, values=values, changes=changes, source=chart['source'], url=chart['url'],
                fetched=chart['fetched'], stale=chart.get('stale', False))


def trends(refresh=False):
    def load(symbol):
        try:
            return trend(symbol, refresh)
        except ValueError:
            return None

    with ThreadPoolExecutor(4) as pool:
        return dict(zip(market.INDICES, pool.map(load, market.INDICES)))


def _activity():
    import akshare as ak
    fields = ak.stock_market_activity_legu().set_index('item')['value']
    # 来源有时只给日期，有时带时分秒；按原样截取，缺失时间不臆造。
    stamp = re.match(r'\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2})?', str(fields['统计日期']).strip())
    if not stamp:
        raise ValueError('无效的涨跌家数统计时间')
    counts = {}
    for key, field in [('up', '上涨'), ('flat', '平盘'), ('down', '下跌'), ('paused', '停牌'),
                       ('limitUp', '涨停'), ('limitDown', '跌停')]:
        value = float(fields[field])
        if not value.is_integer() or value < 0:
            raise ValueError('无效的涨跌家数')
        counts[key] = int(value)
    total = counts['up'] + counts['flat'] + counts['down']
    if not total or counts['limitUp'] > counts['up'] or counts['limitDown'] > counts['down']:
        raise ValueError('无法核对涨跌家数')
    return dict(counts, asof=stamp[0].replace('T', ' '), ratio=round(100 * counts['up'] / total, 1),
                source='AKShare · 乐咕乐股', url='https://legulegu.com/stockdata/market-activity')


def breadth(refresh=False):
    return market.cached('daily:breadth', 120, _activity, refresh, 15)


def _headlines():
    data = json.loads(_get('https://np-weblist.eastmoney.com/comm/web/getFastNewsList', client='web', biz='web_724',
                           fastColumn='102', sortEnd='', pageSize=15, req_trace=int(time.time() * 1000)))
    source = '东方财富 · 全球财经快讯'
    items = []
    for row in data['data']['fastNewsList']:
        code = str(row['code'])
        if not re.fullmatch(r'\d{12,24}', code) or not row.get('title') or not row.get('showTime'):
            continue
        items.append(dict(date=row['showTime'], title=row['title'], summary=row.get('summary') or '',
                          url=f'https://finance.eastmoney.com/a/{code}.html', source=source))
    if not items:
        raise ValueError('暂无市场快讯')
    return dict(source=source, url='https://kuaixun.eastmoney.com/7_24.html', items=items)


def headlines(refresh=False):
    return market.cached('daily:headlines', 120, _headlines, refresh)
