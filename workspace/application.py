import argparse
from contextlib import closing
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path
import sqlite3
from wsgiref.simple_server import make_server

from catalog.cues import CueNotFound
from catalog.intake import LessonPacket, initialize_catalog, load_lesson_packet
from catalog.lessons import CatalogError, LessonNotFound
from catalog.selection import CardSelectionError
from drafts.cards import DraftConflict
from drafts.ranges import RangeError
from issue.batches import IssueRejected
from issue.issued_cards import IssuedCardStore
from issue.reader import IssuedSetNotFound, read_issued_set
from practice.partition import PracticeConflict, PracticeNotFound
from proofs.pairs import ProofConflict, ProofNotFound
from proofs.pending import PendingNotFound, ResolutionConflict
from workspace.cards import layout, notice
from workspace.forms import Fields, FormError, decode_fields, object_id, one
from workspace.issue_page import render_reader_page
from workspace.teacher_actions import TeacherActions


_ROOT = Path(__file__).resolve().parent.parent
_MAX_BODY = 1_048_576
_HTML = 'text/html; charset=utf-8'
_JSON = 'application/json; charset=utf-8'
_POST_ACTIONS = {
    '/guide': 'guide', '/edit': 'edit', '/pair': 'pair', '/separate': 'separate',
    '/resolve': 'resolve', '/issue': 'issue',
    '/practice/record': 'practice_record',
    '/practice/credit': 'practice_credit',
    '/practice/finish': 'practice_finish',
}
_GET_PATHS = {
    '/', '/guide', '/card', '/pair', '/separate', '/issue', '/read',
    '/practice', '/practice/result',
}
_PRACTICE_GET = {'/practice', '/practice/result'}
_NOT_FOUND = (LessonNotFound, CueNotFound, ProofNotFound, PendingNotFound,
              IssuedSetNotFound, PracticeNotFound)
_CONFLICT = (DraftConflict, ProofConflict, ResolutionConflict, IssueRejected, PracticeConflict)
_INVALID = (CatalogError, CardSelectionError, RangeError, FormError)


@dataclass(frozen=True)
class Reply:
    status: int
    body: str
    content_type: str = _HTML


def _connect(database: str | Path) -> sqlite3.Connection:
    connection = sqlite3.connect(database, timeout=5)
    connection.execute('PRAGMA foreign_keys = ON')
    return connection


def _json_requested(fields: Fields) -> bool:
    return fields.get('format', [''])[0] == 'json'


def dispatch_request(
    connection: sqlite3.Connection, default_lesson: str, method: str, path: str, fields: Fields
) -> Reply:
    actions = TeacherActions(connection)
    if method == 'POST' and path in _POST_ACTIONS:
        return Reply(200, getattr(actions, _POST_ACTIONS[path])(fields))
    if method == 'GET' and path in _GET_PATHS:
        if path == '/practice':
            if 'number' not in fields:
                return Reply(200, actions.practice_lookup_page())
            number = object_id(fields, 'number')
            if _json_requested(fields):
                return Reply(200, actions.practice_json_view(number), _JSON)
            return Reply(200, actions.practice_page(number))
        if path == '/practice/result':
            number = object_id(fields, 'number')
            if _json_requested(fields):
                return Reply(200, actions.practice_result_json_view(number), _JSON)
            return Reply(200, actions.practice_result_page(number))
        if path in {'/', '/guide', '/issue'}:
            lesson_id = one(fields, 'lesson') if 'lesson' in fields else default_lesson
            view = actions.issue_page if path == '/issue' else actions.guide_page
            return Reply(200, view(lesson_id))
        if path == '/card':
            return Reply(200, actions.card_page(object_id(fields, 'card')))
        if path == '/pair':
            return Reply(200, actions.proof_page(object_id(fields, 'proof')))
        if path == '/separate':
            return Reply(200, actions.separation_page(object_id(fields, 'proof')))
        if 'number' in fields:
            issued = read_issued_set(IssuedCardStore(connection), object_id(fields, 'number'))
            return Reply(200, render_reader_page(issued))
        return Reply(200, render_reader_page())
    if path in _GET_PATHS or path in _POST_ACTIONS:
        return Reply(405, '<h1>该入口不支持此请求方法</h1>')
    return Reply(404, '<h1>页面未找到</h1>')


def _request_fields(environ: dict, method: str) -> Fields:
    if method != 'POST':
        return decode_fields(environ.get('QUERY_STRING', ''))
    media_type = environ.get('CONTENT_TYPE', '').split(';', 1)[0].strip().lower()
    if media_type != 'application/x-www-form-urlencoded':
        raise FormError('请使用网页表单提交')
    try:
        size = int(environ.get('CONTENT_LENGTH', '') or '0')
        if not 0 <= size <= _MAX_BODY:
            raise FormError('表单大小无效')
        raw = environ['wsgi.input'].read(size)
        if len(raw) != size:
            raise FormError('表单尚未完整接收')
        return decode_fields(raw.decode('utf-8'))
    except FormError:
        raise
    except (UnicodeError, ValueError) as error:
        raise FormError('无法读取表单') from error


def _error_reply(
    connection: sqlite3.Connection, method: str, path: str, fields: Fields,
    error: Exception, status: int,
) -> Reply:
    actions = TeacherActions(connection)
    message = str(error)
    if path in _PRACTICE_GET and _json_requested(fields):
        return Reply(status, actions.practice_json_error(message), _JSON)
    if path.startswith('/practice'):
        return Reply(status, actions.practice_error_page(fields, message))
    if method == 'POST' and path == '/edit':
        return Reply(status, actions.edit_error(fields, message))
    if isinstance(error, IssueRejected):
        try:
            lesson_id = one(fields, 'lesson')
        except FormError:
            lesson_id = None
        if lesson_id is not None:
            return Reply(status, actions.issue_page(lesson_id, message))
    return Reply(status, '<h1>请求未办理</h1>' + notice(message))


def create_app(database: str | Path, packet: LessonPacket | None = None):
    if packet is None:
        packet = load_lesson_packet(_ROOT / 'samples' / 'lesson.json')
    with closing(_connect(database)) as connection:
        connection.executescript((_ROOT / 'schema.sql').read_text(encoding='utf-8'))
        with connection:
            connection.execute('BEGIN IMMEDIATE')
            lesson = initialize_catalog(connection, packet)

    def application(environ, start_response):
        method = environ['REQUEST_METHOD']
        path = environ.get('PATH_INFO', '/')
        fields: Fields = {}
        with closing(_connect(database)) as connection:
            try:
                fields = _request_fields(environ, method)
                with connection:
                    connection.execute('BEGIN IMMEDIATE')
                    reply = dispatch_request(connection, lesson.lesson_id, method, path, fields)
            except _NOT_FOUND as error:
                reply = _error_reply(connection, method, path, fields, error, 404)
            except _CONFLICT as error:
                reply = _error_reply(connection, method, path, fields, error, 409)
            except _INVALID as error:
                reply = _error_reply(connection, method, path, fields, error, 400)
        body = layout(reply.body).encode('utf-8') if reply.content_type == _HTML else reply.body.encode('utf-8')
        headers = [('Content-Type', reply.content_type), ('Content-Length', str(len(body))),
                   ('Cache-Control', 'no-store')]
        if reply.status == 405:
            allow = ', '.join(name for name, paths in (('GET', _GET_PATHS), ('POST', _POST_ACTIONS)) if path in paths)
            headers.append(('Allow', allow))
        start_response(f'{reply.status} {HTTPStatus(reply.status).phrase}', headers)
        return [body]

    return application


def main() -> None:
    parser = argparse.ArgumentParser(description='打开青禾朗读提示卡工作台')
    parser.add_argument('--db', type=Path, default=Path('qinghe.sqlite3'))
    parser.add_argument('--packet', type=Path, default=_ROOT / 'samples' / 'lesson.json')
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    app = create_app(args.db, load_lesson_packet(args.packet))
    with make_server('127.0.0.1', args.port, app) as server:
        print(f'打开 http://127.0.0.1:{server.server_port}/', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == '__main__':
    main()
