"""个股新闻、公告和财报。只在调用时请求公开数据，不做缓存。"""

import math
import re
from statistics import median
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup

__all__ = ["news", "finance", "valuation", "southbound"]


def valuation(symbol, name):
    import akshare as ak
    market, code = _stock(symbol, name)
    loader = {'hk': ak.stock_hk_valuation_baidu, 'us': ak.stock_us_valuation_baidu}.get(market, ak.stock_zh_valuation_baidu)
    series = loader(symbol=code, indicator='市盈率(TTM)', period='近一年').dropna().sort_values('date')
    values = [float(v) for v in series['value'] if math.isfinite(v)]
    if not values or len(values) != len(series):
        raise ValueError('缺少估值序列')
    asof = str(series['date'].iloc[-1])
    latest = values[-1]
    positive = [v for v in values if v > 0]
    rank = '不适用'
    if latest > 0 and len(positive) >= 30:
        rank = f'{sum(v <= latest for v in positive) / len(positive):.1%}'
    prefix = 'ab' if market in {'sh', 'sz'} else market
    return dict(source='AKShare · 百度股市通', url=f'https://gushitong.baidu.com/stock/{prefix}-{code}', asof=asof,
                columns=['滚动市盈率', '一年中位数', '一年分位', '有效样本'],
                rows=[[f'{latest:.2f}', f'{median(positive):.2f}' if positive else '—', rank, str(len(positive))]],
                note=f'截至 {asof}，按近一年来源序列中正值不高于最新值的比例计算，含非交易日返回值。亏损或不足 30 个正样本不计算分位。TTM 与行情市盈率口径不同。')


def southbound(symbol, name):
    market, code = _stock(symbol, name)
    if market != 'hk':
        raise ValueError('仅支持港股通标的')
    data = _get('https://datacenter-web.eastmoney.com/api/data/v1/get', reportName='RPT_MUTUAL_STOCK_HOLDRANKS',
                columns='ALL', pageNumber=1, pageSize=10, sortColumns='TRADE_DATE', sortTypes=-1, source='WEB',
                client='WEB', filter=f'(SECUCODE="{code}.HK")(MUTUAL_TYPE="002")').json()
    rows = [[r['HOLD_DATE'][:10], f"{r['HOLD_SHARES']:,}", f"{r['HOLD_SHARES_CHANGE']:+,}",
             f"{r['HOLD_SHARES_RATIO']:.2f}%"] for r in data['result']['data'] if r['SECURITY_CODE'] == code]
    return dict(source='东方财富 · 港股通', url=f'https://data.eastmoney.com/hsgt/StockHdDetail/{code}.html',
                asof=rows[0][0], columns=['持股日', '持股数量', '变化(股)', '持股占比'], rows=rows,
                note='来源披露的港股通持股变动，有披露时滞，不等于实时资金净买入额。')

_TIMEOUT = (2.5, 4)
_CN = timezone(timedelta(hours=8))
_SOURCE_ERRORS = (requests.RequestException, ValueError, KeyError, TypeError,
                  IndexError, AttributeError, OverflowError)


def _stock(symbol, name):
    if not isinstance(symbol, str) or not isinstance(name, str):
        raise ValueError("股票代码和名称应为字符串")
    symbol = symbol.strip().lower()
    if re.fullmatch(r"hk[0-9]{5}|(?:sh|sz)[0-9]{6}", symbol):
        return symbol[:2], symbol[2:]
    match = re.fullmatch(r"us([a-z][a-z0-9]{0,9}(?:[.-][ab])?)(?:\.(?:oq|o|n|a|us))?", symbol)
    if match:
        return "us", match[1].upper().replace("-", ".")
    raise ValueError("股票代码格式应为 hk00700、sh600519、sz000001 或 usAAPL.OQ 等")


def _get(url, **params):
    response = requests.get(url, params=params, timeout=_TIMEOUT)
    response.raise_for_status()
    return response


def _page(url, encoding="utf-8"):
    return BeautifulSoup(_get(url).content.decode(encoding, errors="replace"), "html.parser")


def _announcements(market, code):
    source = "东方财富公告"
    url = f"https://data.eastmoney.com/notices/stock/{code}.html"
    data = _get("https://np-anotice-stock.eastmoney.com/api/security/ann",
                ann_type="H,H_Fund" if market == "hk" else "A", client_source="web",
                stock_list=code, page_size=16, page_index=1, sr=-1).json()
    exchange = {"hk": "116", "sh": "1", "sz": "0"}[market]
    items = []
    for row in data["data"]["list"]:
        issuer = next((c for c in row["codes"] if c.get("stock_code") == code
                       and str(c.get("market_code")) == exchange), None)
        doc = row.get("art_code", "")
        title = (row.get("title_ch") or row.get("title") or "").strip()
        if not issuer or not title or not re.fullmatch(r"AN[0-9]+", doc):
            continue
        company = issuer["short_name"]
        if not title.startswith(company):
            title = f"{company}：{title}"
        categories = "、".join(c["column_name"] for c in row.get("columns") or [])
        # 公告落款日可能是次日；列表按实际公开时间排序。
        published = (row.get("display_time") or row["notice_date"])[:16]
        items.append(dict(date=published, title=title, source=source,
                          url=f"https://pdf.dfcfw.com/pdf/H2_{doc}_1.pdf",
                          summary=f"{company}（{code}）{categories}，公告日期：{row['notice_date'][:10]}。"))
    return source, url, items


def _sina(market, code, name):
    if market == "hk":
        url = f"https://stock.finance.sina.com.cn/hkstock/news/{code}.html"
        selector = "#js_ggzx li a[href]"
    elif market == "us":
        url = f"https://biz.finance.sina.com.cn/usstock/usstock_news.php?symbol={code}"
        selector = "li:has(.xb_list_r) a[href]"
    else:
        url = f"https://vip.stock.finance.sina.com.cn/corp/go.php/vCB_AllNewsStock/symbol/{market}{code}.phtml"
        selector = ".datelist ul a[href]"
    soup = _page(url, "gb18030")
    heading = soup.title.get_text(strip=True)
    if market == "us":
        company, sep, _ = heading.partition("相关新闻")
        company = company.strip()
        if not sep or not company:
            raise ValueError("未找到新浪美股公司名称")
    else:
        if f"({code})" not in heading:
            raise ValueError("新浪个股页代码不符")
        company = heading.split(f"({code})")[0].strip()
    # 个股页也混有大盘、行业资讯；仅接收标题点名该公司的报道。
    company = re.sub(r"-[A-Z]+$", "", company, flags=re.I)
    short = re.sub(r"(?:控股|集团|股份有限公司|有限公司|公司)$", "", company)
    aliases = {s for s in (company, short, name.strip()) if len(s) >= 2 and s in company}
    source = "新浪财经"
    items = []
    for a in soup.select(selector):
        title = (a.get("title") or a.get_text(strip=True)).strip()
        if not any(alias in title for alias in aliases):
            continue
        if re.search(r"优惠券|领券|到手价|促销攻略|回收报价", title):
            continue
        link = urljoin(url, a["href"].strip())
        if urlsplit(link).scheme not in ("https", "http"):
            continue
        publisher = source
        if market == "hk":
            stamp = a.parent.select_one(".rt").get_text(strip=True)[:16]
        elif market == "us":
            label = a.parent.select_one(".xb_list_r").get_text(strip=True)
            publisher, _, stamp = label.rpartition("|")
            stamp = stamp.strip().replace("年", "-").replace("月", "-").replace("日", "")
        else:
            stamp = " ".join(str(a.previous_sibling).split())[:16]
        # 该列表只提供标题，不把标题复制为摘要。
        items.append(dict(date=stamp, title=title, url=link, summary="",
                          source=publisher.strip() or source))
    return source, url, items


def _sina_excerpt(item, name):
    """只读取新浪站内原文；摘要不可用时仍保留列表提供的链接和标题。"""
    try:
        response = requests.get(item["url"], timeout=(1.5, 2), allow_redirects=False)
        if response.status_code != 200:
            return
        page = BeautifulSoup(response.content.decode("utf-8", errors="replace"), "html.parser")
        keyword = re.sub(r"(?:控股|集团|公司)?(?:-[A-Z]+)?$", "", name.strip())
        paragraphs = (p.get_text(strip=True) for p in page.select("#artibody p, #article p"))
        text = next((p for p in paragraphs if len(keyword) >= 2 and keyword in p and len(p) > 24), "")
        if not text:
            meta = page.select_one('meta[name="description"]')
            text = meta.get("content", "") if meta else ""
        text = " ".join(text.split())
        if text and "�" not in text and text != item["title"]:
            item["summary"] = text[:220] + ("…" if len(text) > 220 else "")
    except _SOURCE_ERRORS:
        return


def _us_news(code):
    url = f"https://stockanalysis.com/stocks/{code.lower()}/"
    soup = _page(url)
    company, sep, _ = soup.title.get_text(strip=True).partition(f" ({code})")
    if not sep or not company:
        raise ValueError("美股个股页代码不符")
    company = re.sub(r" (?:Group|Holdings?|Corporation|Inc\.).*$", "", company)
    # 单字母美股代码容易与英文词混淆，只将明确标为股票的短代码作为匹配依据。
    ticker = rf"\b{re.escape(code)}\b" if len(code) >= 3 else rf"\${re.escape(code)}\b"
    pattern = re.compile(rf"\b(?i:{re.escape(company)})\b|{ticker}")
    items = []
    for a in soup.select('h3 a[href^="https://"]'):
        title = a.get_text(strip=True)
        card = a.parent.parent
        meta = card.select_one("div[title]")
        if not meta or not pattern.search(title):
            continue
        stamp, _, zone = meta["title"].rpartition(" ")
        if zone not in ("EDT", "EST"):
            continue
        published = datetime.strptime(stamp, "%b %d, %Y, %I:%M %p")
        published += timedelta(hours=12 if zone == "EDT" else 13)
        summary = card.find("p")
        items.append(dict(date=published.strftime("%Y-%m-%d %H:%M"), title=title,
                          url=a["href"], summary=summary.get_text(" ", strip=True) if summary else "",
                          source=meta.get_text(strip=True).partition(" - ")[2] or "Stock Analysis"))
    return "Stock Analysis", url, items


def news(symbol: str, name: str) -> dict:
    """返回最多 12 条个股新闻/原文公告，时间为北京时间。"""
    market, code = _stock(symbol, name)
    now = datetime.now(_CN).replace(tzinfo=None)
    articles = []
    errors = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(_us_news, code) if market == "us" else pool.submit(_announcements, market, code)
        second = pool.submit(_sina, market, code, name)
        for future in (first, second):
            try:
                source, url, items = future.result()
                for item in items:
                    try:
                        date = datetime.strptime(item["date"], "%Y-%m-%d %H:%M")
                    except ValueError:
                        continue
                    if now - timedelta(days=120) <= date <= now:
                        item["date"] = date.strftime("%Y-%m-%d %H:%M")
                        articles.append((item, source, url))
            except _SOURCE_ERRORS as exc:
                errors.append(str(exc))
    sources, result, seen = {}, [], set()
    for item, source, url in sorted(articles, key=lambda x: x[0]["date"], reverse=True):
        key = (item["date"][:10], re.sub(r"\W", "", item["title"]))
        if key in seen or item["url"] in seen:
            continue
        seen.update((key, item["url"]))
        sources[source] = url
        result.append(item)
        if len(result) == 12:
            break
    if not result:
        raise ValueError(f"{symbol} 未取得近期相关资讯或公告" + (f"：{errors[0]}" if errors else ""))
    # 只补取最新的几篇正文，不逐条请求整页列表，也不跟随第三方跳转。
    detail = re.compile(r"https://(?:finance\.sina\.com\.cn/[\w/-]+/doc-\w+\.shtml|wap\.cj\.sina\.cn/pc/7x24/\d+)")
    targets = [item for item in result if not item["summary"] and detail.fullmatch(item["url"])][:3]
    if targets:
        with ThreadPoolExecutor(max_workers=3) as pool:
            for item in targets:
                pool.submit(_sina_excerpt, item, name)
    return dict(source="、".join(sources), url=next(iter(sources.values())), items=result)


def _percent(value):
    return f"{value:.2f}%" if value is not None and math.isfinite(value) else "—"


def _table(source, url, rows, currency, basis, revenue):
    if not rows or not currency:
        raise ValueError("未取得有效财报或币种")
    rows = sorted(rows, key=lambda r: r[0], reverse=True)[:8]
    unit = {"CNY": "亿元人民币", "人民币": "亿元人民币", "USD": "亿美元", "HKD": "亿港元"}.get(currency, f"亿{currency}")
    return dict(source=source, url=url, asof=rows[0][0], rows=rows,
                columns=["报告期", revenue, "营收同比", "归母净利润", "归母净利同比", "归母净利率"],
                note=f"金额单位：{unit}；{basis}。归母净利率＝归母净利润÷{revenue}；同比为来源披露口径，— 表示无可用值。")


def _eastmoney(market, code):
    is_us = market == "us"
    sec = f"{code}.{market.upper()}"
    condition = f'(SECUCODE="{sec}")'
    basis = "从财年初至报告期末累计"
    revenue = "营收"
    if market == "hk":
        report = "RPT_HKF10_FN_MAININDICATOR"
        url = f"https://emweb.securities.eastmoney.com/PC_HKF10/NewFinancialAnalysis/index?type=web&code={code}"
        fields = ("OPERATE_INCOME", "OPERATE_INCOME_YOY", "HOLDER_PROFIT", "HOLDER_PROFIT_YOY")
        # 港股 F10 的主要指标表统一按人民币展示，CURRENCY 是交易币种。
        basis += "，按东方财富港股 F10 人民币口径，非港币报价"
    elif is_us:
        report = "RPT_USF10_FN_GMAININDICATOR"
        url = f"https://emweb.eastmoney.com/PC_USF10/pages/index.html?code={code}&type=web&color=w#/cwfx"
        condition = f'(SECURITY_CODE="{code}")(DATE_TYPE="单季报")'
        fields = ("OPERATE_INCOME", "OPERATE_INCOME_YOY", "PARENT_HOLDER_NETPROFIT", "PARENT_HOLDER_NETPROFIT_YOY")
        basis = "单季，按实际财季截止日列示"
    else:
        report = "RPT_F10_FINANCE_MAINFINADATA"
        url = f"https://emweb.securities.eastmoney.com/PC_HSF10/NewFinanceAnalysis/Index?type=web&code={market.upper()}{code}"
        fields = ("TOTALOPERATEREVE", "TOTALOPERATEREVETZ", "PARENTNETPROFIT", "PARENTNETPROFITTZ")
        revenue = "营业总收入"
    data = _get("https://datacenter.eastmoney.com/securities/api/data/v1/get",
                reportName=report, columns=",".join(("SECUCODE", "SECURITY_CODE", "REPORT_DATE", "CURRENCY", *fields)),
                filter=condition, pageNumber=1, pageSize=8, sortTypes=-1, sortColumns="REPORT_DATE",
                source="SECURITIES" if is_us else "F10", client="PC").json()
    rows = {}
    currency = None
    for record in (data.get("result") or {}).get("data") or []:
        if record["SECURITY_CODE"] != code or (not is_us and record["SECUCODE"] != sec):
            continue
        period = datetime.fromisoformat(record["REPORT_DATE"]).date().isoformat()
        income, growth, profit, profit_growth = (record.get(k) for k in fields)
        if income is None or profit is None or not all(map(math.isfinite, (income, profit))):
            continue
        unit = "人民币" if market == "hk" else record["CURRENCY"]
        if not unit or (currency and unit != currency):
            break
        currency = unit
        rows[period] = [period, f"{income / 1e8:.2f}", _percent(growth), f"{profit / 1e8:.2f}",
                        _percent(profit_growth), _percent(100 * profit / income if income else None)]
    return _table("东方财富 F10", url, list(rows.values()), currency, basis, revenue)


def _stock_analysis(market, code):
    if market == "us":
        path, ticker = f"stocks/{code.lower()}", code
    else:
        exchange = {"hk": "hkg", "sh": "sha", "sz": "she"}[market]
        if market == "hk":
            code = f"{int(code):04d}"
        path, ticker = f"quote/{exchange}/{code}", f"{exchange.upper()}:{code}"
    url = f"https://stockanalysis.com/{path}/financials/income-statement/?p=quarterly"
    soup = _page(url)
    match = re.search(r"Financials in millions ([A-Z]{3})\.", soup.get_text(" ", strip=True))
    if not match or f"({ticker})" not in soup.title.get_text():
        raise ValueError("未能核实报表单位或证券代码")
    table = {}
    for tr in soup.find("table").find_all("tr"):
        cells = [cell.get_text(" ", strip=True) for cell in tr.find_all(["th", "td"])]
        if cells:
            table[cells[0]] = cells[1:]
    rows = []
    kind = table["Fiscal Quarter"][0][0]
    for i, raw in enumerate(table["Period Ending"][:8]):
        if kind not in ("Q", "H") or not table["Fiscal Quarter"][i].startswith(kind):
            continue
        period = datetime.strptime(" ".join(raw.split()[-3:]), "%b %d, %Y").date().isoformat()
        try:
            income, profit = (float(table[k][i].replace(",", "")) for k in ("Revenue", "Net Income"))
        except ValueError:
            continue
        if not math.isfinite(income) or not math.isfinite(profit):
            continue
        growth = [table[k][i] if k in table and table[k][i].endswith("%") else "—"
                  for k in ("Revenue Growth (YoY)", "Net Income Growth (YoY)")]
        rows.append([period, f"{income / 100:.2f}", growth[0], f"{profit / 100:.2f}", growth[1],
                     _percent(100 * profit / income if income else None)])
    basis = "单季" if kind == "Q" else "单个半年度"
    return _table("Stock Analysis", url, rows, match[1], basis + "，按来源标准化利润表 Revenue、Net Income 列示", "营收")


def finance(symbol: str, name: str) -> dict:
    """优先使用东方财富财报；备用利润表独立列示，不拼接不同口径。"""
    market, code = _stock(symbol, name)
    try:
        return _eastmoney(market, code)
    except _SOURCE_ERRORS:
        try:
            return _stock_analysis(market, code)
        except _SOURCE_ERRORS as exc:
            raise ValueError(f"{symbol} 未取得有效财报：{exc}") from exc
