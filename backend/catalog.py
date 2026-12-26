"""金融目录：每次调用只查询指定分类，不在模块内缓存行情。"""

import json
import math
import re
from datetime import date, datetime, timedelta, timezone

import requests
from bs4 import BeautifulSoup


_BEIJING = timezone(timedelta(hours=8))
_SZSE = "https://www.szse.cn"
_SHFE = "https://www.shfe.com.cn"


def _get(url, **params):
    # 深交所和东方财富偶发读取超时或连接中断。只对连接类错误再试一次，不重试 HTTP 错误。
    try:
        response = requests.get(url, params=params, timeout=(2, 4))
    except (requests.ConnectionError, requests.ReadTimeout):
        response = requests.get(url, params=params, timeout=(2, 4))
    response.raise_for_status()
    return response.content


def _table(source, url, columns, rows, note, *, asof=None):
    if not rows or not 1 <= len(columns) <= 7:
        raise ValueError("未取得有效数据")
    rows = [["" if v is None else str(v).strip() for v in row] for row in rows[:30]]
    if any(len(row) != len(columns) or not row[0] for row in rows):
        raise ValueError("来源表格格式异常")
    # 期间序列默认按日期倒序；截面数据必须显式给出来源时间或空字符串。
    return {
        "source": source, "url": url, "asof": rows[0][0] if asof is None else str(asof),
        "columns": columns, "rows": rows, "note": note,
    }


def _fund_series(code):
    page = f"https://fund.eastmoney.com/{code}.html"
    script = _get(f"https://fund.eastmoney.com/pingzhongdata/{code}.js").decode("utf-8-sig")

    def value(field):
        # 仅从指定变量的赋值位置读取 JSON，不执行来源脚本。
        match = re.search(r"\bvar\s+" + re.escape(field) + r"\s*=\s*", script)
        if not match:
            raise ValueError("未找到基金数据字段")
        return json.JSONDecoder().raw_decode(script, match.end())[0]

    def day(ms):
        return datetime.fromtimestamp(ms / 1000, _BEIJING).date().isoformat()

    if value("fS_code") != code:
        raise ValueError("基金代码不符")
    name = value("fS_name")
    if code == "000198":
        income = dict(value("Data_millionCopiesIncome"))
        annual = dict(value("Data_sevenDaysYearIncome"))
        dates = sorted(income.keys() & annual.keys(), reverse=True)[:20]
        rows = [[day(t), code, name, income[t], annual[t]] for t in dates]
        return _table(
            "天天基金网", page, ["收益日期", "代码", "货币基金", "每万份收益(元)", "七日年化(%)"], rows,
            "单只货币市场基金，按收益日期匹配每万份收益与七日年化收益率。非银行理财或存款利率，历史收益不代表未来。",
        )

    cumulative = dict(value("Data_ACWorthTrend"))
    nav = sorted(value("Data_netWorthTrend"), key=lambda x: x["x"], reverse=True)
    rows = [[day(x["x"]), code, name, x["y"], cumulative.get(x["x"]), x["equityReturn"]]
            for x in nav[:20]]
    return _table(
        "天天基金网", page, ["净值日期", "代码", "基金名称", "单位净值(元)", "累计净值(元)", "日增长率(%)"], rows,
        "单只开放式基金最近披露的净值，累计净值按同日匹配，日增长率取自基金净值走势，不是盘中估值。",
    )


def _em_data(report, sort_by="REPORT_DATE", columns="ALL", **extra):
    payload = _get(
        "https://datacenter-web.eastmoney.com/api/data/v1/get",
        reportName=report, columns=columns, pageNumber=1, pageSize=20,
        sortColumns=sort_by, sortTypes=-1, source="WEB", client="WEB", **extra,
    )
    return json.loads(payload)["result"]["data"]


_CN_YIELDS = ["EMM00588704", "EMM00166462", "EMM00166466", "EMM00166469", "EMM01276014"]
_US_YIELDS = ["EMG00001306", "EMG00001308", "EMG00001310", "EMG00001312", "EMG01339436"]


def treasury_report():
    fields = ["SOLAR_DATE", *_CN_YIELDS, *_US_YIELDS]
    data = _em_data("RPTA_WEB_TREASURYYIELD", "SOLAR_DATE", columns=",".join(fields))
    if not data or any(not x.get("SOLAR_DATE") or not x.keys() >= set(fields) for x in data):
        raise ValueError("国债数据列缺失")
    return dict(items=data)


def _bond(country="中国", report=None):
    cn, us = _CN_YIELDS, _US_YIELDS
    url = "https://data.eastmoney.com/cjsj/zmgzsyl.html"
    data = (report or treasury_report())["items"]
    if country == "中美":
        rows = [[x["SOLAR_DATE"][:10], x[cn[2]], x[us[2]], f'{(x[cn[2]] - x[us[2]]) * 100:.2f}']
                for x in data if x[cn[2]] is not None and x[us[2]] is not None]
        return _table("东方财富数据中心", url, ["日期", "中国10年(%)", "美国10年(%)", "中减美(bp)"], rows,
                      "按来源同一日期对齐两国10年期国债收益率，缺任一方即跳过。利差为中国减美国，1个百分点等于100基点。非同步盘中报价。")
    fields = us if country == "美国" else cn
    rows = [[x["SOLAR_DATE"][:10], *(x[k] for k in fields)] for x in data if x[fields[2]] is not None]
    return _table(
        "东方财富数据中心", url,
        ["日期", "2年(%)", "5年(%)", "10年(%)", "30年(%)", "10年减2年(百分点)"], rows,
        f"{country}国债收益率，仅列有该国10年期收益率的日期。利差单位为百分点，不是基点。",
    )


def _cb_issue():
    data = _em_data("RPT_BOND_CB_LIST", "PUBLIC_START_DATE",
                    "SECURITY_CODE,SECUCODE,SECURITY_NAME_ABBR,PUBLIC_START_DATE,SECURITY_SHORT_NAME,RATING,ACTUAL_ISSUE_SCALE,LISTING_DATE")
    rows = [[x["PUBLIC_START_DATE"][:10], x["SECUCODE"], x["SECURITY_NAME_ABBR"], x["SECURITY_SHORT_NAME"],
             x["RATING"], x["ACTUAL_ISSUE_SCALE"], (x["LISTING_DATE"] or "")[:10]]
            for x in data if x["PUBLIC_START_DATE"]]
    return _table("东方财富数据中心", "https://data.eastmoney.com/kzz/default.html",
                  ["申购日", "代码", "转债", "正股", "评级", "发行规模(亿元)", "上市日"], rows,
                  "按申购日倒序，包含未来的发行安排。申购日不是成交日，未披露的上市日留空。", asof="")


def _cb_price():
    today = datetime.now(_BEIJING).date()
    data = _em_data("RPT_BOND_CB_LIST", "LISTING_DATE",
                    "SECURITY_CODE,SECUCODE,LISTING_DATE,SECURITY_NAME_ABBR,SECURITY_SHORT_NAME,RATING",
                    filter=f"(LISTING_DATE<='{today}')",
                    quoteColumns="f236~10~SECURITY_CODE~TRANSFER_VALUE,f2~10~SECURITY_CODE~CURRENT_BOND_PRICE,"
                                 "f237~10~SECURITY_CODE~TRANSFER_PREMIUM_RATIO,f124~10~SECURITY_CODE~QUOTE_TIME")
    rows = []
    for x in data:
        values = [x[k] for k in ("CURRENT_BOND_PRICE", "TRANSFER_VALUE", "TRANSFER_PREMIUM_RATIO", "QUOTE_TIME")]
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in values):
            continue
        price, value, premium, stamp = values
        if min(price, value, stamp) <= 0 or not x["LISTING_DATE"] or x["LISTING_DATE"][:10] > str(today):
            continue
        updated = datetime.fromtimestamp(stamp, _BEIJING).strftime("%Y-%m-%d %H:%M:%S")
        rows.append([updated, x["SECUCODE"], x["SECURITY_NAME_ABBR"], x["SECURITY_SHORT_NAME"], price, value, premium])
    return _table("东方财富数据中心", "https://data.eastmoney.com/kzz/default.html",
                  ["来源更新(北京)", "代码", "转债", "正股", "债价(元)", "转股价值(元)", "转股溢价率(%)"], rows,
                  "按上市日倒序取前20只中的有效报价。时间为来源更新时间，不代表逐笔成交；转股溢价率采用来源口径。", asof="")


def _money():
    fields = ["BASIC_CURRENCY", "BASIC_CURRENCY_SAME", "CURRENCY", "CURRENCY_SAME", "FREE_CASH", "FREE_CASH_SAME"]
    data = _em_data("RPT_ECONOMY_CURRENCY_SUPPLY", columns=",".join(["REPORT_DATE", *fields]))
    rows = [[x["REPORT_DATE"][:7], *(x[k] for k in fields)] for x in data if x[fields[0]] is not None]
    return _table("东方财富数据中心", "https://data.eastmoney.com/cjsj/hbgyl.html",
                  ["月份", "M2(亿元)", "M2同比(%)", "M1(亿元)", "M1同比(%)", "M0(亿元)", "M0同比(%)"], rows,
                  "中国货币供应量月末余额与同比，月份为统计期。M1 自2025年1月起采用修订口径，跨期比较请核对统计说明。")


def _disclosures(kind, code):
    holders = kind == "holders"
    date_field = "HOLD_NOTICE_DATE" if holders else "UPDATEDATE"
    code_field = "SECURITY_CODE" if holders else "DIM_SCODE"
    today = datetime.now(_BEIJING).date().isoformat()
    condition = f"({date_field}<='{today}')"
    if code:
        condition += f'({code_field}="{code}")'
    if holders:
        data = _em_data("RPT_HOLDERNUMLATEST", date_field,
                        "SECURITY_CODE,SECUCODE,SECURITY_NAME_ABBR,HOLD_NOTICE_DATE,END_DATE,PRE_END_DATE,HOLDER_NUM,HOLDER_NUM_RATIO",
                        filter=condition)
    else:
        data = _em_data("RPTA_WEB_GETHGLIST_NEW", date_field,
                        "DIM_SCODE,SECUCODE,SECURITYSHORTNAME,REPURPROGRESS,REPURAMOUNT,REPURNUM,UPDATEDATE,DIM_TRADEDATE",
                        filter=condition)
    items = [x for x in data if x[date_field] and x[date_field][:10] <= today and (not code or x[code_field] == code)]
    scope = "按A股代码筛选。" if code else "按公告日倒序的A股样本，非特定个股。"
    if holders:
        rows = [[x[date_field][:10], x["SECUCODE"], x["SECURITY_NAME_ABBR"], x["END_DATE"][:10], x["HOLDER_NUM"],
                 (x["PRE_END_DATE"] or "")[:10], f'{x["HOLDER_NUM_RATIO"]:.2f}' if x["HOLDER_NUM_RATIO"] is not None else None]
                for x in items if x["END_DATE"] and x["HOLDER_NUM"] is not None]
        return _table("东方财富数据中心", "https://data.eastmoney.com/gdhs/",
                      ["公告日", "代码", "名称", "统计截止", "股东户数", "上期截止", "较上期(%)"], rows,
                      scope + "股东户数变化与上次披露相比，统计截止日不是公告日。")
    progress = {"001": "董事会预案", "002": "股东大会通过", "003": "股东大会否决", "004": "实施中", "005": "停止实施", "006": "完成实施"}
    rows = [[x[date_field][:10], x["SECUCODE"], x["SECURITYSHORTNAME"], (x["DIM_TRADEDATE"] or "")[:10],
             progress.get(x["REPURPROGRESS"], x["REPURPROGRESS"]), x["REPURNUM"], x["REPURAMOUNT"]] for x in items]
    return _table("东方财富数据中心", "https://data.eastmoney.com/gphg/hglist.html",
                  ["最新公告日", "代码", "名称", "回购起始日", "进度", "已回购(股)", "已回购金额(元)"], rows,
                  scope + "已回购数量和金额为方案累计披露值，非计划上限或公告当日成交。空白不等于零。")


def _macro():
    fields = ["NATIONAL_SAME", "NATIONAL_SEQUENTIAL", "CITY_SAME", "CITY_SEQUENTIAL",
              "RURAL_SAME", "RURAL_SEQUENTIAL"]
    data = _em_data("RPT_ECONOMY_CPI", columns=",".join(["REPORT_DATE", *fields]))
    rows = [[x["REPORT_DATE"][:7], *(x[k] for k in fields)]
            for x in data if x["NATIONAL_SAME"] is not None]
    return _table(
        "东方财富数据中心", "https://data.eastmoney.com/cjsj/cpi.html",
        ["月份", "全国同比(%)", "全国环比(%)", "城市同比(%)", "城市环比(%)", "农村同比(%)", "农村环比(%)"], rows,
        "中国居民消费价格指数（CPI）月度涨跌幅。同比对比上年同月，环比对比上月；日期为统计月份，不是发布日期。",
    )


def _commodity():
    data = _em_data("RPT_INDUSTRY_INDEX", filter='(INDICATOR_ID="EMI00662535")')
    changes = ["CHANGE_RATE", "CHANGERATE_3M", "CHANGERATE_6M", "CHANGERATE_1Y"]
    rows = [[x["REPORT_DATE"][:10], x["INDICATOR_VALUE"],
             *(f"{x[k]:.2f}" if x[k] is not None else "" for k in changes)]
            for x in data if x["INDICATOR_ID"] == "EMI00662535" and x["INDICATOR_VALUE"] is not None]
    return _table(
        "东方财富数据中心", "https://data.eastmoney.com/cjsj/hyzs_list_EMI00662535.html",
        ["日期", "指数值", "涨跌幅(%)", "近3月(%)", "近6月(%)", "近1年(%)"], rows,
        "大宗商品价格指数及来源公布的各期涨跌幅，非单一商品的现货报价或期货合约价格。",
    )


def _forex():
    page = "https://www.boc.cn/sourcedb/whpj/"
    soup = BeautifulSoup(_get(page).decode("utf-8"), "html.parser")
    headings = [th.get_text(strip=True) for th in soup.select("#priceTable th")]
    if headings[:6] != ["货币名称", "现汇买入价", "现钞买入价", "现汇卖出价", "现钞卖出价", "中行折算价"]:
        raise ValueError("牌价列已变更")
    currencies = "美元 欧元 日元 港币 英镑 澳大利亚元 加拿大元 瑞士法郎 新加坡元 韩国元 泰国铢 澳门元 新西兰元 卢布".split()
    quotes = {}
    for tr in soup.select("#priceTable tr"):
        cells = [td.get_text(strip=True) for td in tr.find_all("td")]
        if len(cells) == 8 and cells[0] in currencies:
            # 发布日期列有时已包含时分秒，最后一列单独提供时间。
            stamp = cells[6].split()[0].replace("/", "-") + " " + cells[7]
            quotes[cells[0]] = cells[:6] + [stamp]
    rows = [quotes[c] for c in currencies if c in quotes]
    return _table(
        "中国银行", page, headings[:6] + ["发布时间"], rows,
        "中国银行部分外汇牌价，每100单位外币折合人民币元。买卖方向以银行为准，空白表示未报价，以实际成交为准。未经许可不得商业转载。",
        asof=max(row[-1] for row in rows),
    )


_SHFE_DAILY = _SHFE + "/reports/tradedata/dailyandweeklydata/"


def _shfe_day():
    listing = _get(_SHFE_DAILY).decode("utf-8")
    return max(re.findall(r'class="info_item_date">\s*(\d{4}-\d{2}-\d{2})\s*<', listing))


def _warehouse():
    day = _shfe_day()
    url = f"{_SHFE}/data/tradedata/future/stockdata/dailystock_{day.replace('-', '')}/ZH/all.html"
    soup = BeautifulSoup(_get(url).decode("utf-8"), "html.parser")
    if not soup.select_one(".content_intro").get_text(strip=True).startswith(day):
        raise ValueError("仓单日期不符")
    rows = []
    for table in soup.select("table.el-table_table"):
        product, unit = table.select("tr.special_row_type td")
        if [th.get_text(strip=True) for th in table.select("th")][-2:] not in (["期货", "增减"], ["本日数量", "增减"]):
            continue
        for row in table.select("tr.isTotal"):
            cells = [td.get_text(strip=True) for td in row.select("td")]
            if len(cells) == 3 and cells[0] == "总计":
                rows.append([product.get_text(strip=True), unit.get_text(strip=True).removeprefix("单位："), *cells[1:]])
                break
    return _table("上海期货交易所", url, ["品种及库别", "单位", "期货仓单", "增减"], rows,
                  "仅列交易所单表明确标为“总计”的行，仓库和厂库分列，不叠加保税、完税小计。仓单不是社会总库存。", asof=day)


def _futures(details=False):
    page = _SHFE_DAILY
    day = _shfe_day()
    report = day.replace("-", "")
    data = json.loads(_get(f"{_SHFE}/data/tradedata/future/dailydata/kx{report}.dat"))
    if data["report_date"] != report:
        raise ValueError("期货日报日期不符")
    contracts = sorted(data["o_curinstrument"], key=lambda x: int(x["VOLUME"] or 0), reverse=True)
    # 不对交易所今后新增的品种臆定报价单位。
    per_ton = "cu bc al zn pb ni sn ao ad rb wr hc ss lu fu bu br ru nr sp op cm".split()
    units = dict.fromkeys(per_ton, "元/吨")
    units.update(au="元/克", ag="元/千克", sc="元/桶", ec="点")
    rows = []
    seen = set()
    for x in contracts:
        group = x["PRODUCTGROUPID"].strip()
        month = x["DELIVERYMONTH"].strip()
        if not group.isalpha() or not re.fullmatch(r"\d{4}", month) or group in seen:
            continue
        if not int(x["VOLUME"] or 0):
            continue
        if details:
            rows.append([x["PRODUCTNAME"], group + month, units.get(group, ""), x["SETTLEMENTPRICE"],
                         x["VOLUME"], x["OPENINTEREST"], x["OPENINTERESTCHG"]])
        else:
            seen.add(group)
            rows.append([x["PRODUCTNAME"], group + month, units.get(group, ""),
                         x["CLOSEPRICE"], x["SETTLEMENTPRICE"], x["VOLUME"], x["OPENINTEREST"]])
    if details:
        return _table("上海期货交易所", page + "?query_date=" + report,
                      ["品种", "合约", "报价单位", "结算价", "成交量(手)", "持仓量(手)", "持仓增减(手)"], rows,
                      "含上期能源，取日成交量前30个普通合约，同品种可含不同交割月。持仓增减不是多空净流入。", asof=day)
    return _table(
        "上海期货交易所", page + "?query_date=" + report,
        ["品种", "合约", "报价单位", "收盘价", "结算价", "成交量(手)", "持仓量(手)"], rows,
        "上期所日行情（含上期能源），每个有成交的品种取当日成交量最大的普通合约，按成交量降序。非实时夜盘或连续合约。",
        asof=day,
    )


def _tools():
    data = json.loads(_get(_SZSE + "/api/report/exchange/onepersistenthour/monthList"))
    days = sorted(date.fromisoformat(x["jyrq"]) for x in data["data"] if x["jybz"] == "1")
    rows = [[i, d.isoformat(), "星期" + "一二三四五六日"[d.weekday()]] for i, d in enumerate(days, 1)]
    return _table(
        "深圳证券交易所", _SZSE + "/aboutus/calendar/index.html", ["月内序号", "交易日期", "星期"], rows,
        "深交所交易日历当月标记为交易日的日期，含已安排的后续交易日，未列休市日。临时调整以交易所公告为准。",
        asof=date.fromisoformat(data["nowdate"]).isoformat(),
    )


def _option():
    report = json.loads(_get(_SZSE + "/api/report/ShowReport/data", SHOWTYPE="JSON",
                             CATALOGID="option_drhy", TABKEY="tab1"))[0]
    rows = [[x["hybm"], x["hyjc"], x["hylx"], x["xqjg"], x["hydw"], x["qjsjg"], x["dqrq"]]
            for x in report["data"]]
    return _table(
        "深圳证券交易所", _SZSE + "/option/quotation/contract/daycontract/index.html",
        ["合约编码", "合约简称", "类型", "行权价(元)", "合约单位(份)", "前结算价(元)", "到期日"], rows,
        "深市ETF期权当日合约首页样本，前结算价不是当前成交价。晚间更新的下一交易日数据仅供参考。",
        asof=date.fromisoformat(report["metadata"]["subname"]).isoformat(),
    )


def _esg(key, page):
    provider = "Msci" if key == "msci" else "Hz"
    url = f"https://global.finance.sina.com.cn/api/openapi.php/EsgService.get{provider}EsgStocks"
    result = json.loads(_get(url, p=page, num=20))["result"]["data"]
    stocks = result["data"]
    if key == "msci":
        agency = "MSCI"
        columns = ["评级日期", "证券代码", "ESG等级", "环境", "社会", "公司治理"]
        rows = [[x["quarter_date"], x["symbol"], x["esg_rating"], x["env_score"], x["social_score"],
                 x["governance_score"]] for x in stocks]
    else:
        agency = "华证指数"
        columns = ["评级日期", "证券名称及代码", "ESG评分", "ESG等级", "环境", "社会", "公司治理"]
        rows = [[x["date"], f'{x["name"]} ({x["symbol"]})', x["esg_score"], x["esg_score_grade"],
                 x["e_score"], x["s_score"], x["g_score"]] for x in stocks]
    table = _table(f"新浪财经（{agency}）", "https://finance.sina.com.cn/esg/grade.shtml", columns, rows,
                   f"{agency}评级第{page}页，按来源顺序展示，以各行日期为准。不同机构的等级及分项分数不可直接横比。",
                   asof=max(row[0] for row in rows))
    return dict(table, page=page, pages=math.ceil(int(result["total"]) / 20))


def _sector():
    text = _get("https://vip.stock.finance.sina.com.cn/q/view/newSinaHy.php").decode("gb18030")
    boards = json.JSONDecoder().raw_decode(text, text.index("{"))[0]
    # 新浪字段顺序：标识、板块、家数、均价、涨跌额、涨跌幅、成交量、成交额、领涨股等。
    items = []
    for raw in boards.values():
        x = raw.split(',')
        pct, amount = float(x[5]), float(x[7]) / 1e8
        if not x[1] or not math.isfinite(pct) or not math.isfinite(amount) or amount < 0:
            raise ValueError('板块数据异常')
        items.append(dict(name=x[1], count=int(x[2]), price=float(x[3]), pct=pct, amount=amount,
                          symbol=x[8], leader=x[12]))
    items.sort(key=lambda x: x['pct'], reverse=True)
    rows = [[rank, x['name'], f"{x['pct']:.2f}", x['count'], f"{x['price']:.2f}",
             f"{x['amount']:.2f}", x['leader']] for rank, x in enumerate(items[:20], 1)]
    table = _table(
        "新浪财经", "https://finance.sina.com.cn/stock/sl/#sinaindustry_1",
        ["排名", "板块", "涨跌幅(%)", "公司家数", "均价(元)", "成交额(亿元)", "领涨股"], rows,
        "按新浪板块涨跌幅降序取前20名，成交额由元换算为亿元。含主题分类，非行业ETF涨跌幅，接口未提供行情时间。",
        asof="",
    )
    return dict(table, boards=items, up=sum(i['pct'] > 0 for i in items), down=sum(i['pct'] < 0 for i in items))


SERIES = {
    "fund": ("fund", "开放式基金", lambda: _fund_series("000001")),
    "wealth": ("wealth", "货币基金", lambda: _fund_series("000198")),
    "bond": ("bond", "中国国债", _bond),
    "us_bond": ("bond", "美国国债", _bond),
    "spread": ("bond", "中美利差", _bond),
    "cb_issue": ("bond", "可转债发行", _cb_issue),
    "cb_price": ("bond", "转股溢价率", _cb_price),
    "macro": ("macro", "居民消费价格 CPI", _macro),
    "money": ("macro", "货币供应量", _money),
    "forex": ("forex", "外汇", _forex),
    "commodity": ("commodity", "大宗商品", _commodity),
    "futures": ("futures", "活跃品种", _futures),
    "contracts": ("futures", "合约持仓增减", lambda: _futures(True)),
    "warehouse": ("futures", "仓单日报", _warehouse),
    "tools": ("tools", "交易日历", _tools),
    "option": ("option", "期权", _option),
    "esg": ("esg", "华证 ESG", _esg),
    "msci": ("esg", "MSCI ESG", _esg),
    "sector": ("sector", "板块", _sector),
    "holders": ("stock", "股东户数", _disclosures),
    "repurchase": ("stock", "股份回购", _disclosures),
}


def load_category(key: str, page=1, code="", *, report=None) -> dict:
    if key not in SERIES:
        raise ValueError("不支持的数据分类")
    loader = SERIES[key][2]
    try:
        if loader == _bond:
            return loader({"bond": "中国", "us_bond": "美国", "spread": "中美"}[key], report)
        if loader == _esg:
            return loader(key, page)
        if loader == _disclosures:
            return loader(key, code)
        return loader()
    except requests.Timeout as exc:
        raise ValueError(f"{key} 数据源请求超时") from exc
    except requests.RequestException as exc:
        raise ValueError(f"{key} 数据源请求失败") from exc
    except Exception as exc:
        raise ValueError(f"{key} 数据源无有效数据或格式已变更") from exc
