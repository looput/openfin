import os
from pathlib import Path
from flask import Flask, jsonify, request, send_from_directory
from . import daily, market, westock
from .assistant import ask, model_name
from .documents import extract
from .registry import registry

app = Flask(__name__, static_folder=None)
app.config['MAX_CONTENT_LENGTH'] = 8 * 1024 * 1024
app.json.ensure_ascii = False


@app.before_request
def check_request():
    if request.method == 'POST' and request.headers.get('X-OpenFin') != '1':
        return jsonify(error='请使用本地工作台'), 403


@app.errorhandler(ValueError)
def invalid(error):
    return jsonify(error=str(error)), 400


@app.errorhandler(413)
def too_large(_):
    return jsonify(error='文件不能超过 8 MB'), 413


@app.get('/api/status')
def status():
    return jsonify(model=model_name(), westock=westock.installed(),
                   queries={key: item[0] for key, item in westock.QUERIES.items()},
                   series=[dict(id=key, parent=item[0], label=item[1]) for key, item in market.SERIES.items()])


@app.get('/api/providers')
def providers():
    return jsonify(registry.get_catalog())


@app.post('/api/providers')
def providers_update():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ValueError('无效的数据源操作')
    if body.get('probe') is True:
        return jsonify(dict(registry.probe(), catalog=registry.get_catalog()))
    if 'policy' in body:
        return jsonify(registry.set_policy(body['policy']))
    raise ValueError('请提供 policy 或 probe 参数')


@app.get('/api/provider-stats')
def provider_stats():
    return jsonify(registry.get_stats())


@app.post('/api/westock')
def westock_data():
    body = request.get_json()
    if not isinstance(body, dict) or not isinstance(body.get('kind'), str) or not isinstance(body.get('symbol', ''), str):
        raise ValueError('无效的 WeStock 查询')
    if body['kind'] == 'status':
        return jsonify(status=westock.check_auth())
    return jsonify(westock.query(body['kind'], body.get('symbol', '')))


@app.get('/api/search')
def search():
    try:
        return jsonify(items=market.search(request.args.get('q', '')))
    except Exception:
        return jsonify(error='搜索服务暂不可用，请稍后再试'), 502


@app.get('/api/quotes')
def quotes():
    codes = request.args.get('symbols', '').split(',')
    return jsonify(market.quotes(market.INDICES if codes == ['indices'] else codes, 'refresh' in request.args))


@app.get('/api/daily/<section>')
def daily_section(section):
    loaders = {'indices': daily.overview, 'trends': daily.trends, 'breadth': daily.breadth,
               'headlines': daily.headlines}
    if section not in loaders:
        raise ValueError('无效的速读栏目')
    return jsonify(loaders[section]('refresh' in request.args))


@app.get('/api/chart/<symbol>/<period>')
def chart(symbol, period):
    return jsonify(market.chart(symbol, period, 'refresh' in request.args))


@app.get('/api/research/<kind>/<symbol>')
def research(kind, symbol):
    if kind not in {'finance', 'news', 'valuation', 'southbound'}:
        raise ValueError('无效的研究类型')
    q = market.quotes([symbol])['items'][0]
    return jsonify(market.research(kind, symbol, q['name'], 'refresh' in request.args))


@app.get('/api/fund/<code>')
def fund(code):
    return jsonify(market.fund(code, 'refresh' in request.args))


@app.get('/api/data/<key>')
def data(key):
    page = request.args.get('page', '1')
    if not page.isascii() or not page.isdecimal() or len(page) > 4:
        raise ValueError('页码无效')
    return jsonify(market.dataset(key, 'refresh' in request.args, page=int(page), code=request.args.get('code', '')))


@app.post('/api/agent')
def agent():
    body = request.get_json()
    if not isinstance(body, dict) or not isinstance(body.get('message'), str) or not 0 < len(body['message'].strip()) <= 2000:
        raise ValueError('请输入 1 至 2000 字的问题')
    blocked = body.get('blocked', [])
    if not isinstance(blocked, list) or not all(isinstance(k, str) for k in blocked):
        raise ValueError('分类参数无效')
    if not isinstance(body.get('excerpt', ''), str) or len(body.get('excerpt', '')) > 3000:
        raise ValueError('授权片段最多 3000 字')
    if body.get('period', 'minute') not in market.PERIODS:
        raise ValueError('周期无效')
    return jsonify(ask(body))


@app.post('/api/document')
def document():
    file = request.files.get('file')
    if not file:
        raise ValueError('未选择文件')
    try:
        text = extract(file.filename, file.read()).strip()
    except Exception:
        return jsonify(error='无法解析此文档，请检查格式、大小或加密状态'), 422
    if not text:
        raise ValueError('未找到可检索文本，请上传文字版或粘贴正文')
    return jsonify(text=text[:100000], truncated=len(text) > 100000)


@app.get('/')
@app.get('/<path:path>')
def web(path='index.html'):
    return send_from_directory(Path(__file__).parent / 'dist', path)


if __name__ == '__main__':
    app.run(host=os.getenv('HOST', '127.0.0.1'), port=int(os.getenv('PORT', '8000')), threaded=True)
