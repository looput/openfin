"""Capability × provider registry, adapted from the DSH Finance data-source layer.

Every provider is a named, probeable loader for one capability. The registry owns
provider ordering (default → probe report → user policy), caching with a stale
window, in-flight coalescing, source gates, short failure caching, circuit
breaking and per-provider counters. All state stays in <backend>/.cache/.
"""

import hashlib
import json
import math
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, Callable, Optional

CACHE_DIR = Path(__file__).parent / '.cache'
CACHE_DIR.mkdir(parents=True, exist_ok=True)
POLICY_PATH = CACHE_DIR / 'provider-policy.json'
PROBE_PATH = CACHE_DIR / 'probe-report.json'


@dataclass
class Provider:
    id: str
    capability: str
    family: str
    endpoint: str
    loader: Callable[..., dict]
    sample_args: dict = field(default_factory=dict)
    applies: Optional[Callable[[dict], bool]] = None
    local: bool = False
    timeout: float = 8.0


def family_of(provider_id: str) -> str:
    prefix = provider_id.split('_', 1)[0]
    return {
        'tx': '腾讯证券',
        'sina': '新浪财经',
        'ak': 'AKShare',
        'em': '东方财富',
        'ws': 'WeStock',
    }.get(prefix, prefix)


class TtlCache:
    """In-memory TTL cache with a stale-while-revalidate window and bounded size."""

    def __init__(self, ttl_sec=60, stale_sec=600, limit=256):
        self.ttl = ttl_sec
        self.stale = stale_sec
        self.limit = limit
        self._data: dict[str, tuple[float, float, Any]] = {}

    def get(self, key: str):
        item = self._data.get(key)
        if not item:
            return None
        expires, stale_until, value = item
        now = time.monotonic()
        if now > stale_until:
            self._data.pop(key, None)
            return None
        return value if now <= expires else None

    def get_stale(self, key: str):
        item = self._data.get(key)
        if not item:
            return None
        if time.monotonic() > item[1]:
            self._data.pop(key, None)
            return None
        return item[2]

    def peek(self, key: str):
        """Last known value within the stale window, without evicting it."""
        item = self._data.get(key)
        if not item or time.monotonic() > item[1]:
            return None
        return item[2]

    def set(self, key: str, value: Any, ttl_sec: Optional[float] = None):
        now = time.monotonic()
        ttl = self.ttl if ttl_sec is None else ttl_sec
        if len(self._data) >= self.limit:
            oldest = min(self._data, key=lambda k: self._data[k][1])
            self._data.pop(oldest, None)
        self._data[key] = (now + ttl, now + max(ttl, self.stale), value)

    def clear(self):
        self._data.clear()


class RateLimiter:
    """Serial gap between public HTTP requests so sources are not hammered."""

    def __init__(self, gap_ms=800):
        self.gap = gap_ms / 1000
        self.last = 0.0
        self.lock = threading.Lock()

    def wait(self):
        with self.lock:
            delay = self.last + self.gap - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            self.last = time.monotonic()


class Semaphore:
    def __init__(self, limit=4):
        self.slot = threading.BoundedSemaphore(max(1, limit))

    def run(self, fn):
        with self.slot:
            return fn()


class Registry:
    def __init__(self, gap_ms=800, local_concurrency=4, fail_threshold=2, cooldown_sec=60,
                 fail_cache_sec=15, ttl_sec=60, stale_sec=600):
        self.providers: dict[str, Provider] = {}
        self.POLICY_PATH = POLICY_PATH
        self.PROBE_PATH = PROBE_PATH
        self.order: dict[str, list[str]] = {}
        self.policy: dict[str, list[str]] = {}
        self.health: dict[str, dict] = {}
        self.probed_at: Optional[str] = None
        self.cache = TtlCache(ttl_sec, stale_sec)
        self.http_gate = RateLimiter(gap_ms)
        self.local_gate = Semaphore(local_concurrency)
        self.fail_threshold = fail_threshold
        self.cooldown_sec = cooldown_sec
        self.fail_cache_sec = fail_cache_sec
        self.lock = threading.RLock()
        self.inflight: dict[str, threading.Event] = {}
        self.breaker: dict[str, dict] = {}
        self.stats = dict(calls=0, cache_hits=0, coalesced=0, swr_served=0, background_refreshes=0,
                          latency_ms=0.0, latency_count=0, by_provider={})
        self.load()

    def register(self, provider: Provider, first=False):
        with self.lock:
            self.providers[provider.id] = provider
            order = self.order.setdefault(provider.capability, [])
            if provider.id not in order:
                if first:
                    order.insert(0, provider.id)
                else:
                    order.append(provider.id)
            # 用户策略和探测报告只保留已注册的 provider。
            for name in ('policy', 'health'):
                if provider.capability in getattr(self, name):
                    if isinstance(getattr(self, name)[provider.capability], dict):
                        getattr(self, name)[provider.capability].pop(provider.id, None)
                    else:
                        getattr(self, name)[provider.capability] = [
                            p for p in getattr(self, name)[provider.capability] if p in self.providers
                        ]

    def capabilities(self):
        return sorted({p.capability for p in self.providers.values()})

    def _effective_order(self, capability: str, args: dict, filter_applies=True) -> list[str]:
        base = self.policy.get(capability) or self.order.get(capability) or []
        result = []
        for pid in base:
            meta = self.providers.get(pid)
            if meta and meta.capability == capability and (
                not filter_applies or meta.applies is None or meta.applies(args)
            ):
                result.append(pid)
        return result

    def _circuit_open(self, pid: str) -> bool:
        b = self.breaker.get(pid)
        if not b:
            return False
        if time.monotonic() < b['until']:
            return b['fails'] >= self.fail_threshold
        self.breaker.pop(pid, None)
        return False

    def _trip(self, pid: str):
        b = self.breaker.setdefault(pid, dict(fails=0, until=0.0))
        # 已熔断的源不再累加失败、不延长冷却期，到期后半开重试。
        if time.monotonic() < b['until'] and b['fails'] >= self.fail_threshold:
            return
        b['fails'] += 1
        if b['fails'] >= self.fail_threshold:
            b['until'] = time.monotonic() + self.cooldown_sec

    def _gate(self, meta: Provider, fn):
        if meta.local:
            return self.local_gate.run(fn)
        self.http_gate.wait()
        return fn()

    def _record(self, pid: str, ok: bool, ms: float):
        entry = self.stats['by_provider'].setdefault(pid, dict(ok=0, fail=0, ms=0.0))
        entry['ok' if ok else 'fail'] += 1
        entry['ms'] += ms

    def get_stats(self):
        with self.lock:
            by = {
                pid: dict(ok=v['ok'], fail=v['fail'],
                          avg_ms=round(v['ms'] / (v['ok'] + v['fail']), 1))
                for pid, v in self.stats['by_provider'].items()
            }
            calls = self.stats['calls']
            return dict(
                calls=calls,
                cache_hits=self.stats['cache_hits'],
                coalesced=self.stats['coalesced'],
                swr_served=self.stats['swr_served'],
                background_refreshes=self.stats['background_refreshes'],
                hit_rate=round(100 * (self.stats['cache_hits'] + self.stats['coalesced']) / calls, 1) if calls else 0,
                avg_latency_ms=round(self.stats['latency_ms'] / self.stats['latency_count'], 1)
                if self.stats['latency_count'] else 0,
                by_provider=by,
                circuit_open=sorted(pid for pid, b in self.breaker.items()
                                    if b['fails'] >= self.fail_threshold and time.monotonic() < b['until']),
            )

    def get_catalog(self):
        with self.lock:
            result = []
            for cap in self.capabilities():
                order = self._effective_order(cap, {}, filter_applies=False)
                items = []
                for pid in self.order.get(cap, []):
                    meta = self.providers.get(pid)
                    if not meta:
                        continue
                    health = self.health.get(cap, {}).get(pid)
                    runtime = self.stats['by_provider'].get(pid)
                    items.append(dict(id=pid, family=meta.family, endpoint=meta.endpoint,
                                      ok=None if health is None else health.get('ok'),
                                      latency_ms=None if health is None else health.get('latency_ms'),
                                      runtime_ok=runtime['ok'] if runtime else 0,
                                      runtime_fail=runtime['fail'] if runtime else 0,
                                      runtime_avg_ms=runtime['ms'] / (runtime['ok'] + runtime['fail'])
                                      if runtime and (runtime['ok'] + runtime['fail']) else None,
                                      selected=pid in order, circuit_open=self._circuit_open(pid)))
                result.append(dict(capability=cap, selected=order,
                                   has_policy=cap in self.policy, providers=items))
            return dict(probed_at=self.probed_at, capabilities=result, stats=self.get_stats())

    def _key(self, capability: str, args: dict) -> str:
        clean = {k: v for k, v in args.items() if k != '_refresh'}
        raw = capability + ':' + json.dumps(clean, sort_keys=True, ensure_ascii=False, default=str)
        return hashlib.sha256(raw.encode()).hexdigest()[:32]

    def call(self, capability: str, args: dict, refresh=False, swr=False, timeout=None):
        key = self._key(capability, args)
        if not refresh:
            hit = self.cache.get(key)
            if hit is not None:
                with self.lock:
                    self.stats['cache_hits'] += 1
                return hit
            if swr:
                stale = self.cache.get_stale(key)
                if stale is not None:
                    with self.lock:
                        self.stats['swr_served'] += 1
                        self.stats['background_refreshes'] += 1
                    executor = ThreadPoolExecutor(1)
                    executor.submit(self._run, capability, args, key, False, timeout)
                    executor.shutdown(wait=False)
                    return dict(stale, stale=True)

        return self._run(capability, args, key, refresh, timeout)

    def _run(self, capability: str, args: dict, key: str, refresh: bool, timeout):
        with self.lock:
            event = self.inflight.get(key)
            if event is None:
                event = threading.Event()
                self.inflight[key] = event
                owner = True
            else:
                owner = False
                self.stats['coalesced'] += 1
        if not owner:
            event.wait()
            return self.cache.get_stale(key)
        started = time.monotonic()
        try:
            result = self._attempt(capability, args, timeout)
            degraded = None
            if result.get('ok', True):
                self.cache.set(key, result)
            else:
                # 失败不覆盖上一次成功值：短期保留旧值供降级读取，或缓存失败避免反复等超时。
                previous = self.cache.peek(key)
                if previous is not None:
                    degraded = dict(previous, stale=True, degraded=True)
                    self.cache.set(key, previous, self.fail_cache_sec)
                else:
                    self.cache.set(key, result, self.fail_cache_sec)
            with self.lock:
                self.stats['calls'] += 1
                self.stats['latency_ms'] += (time.monotonic() - started) * 1000
                self.stats['latency_count'] += 1
            return degraded if degraded is not None else result
        finally:
            with self.lock:
                self.inflight.pop(key, None)
                event.set()

    def _attempt(self, capability: str, args: dict, timeout):
        order = self._effective_order(capability, args)
        attempts = []
        for pid in order:
            meta = self.providers[pid]
            if self._circuit_open(pid):
                attempts.append(dict(provider=pid, error='熔断中，冷却后重试'))
                continue
            started = time.monotonic()
            try:
                data = self._gate(meta, lambda: meta.loader(dict(args), timeout=timeout or meta.timeout,
                                                            refresh=bool(args.get('_refresh', False))))
                data = dict(data, source=data.get('source') or meta.family,
                            provider=pid, fetched=data.get('fetched', int(time.time())))
                self._record(pid, True, (time.monotonic() - started) * 1000)
                with self.lock:
                    self.breaker.pop(pid, None)
                return dict(data, ok=True, attempts=attempts)
            except Exception as exc:
                msg = str(exc)[:200]
                attempts.append(dict(provider=pid, error=msg))
                self._record(pid, False, (time.monotonic() - started) * 1000)
                self._trip(pid)
        return dict(ok=False, error=f'{capability} 的全部数据源暂不可用', attempts=attempts,
                    source='', fetched=int(time.time()))

    def probe(self, gap_ms=None):
        """Probe every registered provider: HTTP sources stay serial, local sources run in parallel."""
        old_gap = None
        if gap_ms is not None:
            old_gap = self.http_gate.gap
            self.http_gate.gap = gap_ms / 1000

        def one(meta):
            started = time.monotonic()
            try:
                self._gate(meta, lambda: meta.loader(dict(meta.sample_args), timeout=meta.timeout))
                ok, error = True, None
            except Exception as exc:
                ok, error = False, str(exc)[:200]
            return dict(capability=meta.capability, provider=meta.id, family=meta.family,
                        endpoint=meta.endpoint, ok=ok, error=error,
                        latency_ms=round((time.monotonic() - started) * 1000, 1))

        try:
            metas = list(self.providers.values())
            results = [one(meta) for meta in metas if not meta.local]
            local = [meta for meta in metas if meta.local]
            if local:
                with ThreadPoolExecutor(max_workers=4) as pool:
                    results.extend(pool.map(one, local))
        finally:
            if old_gap is not None:
                self.http_gate.gap = old_gap
        results.sort(key=lambda r: r['provider'])
        order = {}
        for cap in self.capabilities():
            order[cap] = [r['provider'] for r in results if r['capability'] == cap and r['ok']]
        report = dict(probed_at=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                      results=results, order=order)
        self.apply_report(report)
        self._atomic(self.PROBE_PATH, report)
        return report

    def apply_report(self, report: dict):
        with self.lock:
            self.probed_at = report.get('probed_at')
            self.health = {cap: {r['provider']: r for r in report.get('results', []) if r['capability'] == cap}
                           for cap in self.capabilities()}
            for cap, order in (report.get('order') or {}).items():
                known = [p for p in order if p in self.providers and self.providers[p].capability == cap]
                if known:
                    self.order[cap] = known + [p for p in self.order.get(cap, []) if p not in known]
            self.cache.clear()

    def set_policy(self, policy: dict):
        if not isinstance(policy, dict):
            raise ValueError('策略格式无效')
        clean = {}
        for cap, selected in policy.items():
            if cap not in self.capabilities() or not isinstance(selected, list):
                raise ValueError(f'无效的数据能力：{cap}')
            valid = [p for p in selected if isinstance(p, str) and p in self.providers
                     and self.providers[p].capability == cap]
            if valid:
                clean[cap] = list(dict.fromkeys(valid))
        with self.lock:
            self.policy = clean
            self.cache.clear()
            self._atomic(self.POLICY_PATH, clean)
        return self.get_catalog()

    def load(self):
        try:
            report = json.loads(self.PROBE_PATH.read_text(encoding='utf-8'))
            self.apply_report(report)
        except (OSError, ValueError):
            pass
        try:
            data = json.loads(self.POLICY_PATH.read_text(encoding='utf-8'))
            if isinstance(data, dict):
                self.policy = {cap: [p for p in sel if p in self.providers
                                     and self.providers[p].capability == cap]
                               for cap, sel in data.items() if isinstance(sel, list)}
        except (OSError, ValueError):
            pass

    @staticmethod
    def _atomic(path: Path, payload: dict):
        with NamedTemporaryFile('w', dir=path.parent, delete=False, encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False, allow_nan=False, indent=2)
        Path(f.name).replace(path)


registry = Registry()
