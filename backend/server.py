import os
import re
from pathlib import Path

from flask import Flask, abort, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from . import daily, market, westock
from .assistant import ask, model_name
from .documents import extract

ROOT = Path(__file__).parent.parent
DIST = Path(__file__).parent / 'dist'


def load_env(path=ROOT / '.env'):
    """读取项目根目录的 .env；已设置的环境变量优先，空值视为未设置。"""
    try:
        lines = path.read_text(encoding='utf-8').splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = (part.strip() for part in line.split('=', 1))
        value = value.strip('"\'')
        if value and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', key) and key not in os.environ:
            os.environ[key] = value


load_env()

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


HTTP_MESSAGES = {400: '请求格式无效', 404: '接口或页面不存在', 405: '不支持此请求方法', 415: '请以 JSON 提交请求'}


@app.errorhandler(HTTPException)
def http_error(error):
    # 前端按 JSON 解析接口响应，未知接口或方法错误也给出可读信息。
    if request.path.startswith('/api/'):
        return jsonify(error=HTTP_MESSAGES.get(error.code) or error.description or error.name), error.code
    return error


@app.errorhandler(Exception)
def unexpected(error):
    if isinstance(error, HTTPException):
        return error
    app.logger.exception('处理 %s %s 时出错', request.method, request.path)
    message = '服务内部错误，请查看运行服务的终端日志'
    if request.path.startswith('/api/'):
        return jsonify(error=message), 500
    return f'<!doctype html><meta charset="utf-8"><p>{message}</p>', 500, {'Content-Type': 'text/html; charset=utf-8'}


@app.get('/api/status')
def status():
    return jsonify(model=model_name(), westock=westock.installed(),
                   queries={key: item[0] for key, item in westock.QUERIES.items()},
                   series=[dict(id=key, parent=item[0], label=item[1]) for key, item in market.SERIES.items()])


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
    # 已注册的 /api 路由优先命中，走到这里的只可能是未知接口或错误方法，统一给 JSON 404。
    if path.startswith('api/'):
        abort(404)
    if not (DIST / 'index.html').exists():
        # 首次运行很容易忘记构建前端，直接给出可执行的下一步。
        return ('前端尚未构建。请在项目根目录执行：\n\n'
                '  cd frontend\n  npm ci\n  npm run build\n\n然后刷新本页。\n', 503,
                {'Content-Type': 'text/plain; charset=utf-8'})
    return send_from_directory(DIST, path)


if __name__ == '__main__':
    host = os.getenv('HOST') or '127.0.0.1'
    try:
        port = int(os.getenv('PORT') or '8000')
    except ValueError:
        raise SystemExit('PORT 需要是整数，例如 PORT=8000 python -m backend.server') from None
    if not (DIST / 'index.html').exists():
        print('提示：未检测到前端构建产物，请先执行 cd frontend && npm ci && npm run build')
    print(f'OpenFin 服务：http://{host}:{port}（仅本机使用时请保持 HOST=127.0.0.1）')
    app.run(host=host, port=port, threaded=True)
