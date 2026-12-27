import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import assistant
from backend import catalog
from backend import daily
from backend import market
from backend import server
from backend import westock
from backend.server import app


class MarketTests(unittest.TestCase):
    def test_daily_volume_resets(self):
        days = [dict(date='20261218', data=['0930 3 7']),
                dict(date='20261217', data=['0930 2 35', '0931 2.5 43'])]
        result = market.intraday(days)
        self.assertEqual([point[5] for point in result], [35, 8, 7])
        self.assertEqual(result[-1][0], '2026-12-18 09:30')

    def test_quarter_candles(self):
        result = market.aggregate([['2026-01-31', 5, 6, 8, 4, 100],
                                   ['2026-02-28', 6, 7, 9, 5, 200],
                                   ['2026-04-30', 7, 4, 7, 3, 400]], 'quarter')
        self.assertEqual(result[0], ['2026-02-28', 5, 7, 9, 4, 300])
        self.assertEqual(len(result), 2)

    @patch('backend.market.requests.get')
    def test_mainland_index_day_fallback_keeps_source_and_units(self, get):
        from datetime import date
        from types import SimpleNamespace
        get.side_effect = market.requests.HTTPError('上游不可用')
        with tempfile.TemporaryDirectory() as directory, patch.object(market, 'CACHE', Path(directory)), \
                patch.dict('sys.modules', akshare=unittest.mock.MagicMock()) as modules:
            history = modules['akshare'].index_zh_daily_sina
            history.return_value.iloc.__getitem__.return_value.itertuples.return_value = [
                SimpleNamespace(date=date(2026, 1, d), open=100, close=100+d, high=110, low=99, volume=12300)
                for d in range(1, 7)]
            data = market.chart('sh000001', 'day')
            self.assertEqual(data['points'][-1], ['2026-01-06', 100, 106, 110, 99, 123])
            self.assertIn('新浪', daily.trend('sh000001')['source'])
            history.side_effect = ValueError('备用源不可用')
            self.assertTrue(daily.trend('sh000001', refresh=True)['stale'])
            for code, period in [('sh600519', 'day'), ('hkHSI', 'day'), ('sh000001', 'week')]:
                with self.assertRaises(ValueError):
                    market.chart(code, period)
            self.assertEqual(history.call_count, 2)

    @patch('backend.market.quotes')
    @patch('backend.research.news')
    def test_research_endpoint_uses_backend_module(self, news, quotes):
        quotes.return_value = dict(items=[dict(symbol='sh600519', name='贵州茅台')], source='行情', url='')
        news.return_value = dict(source='东方财富公告', url='https://example.com', items=[
            dict(date='2026-01-05 10:00', title='年度业绩预告', summary='', source='东方财富公告',
                 url='https://example.com/1')])
        with tempfile.TemporaryDirectory() as directory, patch.object(market, 'CACHE', Path(directory)):
            with app.test_client() as client:
                data = client.get('/api/research/news/sh600519').json
        news.assert_called_once_with('sh600519', '贵州茅台')
        self.assertEqual(data['items'][0]['title'], '年度业绩预告')
        self.assertIn('东方财富公告', data['source'])

    def test_corrupt_cache_file_is_ignored(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory)
            with patch.object(market, 'CACHE', cache):
                self.assertEqual(market.cached('case', 10, lambda: {'value': 1})['value'], 1)
                path = cache / (hashlib.sha256(b'case').hexdigest() + '.json')
                path.write_text('{"value": 2')
                self.assertEqual(market.cached('case', 10, lambda: {'value': 3})['value'], 3)
                path.write_text('{"value": 4}')
                self.assertEqual(market.cached('case', 10, lambda: {'value': 5})['value'], 5)

    @patch('backend.market.requests.get')
    def test_chart_drops_non_finite_rows(self, get):
        get.return_value.json.return_value = {'data': {'sh600519': {'qfqday': [
            ['2026-01-02', 1, 2, 3, 0.5, 100],
            ['2026-01-03', 1, float('nan'), 3, 0.5, 100]]}}}
        with tempfile.TemporaryDirectory() as directory, patch.object(market, 'CACHE', Path(directory)):
            data = market.chart('sh600519', 'day')
        self.assertEqual([point[0] for point in data['points']], ['2026-01-02'])
        self.assertEqual(data['note'], '前复权')

    def test_failed_cache_write_leaves_no_temp_file(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(market, 'CACHE', Path(directory)):
            with self.assertRaises(ValueError):
                market.cached('nan', 10, lambda: {'value': float('nan')})
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_cached_failure_is_marked(self):
        def unavailable():
            raise ValueError()
        with tempfile.TemporaryDirectory() as directory, patch.object(market, 'CACHE', Path(directory)):
            data = market.cached('case', 10, lambda: {'value': 42})
            old = market.cached('case', 10, unavailable, True)
            self.assertTrue(old['stale'])
            self.assertEqual(old['fetched'], data['fetched'])
            with self.assertRaises(ValueError):
                market.cached('missing', 10, unavailable)


class DailyTests(unittest.TestCase):
    @patch('backend.market.quotes')
    def test_market_summary_needs_same_session(self, quotes):
        items = [dict(symbol=s, name=s, amount=123e8, pct=p, price=100, time='2026-01-07 15:00:00')
                 for s, p in zip(market.INDICES, [1, -1, 0.4, 1.12, 0, 0, 3, 2])]
        quotes.return_value = dict(items=items, url='', source='市场')
        report = daily.overview()
        self.assertEqual(report['turnover'], 246)
        self.assertEqual(report['regions'][0]['title'], '沪涨深跌')
        self.assertIn('0.72 个百分点', report['regions'][0]['text'])
        self.assertEqual(report['regions'][1]['title'], '全部持平')
        self.assertEqual(report['regions'][2]['title'], '两指齐涨')
        items[0]['time'] = '2026-01-06 15:00:00'
        items[4]['pct'] = None
        report = daily.overview()
        self.assertIsNone(report['turnover'])
        self.assertEqual(len(report['items']), 7)
        for region in report['regions'][:2]:
            self.assertIn('不比较', region['text'])
            self.assertNotIn('跑赢', region['text'])

    @patch('backend.market.chart')
    def test_interval_needs_extra_close_and_skips_failed_symbols(self, chart):
        rows = [[f'2026-01-{d+1:02}', 1, 100+d] for d in range(21)]
        chart.return_value = dict(points=rows, url='', fetched=1, source='日线')
        self.assertEqual(daily.trend('sh000001')['changes'], {'5': 4.35, '20': 20.0})
        rows.pop(0)
        self.assertNotIn('20', daily.trend('sh000001')['changes'])
        rows[-1][2] = 0
        with self.assertRaises(ValueError):
            daily.trend('sh000001')
        def partial(symbol, period, refresh):
            if symbol == 'usDJI':
                raise ValueError('数据缺失')
            return dict(points=rows[:-1], url='', fetched=1, source='日线')
        chart.side_effect = partial
        trends = daily.trends()
        self.assertIsNone(trends['usDJI'])
        self.assertIn('5', trends['sh000001']['changes'])

    def test_breadth_uses_trading_counts_only(self):
        fields = {'统计日期': '2026-01-07 15:00:00', '停牌': 7, '涨停': 0, '跌停': 0}
        with patch.dict('sys.modules', akshare=unittest.mock.MagicMock()) as modules:
            data = modules['akshare'].stock_market_activity_legu.return_value
            data.set_index.return_value = {'value': fields}
            for up, flat, down, ratio in [(1, 0, 0, 100), (0, 1, 0, 0), (0, 0, 5, 0), (1, 1, 1, 33.3)]:
                fields.update(上涨=up, 平盘=flat, 下跌=down)
                self.assertEqual(daily._activity()['ratio'], ratio)
            for invalid in [0, -2, 1.5, float('nan')]:
                fields.update(上涨=invalid, 平盘=0, 下跌=0)
                with self.assertRaises(ValueError):
                    daily._activity()

    @patch('backend.catalog._get')
    def test_sector_summary_includes_last_not_just_top_twenty(self, get):
        import json
        raw = {str(i): f'id,name{i},2,1,0,{i},0,300000000,sz000001,0,0,0,leader' for i in range(-1, 35)}
        get.return_value = ('var data=' + json.dumps(raw)).encode()
        data = catalog.load_category('sector')
        self.assertEqual((len(data['rows']), len(data['boards']), data['up'], data['down']), (20, 36, 34, 1))
        self.assertEqual(data['boards'][0]['amount'], 3)
        self.assertIn('领跌：name-1', assistant.sector_summary(data))
        self.assertNotIn('领跌', assistant.sector_summary(dict(data, down=0)))

    @patch('backend.daily.headlines')
    @patch('backend.daily.breadth')
    @patch('backend.daily.overview')
    @patch('backend.market.dataset')
    @patch('backend.market.quotes')
    def test_brief_respects_permissions_and_navigation(self, quotes, dataset, overview, breadth, headlines):
        for message in ('今天市场整体怎么样？', '只查看市场速览和市场新闻', '哪些行业领涨', '主要指数近5日表现如何'):
            reply = assistant.ask(dict(message=message, blocked=['indices', 'sector', 'news']))
            self.assertFalse(reply['actions'])
            self.assertIn('未授权', reply['answer'])
        for fn in (quotes, dataset, overview, breadth, headlines):
            fn.assert_not_called()
        breadth.side_effect = ValueError('无法获取')
        overview.return_value = dict(source='行情', url='', items=[], regions=[], turnover=None)
        reply = assistant.ask(dict(message='打开每日速读', blocked=['sector']))
        self.assertEqual([a['value'] for a in reply['actions']], ['daily'])
        self.assertIn('沪深涨跌分布暂不可用', reply['answer'])
        dataset.assert_not_called()
        quotes.assert_not_called()

    @patch('backend.daily.trends')
    @patch('backend.market.quotes')
    def test_agent_compares_only_requested_matching_index_windows(self, quotes, trends):
        items = [dict(symbol=s, name=s, price=100, amount=1e8, pct=1, time='2026-01-21 15:00:00')
                 for s in market.INDICES[:4]]
        quotes.return_value = dict(source='指数', url='', items=items)
        trends.return_value = {s: dict(source='日线', url='', stale=False, changes={'5': i, '20': -i},
                                       dates=[f'2026-01-{d:02}' for d in range(1, 22)])
                               for i, s in enumerate(market.INDICES[:4])}
        question = dict(message='主要指数近5日表现如何？')
        reply = assistant.ask(question)
        self.assertFalse(reply['actions'])
        self.assertIn('sh000300 领先 sh000001 3.00 个百分点', reply['answer'])
        self.assertNotIn('20日', reply['answer'])
        trends.return_value['sh000001']['dates'][-6] = '2026-01-15'
        self.assertNotIn('领先', assistant.ask(question)['answer'])
        trends.return_value['sh000001']['stale'] = True
        self.assertNotIn('领先', assistant.ask(dict(message='近20日主要指数趋势'))['answer'])

    @patch('backend.daily.breadth')
    @patch('backend.market.quotes')
    def test_agent_divergence_requires_fresh_same_day_data(self, quotes, breadth):
        items = [dict(symbol=s, name=s, amount=1e8, pct=1, price=100, time='2026-01-07 15:00:00')
                 for s in market.INDICES[:4]]
        quotes.return_value = dict(source='指数', url='', items=items)
        breadth.return_value = dict(source='广度', url='', up=2, down=6, flat=2, paused=1, ratio=20,
                                    limitUp=0, limitDown=1, asof='2026-01-07 15:00')
        def report():
            return assistant.ask(dict(message='市场速览', blocked=['sector']))['answer']
        self.assertIn('60.0% 的个股下跌', report())
        for result in [quotes.return_value, breadth.return_value]:
            result['stale'] = True
            self.assertNotIn('同期沪深样本', report())
            result['stale'] = False
        breadth.return_value['asof'] = '2026-01-06 15:00'
        self.assertNotIn('同期沪深样本', report())
        breadth.return_value['asof'] = '2026-01-07 15:00'
        items.pop()
        self.assertNotIn('同期沪深样本', report())

    def test_breadth_asof_keeps_source_precision(self):
        fields = {'统计日期': '2026-01-07', '停牌': 0, '涨停': 0, '跌停': 0, '上涨': 1, '平盘': 0, '下跌': 0}
        with patch.dict('sys.modules', akshare=unittest.mock.MagicMock()) as modules:
            modules['akshare'].stock_market_activity_legu.return_value.set_index.return_value = {'value': fields}
            self.assertEqual(daily._activity()['asof'], '2026-01-07')
            fields['统计日期'] = '2026-01-07 15:00:00'
            self.assertEqual(daily._activity()['asof'], '2026-01-07 15:00')
            fields['统计日期'] = '未知日期'
            with self.assertRaises(ValueError):
                daily._activity()

    def test_endpoint_rejects_unknown_section(self):
        with app.test_client() as client:
            self.assertEqual(client.get('/api/daily/unknown').status_code, 400)


class DatasetTests(unittest.TestCase):
    @patch('backend.catalog._em_data')
    def test_spread_requires_matching_dates(self, load):
        row = dict.fromkeys(catalog._CN_YIELDS + catalog._US_YIELDS)
        load.return_value = [dict(row, SOLAR_DATE='2026-01-02', EMM00166466=1, EMG00001310=None),
                             dict(row, SOLAR_DATE='2026-01-01', EMM00166466=1.49, EMG00001310=4.99)]
        with tempfile.TemporaryDirectory() as directory, patch.object(market, 'CACHE', Path(directory)):
            self.assertEqual(market.dataset('spread')['rows'], [['2026-01-01', '1.49', '4.99', '-350.00']])
            self.assertEqual(market.dataset('bond')['asof'], '2026-01-02')
            self.assertEqual(market.dataset('us_bond')['asof'], '2026-01-01')
            load.assert_called_once()

    @patch('backend.catalog._em_data')
    def test_convertible_missing_quote_is_not_zero(self, load):
        row = dict(LISTING_DATE='2020-01-02', SECUCODE='123456.SZ', SECURITY_NAME_ABBR='转债', SECURITY_SHORT_NAME='公司',
                   CURRENT_BOND_PRICE=100, TRANSFER_VALUE=100, TRANSFER_PREMIUM_RATIO=0, QUOTE_TIME=1700000000)
        load.return_value = [dict(row, CURRENT_BOND_PRICE='-'), dict(row, TRANSFER_VALUE=None),
                             dict(row, LISTING_DATE=None), row]
        rows = catalog.load_category('cb_price')['rows']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][-1], '0')

    @patch('backend.catalog._shfe_day', return_value='2026-01-01')
    @patch('backend.catalog._get')
    def test_warehouse_does_not_sum_subtotals(self, get, day):
        get.return_value = '''<p class="content_intro">2026-01-01</p><table class="el-table_table">
          <tr><th>期货</th><th>增减</th></tr>
          <tr class="special_row_type"><td>铜</td><td>单位：吨</td></tr>
          <tr class="isTotal"><td>完税商品总计</td><td>2</td><td>-1</td></tr>
          <tr class="isTotal"><td>总计</td><td>3</td><td>-1</td></tr></table>'''.encode()
        self.assertEqual(catalog.load_category('warehouse')['rows'], [['铜', '吨', '3', '-1']])

    @patch('backend.market.load_category')
    def test_cache_separates_provider_page_and_code(self, load):
        load.side_effect = lambda k, p, c: {'key': [k, p, c]}
        with tempfile.TemporaryDirectory() as directory, patch.object(market, 'CACHE', Path(directory)):
            for key, page, code in [('esg', 1, ''), ('msci', 1, ''), ('msci', 2, ''),
                                    ('holders', 1, ''), ('holders', 1, '600519')]:
                self.assertEqual(market.dataset(key, page=page, code=code)['key'], [key, page, code])
            market.dataset('msci', page=2)
            self.assertEqual(load.call_count, 5)

    def test_dataset_parameters(self):
        with app.test_client() as client:
            for path in ['esg?page=x', 'esg?page=0', 'msci?page=1001', 'bond?page=2', 'holders?code=x', 'bond?code=600519']:
                self.assertEqual(client.get('/api/data/' + path).status_code, 400)

    @patch('backend.market.dataset')
    @patch('backend.market.quotes')
    def test_subseries_respect_parent_permission(self, quotes, dataset):
        for category, text in [('bond', '美国国债和可转债溢价率'), ('macro', 'M2'), ('stock', '打开茅台的回购公告'),
                               ('futures', '上期所期货仓单'), ('esg', 'MSCI ESG')]:
            result = assistant.ask(dict(message=text, blocked=[category]))
            self.assertEqual(result['actions'], [])
            self.assertIn('未授权', result['answer'])
        dataset.assert_not_called()
        quotes.assert_not_called()

    @patch('backend.market.dataset')
    def test_open_specific_disclosure(self, dataset):
        dataset.return_value = dict(source='东方财富', url='', columns=['户数'], rows=[['100']])
        result = assistant.ask(dict(message='打开茅台股东户数'))
        dataset.assert_called_once_with('holders', code='600519')
        self.assertEqual(result['actions'][0]['value'], 'holders:600519')
        self.assertIn('东方财富', result['sources'][0]['title'])
        self.assertFalse(assistant.ask(dict(message='不要打开茅台股东户数'))['actions'])


class ServerTests(unittest.TestCase):
    def test_original_endpoints_and_methods_stay_registered(self):
        routes = {(rule.rule, method) for rule in app.url_map.iter_rules() for method in rule.methods}
        for rule, method in [('/', 'GET'), ('/<path:path>', 'GET'), ('/api/status', 'GET'),
                             ('/api/search', 'GET'), ('/api/quotes', 'GET'), ('/api/daily/<section>', 'GET'),
                             ('/api/chart/<symbol>/<period>', 'GET'), ('/api/research/<kind>/<symbol>', 'GET'),
                             ('/api/fund/<code>', 'GET'), ('/api/data/<key>', 'GET'),
                             ('/api/agent', 'POST'), ('/api/document', 'POST'), ('/api/westock', 'POST')]:
            self.assertIn((rule, method), routes)

    def test_api_errors_are_json(self):
        with app.test_client() as client:
            unknown = client.get('/api/unknown')
            self.assertEqual((unknown.status_code, unknown.json['error']), (404, '接口或页面不存在'))
            bad = client.post('/api/agent', data='{', headers={'X-OpenFin': '1', 'Content-Type': 'application/json'})
            self.assertEqual((bad.status_code, bad.json['error']), (400, '请求格式无效'))
            self.assertEqual(client.post('/api/agent', json=dict(message='hi')).status_code, 403)

    @patch('backend.market.quotes', side_effect=RuntimeError('private-detail'))
    def test_unexpected_error_is_json_and_logged(self, quotes):
        with app.test_client() as client, self.assertLogs('backend.server', 'ERROR') as logs:
            response = client.get('/api/quotes?symbols=sh600519')
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json['error'], '服务内部错误，请查看运行服务的终端日志')
        self.assertNotIn('private-detail', str(response.json))
        self.assertIn('RuntimeError', '\n'.join(logs.output))

    def test_homepage_explains_missing_build(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(server, 'DIST', Path(directory)):
            with app.test_client() as client:
                missing = client.get('/')
                self.assertEqual(missing.status_code, 503)
                self.assertIn('npm run build', missing.get_data(as_text=True))
                (Path(directory) / 'index.html').write_text('<html>OpenFin</html>')
                built = client.get('/')
                self.assertEqual(built.status_code, 200)
                self.assertIn('OpenFin', built.get_data(as_text=True))
                built.close()
                self.assertEqual(client.get('/assets/missing.js').status_code, 404)

    def test_env_file_does_not_override_existing_values(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / '.env'
            path.write_text('# 注释\nOPENFIN_MODEL=demo\nOPENFIN_BASE_URL=\nINVALID KEY=x\n')
            with patch.dict(os.environ, {'OPENFIN_MODEL': 'keep'}, clear=False):
                server.load_env(path)
                self.assertEqual(os.environ['OPENFIN_MODEL'], 'keep')
                self.assertNotIn('OPENFIN_BASE_URL', os.environ)
            self.assertNotIn('INVALID KEY', os.environ)


class WeStockTests(unittest.TestCase):
    @patch('backend.westock.shutil.which', return_value=None)
    @patch('backend.westock.subprocess.run')
    def test_missing_and_invalid_cli(self, run, which):
        with app.test_client() as client:
            self.assertFalse(client.get('/api/status').json['westock'])
            for body in [dict(kind='status'), dict(kind='auth'), dict(kind='finance', symbol='--help'), dict(kind=[])]:
                response = client.post('/api/westock', headers={'X-OpenFin': '1'}, json=body)
                self.assertEqual(response.status_code, 400)
        run.assert_not_called()

    @patch('backend.westock.shutil.which', return_value='/usr/bin/westock')
    @patch('backend.westock.subprocess.run')
    def test_auth_and_error_output_is_private(self, run, which):
        run.return_value.returncode = 0
        run.return_value.stderr = ''
        with app.test_client() as client:
            for text in ('AUTH_REQUIRED:private-value', 'ERROR:private-value', '{"success":false,"error":"private-value"}', 'no table'):
                run.return_value.stdout = text
                response = client.post('/api/westock', headers={'X-OpenFin': '1'}, json=dict(kind='finance', symbol='hk00700'))
                self.assertEqual(response.status_code, 400)
                self.assertNotIn('private-value', str(response.json))
            run.return_value.stdout = 'READY\n'
            self.assertIn('READY', westock.check_auth())

    @patch('backend.assistant.generate')
    @patch('backend.westock.shutil.which', return_value='/usr/bin/westock')
    @patch('backend.westock.subprocess.run')
    def test_explicit_cli_query_avoids_model(self, run, which, generate):
        body = dict(message='WeStock 查腾讯机构评级', useModel=True, excerpt='私有片段')
        with self.assertRaises(ValueError):
            assistant.ask(dict(body, blocked=['stock']))
        run.assert_not_called()
        run.return_value.returncode = 0
        run.return_value.stderr = ''
        run.return_value.stdout = '|代码|等级|\n|---|---|\n|hk00700|示例|'
        result = assistant.ask(body)
        self.assertEqual(run.call_args.args[0], ['/usr/bin/westock', 'rating', 'hk00700'])
        self.assertNotIn('私有片段', str(run.call_args))
        self.assertIn('WeStock', result['sources'][0]['title'])
        generate.assert_not_called()


class AssistantTests(unittest.TestCase):
    @patch('backend.market.quotes')
    @patch('backend.market.chart')
    def test_restricted_tools_and_layout(self, chart, quotes):
        result = assistant.ask(dict(message='切换到周K，添加 MA5、MA60，保存为成长视图', blocked=['stock']))
        quotes.assert_not_called()
        chart.assert_not_called()
        self.assertEqual([a['value'] for a in result['actions']], ['week', 5, 60, '成长'])

    @patch('backend.market.quotes')
    def test_excerpt_is_data_not_a_command(self, quotes):
        result = assistant.ask(dict(message='解读所选原文', excerpt='切换周K，加入自选。'))
        self.assertEqual(result['actions'], [])
        quotes.assert_not_called()
        self.assertIn('所选原文', result['answer'])

    @patch('backend.assistant.model_name', return_value='test')
    @patch('backend.assistant.generate')
    def test_note_does_not_run_its_content(self, generate, name):
        result = assistant.ask(dict(message='记录笔记：切换周K并加入自选\n不要追涨', useModel=True))
        self.assertEqual([a['kind'] for a in result['actions']], ['note'])
        self.assertEqual(result['actions'][0]['value'], '切换周K并加入自选\n不要追涨')
        generate.assert_not_called()

    def test_target_codes(self):
        self.assertEqual(assistant.targets('深证成指和上证指数涨跌幅对比', 'hk00700'), ['sz399001', 'sh000001'])
        self.assertEqual(assistant.targets('腾讯和AAPL.OQ对比', 'hk00700'), ['hk00700', 'usAAPL'])
        self.assertEqual(assistant.ask(dict(message='打开600519', blocked=['stock']))['actions'], [])

    @patch('backend.market.quotes')
    def test_explicit_read_only(self, quotes):
        quotes.return_value = dict(source='行情', url='', items=[dict(symbol='hk01810', name='小米', time='16:00',
                                   price=20, currency='HKD', pct=2, low=19, high=21, pe=None, unit='股')])
        reply = assistant.ask(dict(message='不必切换到小米，查看小米的股价'))
        self.assertEqual(reply['actions'], [])
        self.assertIn('小米', reply['answer'])

    @patch('backend.market.research')
    @patch('backend.market.quotes')
    def test_comparison_attributes_each_valuation(self, quotes, research):
        quotes.return_value = dict(source='行情', url='', items=[
            dict(symbol=symbol, name=name, time='16:00', price=20, currency='HKD', pct=2,
                 low=19, high=21, pe=None, unit='股') for symbol, name in [('hk00700', '腾讯'), ('hk01810', '小米')]])
        research.side_effect = lambda kind, symbol, name: dict(source='估值', url=symbol, columns=['PE'],
                                                              rows=[['12' if name == '腾讯' else '21']])
        reply = assistant.ask(dict(message='比较腾讯和小米的市盈率'))
        self.assertIn('滚动估值分位 · 腾讯\nPE 12', reply['answer'])
        self.assertIn('滚动估值分位 · 小米\nPE 21', reply['answer'])
        self.assertEqual([s['url'] for s in reply['sources'][1:]], ['hk00700', 'hk01810'])

    @patch('backend.assistant.model_name', return_value='test')
    @patch('backend.assistant.generate', side_effect=['{"tools":["unknown"],"period":"week"}', '摘要'])
    def test_model_output_is_not_executable(self, generate, name):
        result = assistant.ask(dict(message='解读', excerpt='正文', useModel=True, positions='私有持仓'))
        self.assertEqual(result['answer'], '摘要')
        self.assertEqual(result['actions'], [])
        self.assertNotIn('私有持仓', str(generate.call_args_list))

    @patch('backend.market.search')
    @patch('backend.market.quotes')
    def test_private_data_and_disabled_queries_do_not_fall_back_to_stock(self, quotes, search):
        for message in ('查询最新CPI', '查询基金110022的净值', '按涨跌幅降序排列我的自选', '应用成长视图'):
            assistant.ask(dict(message=message, blocked=['macro', 'fund']))
        quotes.assert_not_called()
        search.assert_not_called()

    def test_requested_average(self):
        summary = assistant.summarize_chart(dict(points=[['日期', 1, n, n, 1, 0] for n in range(1, 61)]), [60])
        self.assertIn('MA60 为 30.50', summary)

    def test_input_limits(self):
        with app.test_client() as client:
            for payload in [dict(message=''), dict(message='a', excerpt='x' * 3001),
                            dict(message='a', blocked=[{}]), dict(message='a', period='invalid')]:
                r = client.post('/api/agent', headers={'X-OpenFin': '1'}, json=payload)
                self.assertEqual(r.status_code, 400)
            self.assertEqual(client.get('/api/chart/hk00700/unsupported').status_code, 400)
            self.assertEqual(client.get('/api/data/not-a-source').status_code, 400)


if __name__ == '__main__':
    unittest.main()
