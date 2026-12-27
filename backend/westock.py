import os
import re
import shutil
import subprocess
import time

from .registry import Provider, registry


SOURCE = 'https://skillhub.cn/skills/tencent-adm/westock-data'
QUERIES = {
    'rating': ('机构评级', 'rating', ()),
    'consensus': ('一致预期', 'consensus', ()),
    'dividend': ('分红派息', 'dividend', ('--years', '5')),
    'technical': ('技术指标', 'technical', ()),
    'finance': ('财务报表', 'finance', ('--limit', '4')),
    'shareholder': ('股东信息', 'shareholder', ()),
    'buyback': ('股份回购', 'buyback', ()),
}


def installed():
    return bool(shutil.which('westock'))


def _run(*args):
    executable = shutil.which('westock')
    if not executable:
        raise ValueError('未安装 WeStock CLI 或不在服务端 PATH 中，请查看数据分类 → 股票数据库 → WeStock。')
    env = {k: os.environ[k] for k in ('HOME', 'PATH', 'LANG', 'USERPROFILE', 'APPDATA', 'LOCALAPPDATA',
                                     'SYSTEMROOT', 'XDG_CONFIG_HOME', 'TEMP', 'TMP') if k in os.environ}
    try:
        result = subprocess.run([executable, *args], stdin=subprocess.DEVNULL, capture_output=True,
                                encoding='utf-8', errors='replace', timeout=20, env=env)
    except (OSError, subprocess.TimeoutExpired):
        raise ValueError('WeStock CLI 无法启动或响应超时。') from None
    text = result.stdout.strip()
    if 'AUTH_REQUIRED:' in text or 'AUTH_REQUIRED:' in result.stderr:
        raise ValueError('WeStock 尚未授权，请在运行服务的系统用户下执行 westock auth status 并按文档完成授权。')
    if result.returncode or not text or text.startswith(('{', '[{', 'ERROR:')):
        raise ValueError('WeStock 未返回数据，请在本机检查 CLI 版本、授权及标的覆盖范围。')
    return text


def check_auth():
    if _run('auth', 'status') != 'READY':
        raise ValueError('无法确认 WeStock 授权状态，请在本机检查 CLI。')
    return 'CLI 已报告 READY，实际可查询范围以单次取数为准。'


def _query(kind, symbol):
    if kind not in QUERIES or not re.fullmatch(r'(?:sh|sz|bj)\d{6}|hk\d{5}|us[A-Z]{1,6}(?:\.(?:OQ|N))?', symbol):
        raise ValueError('请选择支持的 WeStock 查询和单只沪深京、港股或美股。')
    symbol = symbol.split('.')[0]
    label, command, flags = QUERIES[kind]
    text = _run(command, symbol, *flags)
    if len(text) > 100000 or not re.search(r'(?m)^\s*\|?\s*:?-{2,}:?\s*\|.*\n[ \t]*\S.*\|', text):
        raise ValueError('WeStock 暂无可展示的表格，或返回格式已变化。')
    return dict(source='腾讯自选股 · WeStock Data', url=SOURCE, fetched=int(time.time()),
                title=f'{label} · {symbol}', text=text)


def query(kind, symbol):
    result = registry.call('westock', {'kind': kind, 'symbol': symbol})
    if not result.get('ok', True):
        raise ValueError(result.get('attempts', [{}])[0].get('error') or 'WeStock 暂无可用数据')
    return result


registry.register(Provider('ws_cli', 'westock', 'WeStock', 'westock <command>',
                           lambda args, timeout=20, refresh=False: _query(
                               args.get('kind', 'finance'), args.get('symbol', 'sh600519')),
                           {'kind': 'finance', 'symbol': 'sh600519'}, local=True, timeout=20))
