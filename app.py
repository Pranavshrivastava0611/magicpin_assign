"""Vercel Flask entrypoint. Reuse the same request logic as the local judge."""
import io
from threading import Lock
from flask import Flask, jsonify, request
from bot import Handler

app = Flask(__name__, static_folder=None)
app.config['MAX_CONTENT_LENGTH'] = 512000
lock = Lock()


class RequestAdapter(Handler):
    def __init__(self):
        self.path = request.path
        body = request.get_data(cache=False)
        self.headers = {'Content-Length': str(len(body))}
        self.rfile = io.BytesIO(body)

    def respond(self, code, obj):
        return jsonify(obj), code


@app.after_request
def no_cache(response):
    response.headers['Cache-Control'] = 'no-store'
    return response


@app.get('/')
def home():
    return jsonify(service='Vera', health='/v1/healthz', metadata='/v1/metadata')


@app.route('/v1/<operation>', methods=['GET', 'POST'])
def dispatch(operation):
    adapter = RequestAdapter()
    with lock:
        return adapter.do_POST() if request.method == 'POST' else adapter.do_GET()
