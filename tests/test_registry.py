import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import market
from backend.registry import Provider, Registry, TtlCache
from backend.server import app


class RegistryTests(unittest.TestCase):
    def make_registry(self, directory, fail_threshold=2):
        r = Registry(gap_ms=0, local_concurrency=2, fail_threshold=fail_threshold, cooldown_sec=30,
                     fail_cache_sec=10, ttl_sec=60, stale_sec=300)
        r.POLICY_PATH = Path(directory) / 'provider-policy.json'
        r.PROBE_PATH = Path(directory) / 'probe-report.json'
        return r

    def test_cache_ttl_stale_and_eviction(self):
        cache = TtlCache(ttl_sec=0.02, stale_sec=0.06, limit=2)
        cache.set('a', {'v': 1})
        self.assertEqual(cache.get('a'), {'v': 1})
        time.sleep(0.03)
        self.assertIsNone(cache.get('a'))
        self.assertEqual(cache.get_stale('a'), {'v': 1})
        cache.set('b', 2)
        cache.set('c', 3)
        self.assertIsNone(cache.get_stale('a'))

    def test_fallback_order_and_policy(self):
        with tempfile.TemporaryDirectory() as directory:
            r = self.make_registry(directory)
            calls = []
            r.register(Provider('tx_quote', 'quote', '腾讯证券', 'tx',
                                lambda args, timeout=5, refresh=False: (calls.append('tx'), {'items': [1]})[1],
                                {'codes': ['sh600519']}))
            r.register(Provider('sina_quote', 'quote', '新浪财经', 'sina',
                                lambda args, timeout=5, refresh=False: (calls.append('sina'), {'items': [2]})[1],
                                {'codes': ['sh600519']}))
            result = r.call('quote', {'codes': ['sh600519']})
            self.assertTrue(result['ok'])
            self.assertEqual(result['provider'], 'tx_quote')
            self.assertEqual(calls, ['tx'])

            with self.assertRaises(ValueError):
                r.set_policy({'unknown': ['tx_quote']})
            catalog = r.set_policy({'quote': ['sina_quote', 'tx_quote', 'bad_id']})
            cap = next(c for c in catalog['capabilities'] if c['capability'] == 'quote')
            self.assertEqual(cap['selected'], ['sina_quote', 'tx_quote'])
            self.assertTrue(cap['has_policy'])
            result = r.call('quote', {'codes': ['sh600519']}, refresh=True)
            self.assertEqual(result['provider'], 'sina_quote')
            self.assertEqual(calls, ['tx', 'sina'])
            self.assertEqual(r.set_policy({'quote': ['bad_id']})['capabilities'][0]['selected'],
                             ['tx_quote', 'sina_quote'])

    def test_circuit_breaker_skips_failing_provider(self):
        with tempfile.TemporaryDirectory() as directory:
            r = self.make_registry(directory, fail_threshold=1)
            hits = []
            def broken(args, timeout=5, refresh=False):
                hits.append('bad')
                raise ValueError('上游超时')
            def healthy(args, timeout=5, refresh=False):
                hits.append('good')
                return {'items': ['ok']}
            r.register(Provider('bad_quote', 'quote', '坏源', 'bad', broken, {}))
            r.register(Provider('good_quote', 'quote', '好源', 'good', healthy, {}))
            r.call('quote', {}, refresh=True)
            r.call('quote', {}, refresh=True)  # 第二次坏源已熔断
            self.assertEqual(hits, ['bad', 'good', 'good'])
            self.assertIn('bad_quote', r.get_stats()['circuit_open'])
            self.assertIn('熔断中', r.call('quote', {}, refresh=True)['attempts'][0]['error'])

    def test_cache_hit_coalescing_and_swr(self):
        with tempfile.TemporaryDirectory() as directory:
            r = self.make_registry(directory, )
            r.cache.ttl = 0.03
            loads = []
            def slow(args, timeout=5, refresh=False):
                loads.append(1)
                time.sleep(0.06)
                return {'items': [1]}
            r.register(Provider('tx_quote', 'quote', '腾讯证券', 'tx', slow, {}))
            results = []
            threads = [threading.Thread(target=lambda: results.append(r.call('quote', {}))) for _ in range(3)]
            [t.start() for t in threads]
            [t.join(timeout=3) for t in threads]
            self.assertEqual(len(loads), 1)
            self.assertEqual(len(results), 3)
            self.assertEqual(r.call('quote', {})['items'], [1])
            time.sleep(0.04)
            stale = r.call('quote', {}, swr=True)
            self.assertTrue(stale['stale'])
            time.sleep(0.15)
            self.assertEqual(r.get_stats()['cache_hits'], 1)
            self.assertEqual(r.get_stats()['coalesced'], 2)
            self.assertEqual(r.get_stats()['swr_served'], 1)
            self.assertGreaterEqual(len(loads), 2)

    def test_probe_reorders_by_health_and_persists(self):
        with tempfile.TemporaryDirectory() as directory:
            r = self.make_registry(directory)
            r.register(Provider('first_quote', 'quote', '首源', 'first',
                                lambda args, timeout=5, refresh=False: (_ for _ in ()).throw(ValueError('down')), {}))
            r.register(Provider('second_quote', 'quote', '备源', 'second',
                                lambda args, timeout=5, refresh=False: {'items': [1]}, {}))
            report = r.probe(gap_ms=0)
            self.assertEqual(report['order']['quote'], ['second_quote'])
            self.assertTrue(report['probed_at'])
            self.assertTrue(Path(r.PROBE_PATH).exists())
            fresh = self.make_registry(directory)
            fresh.register(Provider('first_quote', 'quote', '首源', 'first',
                                    lambda args, timeout=5, refresh=False: {'items': [1]}, {}))
            fresh.register(Provider('second_quote', 'quote', '备源', 'second',
                                    lambda args, timeout=5, refresh=False: {'items': [1]}, {}))
            fresh.load()
            self.assertEqual(fresh.get_catalog()['capabilities'][0]['selected'], ['second_quote', 'first_quote'])

    def test_http_endpoints(self):
        client = app.test_client()
        headers = {'X-OpenFin': '1'}
        self.assertEqual(client.post('/api/providers', json={}).status_code, 403)
        res = client.get('/api/providers')
        self.assertEqual(res.status_code, 200)
        caps = {c['capability'] for c in res.get_json()['capabilities']}
        self.assertTrue({'quote', 'chart', 'dataset'} <= caps)
        stats = client.get('/api/provider-stats')
        self.assertEqual(stats.status_code, 200)
        self.assertIn('circuit_open', stats.get_json())
        bad = client.post('/api/providers', headers=headers, json={'policy': {'quote': ['not_a_provider']}})
        self.assertEqual(bad.status_code, 200)
        self.assertNotIn('not_a_provider', bad.get_json()['capabilities'][0]['selected'])
        with patch('backend.registry.registry.set_policy') as setter:
            setter.return_value = {}
            client.post('/api/providers', headers=headers, json={'policy': {'quote': ['tx_quote']}})
            setter.assert_called_once_with({'quote': ['tx_quote']})
        with patch('backend.registry.registry.probe', return_value={'probed_at': 'now', 'order': {}, 'results': []}):
            probe = client.post('/api/providers', headers=headers, json={'probe': True})
            self.assertEqual(probe.status_code, 200)
            self.assertEqual(probe.get_json()['probed_at'], 'now')
            self.assertIn('catalog', probe.get_json())


    def test_failure_keeps_last_good_value_and_breaker_half_open(self):
        with tempfile.TemporaryDirectory() as directory:
            r = self.make_registry(directory, fail_threshold=1)
            r.cooldown_sec = 0.05
            state = {'ok': True}

            def loader(args, timeout=5, refresh=False):
                if not state['ok']:
                    raise ValueError('down')
                return {'items': [1]}

            r.register(Provider('tx_quote', 'quote', '腾讯证券', 'tx', loader, {}))
            self.assertEqual(r.call('quote', {})['items'], [1])
            state['ok'] = False
            degraded = r.call('quote', {}, refresh=True)
            self.assertEqual(degraded['items'], [1])
            self.assertIn('tx_quote', r.get_stats()['circuit_open'])
            time.sleep(0.06)
            self.assertNotIn('tx_quote', r.get_stats()['circuit_open'])
            state['ok'] = True
            self.assertEqual(r.call('quote', {}, refresh=True)['items'], [1])

    def test_policy_reset_and_runtime_stats(self):
        client = app.test_client()
        headers = {'X-OpenFin': '1'}
        market.registry.cache.clear()
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(market, 'CACHE', Path(directory)), \
                patch.object(market, '_quotes_tx', return_value={'items': [{'symbol': 'sh600519'}]}):
            self.assertEqual(client.get('/api/quotes?symbols=sh600519').status_code, 200)
            self.assertEqual(client.get('/api/quotes?symbols=sh600519').status_code, 200)
            stats = client.get('/api/provider-stats').get_json()
            self.assertGreaterEqual(stats['calls'], 1)
            self.assertGreaterEqual(stats['cache_hits'], 1)
            catalog = client.get('/api/providers').get_json()
            tx = next(p for p in catalog['capabilities'] if p['capability'] == 'quote'
                      for p in p['providers'] if p['id'] == 'tx_quote')
            self.assertGreaterEqual(tx['runtime_ok'], 1)
            changed = client.post('/api/providers', headers=headers,
                                  json={'policy': {'quote': ['sina_quote']}}).get_json()
            self.assertTrue(next(c for c in changed['capabilities'] if c['capability'] == 'quote')['has_policy'])
            reset = client.post('/api/providers', headers=headers, json={'policy': {}}).get_json()
            self.assertFalse(any(c['has_policy'] for c in reset['capabilities']))
        market.registry.cache.clear()

    def test_research_module_import(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(market, 'CACHE', Path(directory)), \
                patch('backend.research.news', return_value={'items': [{'title': 'test'}]}):
            market.registry.cache.clear()
            data = market.research('news', 'sh600519', '贵州茅台', refresh=True)
            self.assertEqual(data['items'], [{'title': 'test'}])
            market.registry.cache.clear()


if __name__ == '__main__':
    unittest.main()
