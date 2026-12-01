from contextlib import closing, contextmanager
from dataclasses import dataclass, field, replace
from html.parser import HTMLParser
from http.client import HTTPConnection
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.parse import urlencode
from wsgiref.simple_server import WSGIRequestHandler, make_server

from catalog.intake import LessonPacket, load_lesson_packet
from workspace.application import create_app


ROOT = Path(__file__).resolve().parent.parent


def sample_packet(**originals: str) -> LessonPacket:
    packet = load_lesson_packet(ROOT / 'samples' / 'lesson.json')
    cues = tuple(replace(cue, original=originals.get(cue.source_key, cue.original)) for cue in packet.cues)
    return replace(packet, cues=cues)


@dataclass
class Form:
    method: str
    action: str
    fields: dict = field(default_factory=dict)
    options: dict = field(default_factory=dict)


class Page(HTMLParser):
    def __init__(self, status: int, html: str):
        super().__init__(convert_charrefs=True)
        self.status = status
        self.html = html
        self.forms: dict[str, Form] = {}
        self.order: list[int] = []
        self.drafts: dict[int, str] = {}
        self.revisions: dict[int, int] = {}
        self.issued: list[tuple[int, int, str]] = []
        self.replacements: dict[int, str] = {}
        self.ready: dict[int, bool] = {}
        self.proof: int | None = None
        self.boundary: int | None = None
        self.proof_text: str | None = None
        self.number: int | None = None
        self.confirmed: int | None = None
        self._form: Form | None = None
        self._select: str | None = None
        self._capture: tuple[str, str, int] | None = None
        self._parts: list[str] = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, pairs):
        attrs = dict(pairs)
        if tag == 'form':
            self._form = Form(attrs['method'], attrs['action'])
            self.forms[attrs['id']] = self._form
        elif self._form is not None:
            self._form_field(tag, attrs)
        if 'data-order' in attrs:
            self.order.append(int(attrs['data-order']))
        if 'data-card-status' in attrs:
            self.ready[int(attrs['data-card-status'])] = attrs['data-ready'] == 'yes'
        if 'data-number' in attrs:
            self.number = int(attrs['data-number'])
        if 'data-confirmed-for' in attrs:
            self.confirmed = int(attrs['data-confirmed-for'])
        for kind in ('draft', 'issued', 'replacement', 'proof-text'):
            if f'data-{kind}' in attrs:
                identifier = int(attrs[f'data-{kind}'])
                self._capture = (tag, kind, identifier)
                self._parts = []
                if kind == 'draft':
                    self.revisions[identifier] = int(attrs['data-revision'])
                if kind == 'proof-text':
                    self.proof = identifier
                    self.boundary = int(attrs['data-boundary'])
                if kind == 'issued':
                    self._position = int(attrs['data-position'])
                break

    def _form_field(self, tag, attrs):
        name = attrs.get('name')
        if tag == 'select':
            self._select = name
            self._form.options[name] = []
        elif tag == 'option' and self._select is not None:
            value = attrs.get('value', '')
            name = self._select
            self._form.options[name].append(value)
            if 'selected' in attrs or name not in self._form.fields:
                self._form.fields[name] = value
        elif tag == 'textarea' and name:
            self._form.fields[name] = ''
        elif tag == 'input' and name and 'disabled' not in attrs:
            if attrs.get('type') != 'checkbox' or 'checked' in attrs:
                self._form.fields[name] = attrs.get('value', '')
            if attrs.get('type') == 'checkbox':
                self._form.options.setdefault(name, []).append(attrs['value'])

    def handle_data(self, data):
        if self._capture is not None:
            self._parts.append(data)

    def handle_endtag(self, tag):
        if tag == 'form':
            self._form = None
        elif tag == 'select':
            self._select = None
        if self._capture is None or self._capture[0] != tag:
            return
        _, kind, identifier = self._capture
        text = ''.join(self._parts)
        if kind == 'draft':
            self.drafts[identifier] = text
        elif kind == 'issued':
            self.issued.append((identifier, self._position, text))
        elif kind == 'replacement':
            self.replacements[identifier] = text
        elif kind == 'proof-text':
            self.proof_text = text
        self._capture = None


class Browser:
    def __init__(self, port: int):
        self.port = port

    def request(self, method: str, path: str, fields: dict | None = None) -> Page:
        encoded = urlencode(fields or {}, doseq=True)
        headers = {}
        body = None
        if method == 'POST':
            body = encoded.encode('ascii')
            headers['Content-Type'] = 'application/x-www-form-urlencoded'
        elif encoded:
            path += '?' + encoded
        with closing(HTTPConnection('127.0.0.1', self.port, timeout=5)) as http:
            http.request(method, path, body=body, headers=headers)
            response = http.getresponse()
            return Page(response.status, response.read().decode('utf-8'))

    def get(self, path: str, **fields) -> Page:
        return self.request('GET', path, fields)

    def submit(self, page: Page, form_id: str, **overrides) -> Page:
        form = page.forms[form_id]
        return self.request(form.method.upper(), form.action, form.fields | overrides)


class _QuietHandler(WSGIRequestHandler):
    def log_request(self, code='-', size='-'):
        pass


@contextmanager
def running_app(path: Path, packet: LessonPacket | None = None):
    app = create_app(path, packet)
    with make_server('127.0.0.1', 0, app, handler_class=_QuietHandler) as server:
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
        thread.start()
        try:
            yield Browser(server.server_port)
        finally:
            server.shutdown()
            thread.join()


def rows(path: Path, sql: str, parameters: tuple = ()) -> list[tuple]:
    with closing(sqlite3.connect(path)) as connection:
        return connection.execute(sql, parameters).fetchall()


class WebCase(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.db = self.folder / 'main.sqlite3'
        self.browser = self.enterContext(running_app(self.db))
        self.home = self.browser.get('/')
        self.assertEqual(self.home.status, 200)
        self.jia, self.yi, self.bing = self.home.order

    def cross(self, replacement='轻声') -> Page:
        proof = self.browser.submit(self.home, 'pair', left=self.jia, right=self.yi)
        self.assertEqual((proof.status, proof.proof_text, proof.boundary), (200, '先 慢读 后', 3))
        edited = self.browser.submit(proof, 'proof-edit', start=1, end=4, replacement=replacement)
        self.assertEqual(edited.status, 200)
        self.assertEqual(edited.proof_text, '先' + replacement + ' 后')
        return self.browser.submit(edited, 'separate')

    def count(self, table: str) -> int:
        return rows(self.db, f'SELECT count(*) FROM {table}')[0][0]
