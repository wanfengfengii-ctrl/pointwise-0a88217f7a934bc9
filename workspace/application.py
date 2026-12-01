import argparse
from contextlib import closing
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
from proofs.pairs import ProofConflict, ProofNotFound
from proofs.pending import PendingNotFound, ResolutionConflict
from workspace.cards import layout, notice
from workspace.forms import Fields, FormError, decode_fields, object_id, one
from workspace.issue_page import render_reader_page
from workspace.teacher_actions import TeacherActions


_ROOT = Path(__file__).resolve().parent.parent
_MAX_BODY = 1_048_576
_POST_ACTIONS = {
    '/guide': 'guide', '/edit': 'edit', '/pair': 'pair', '/separate': 'separate',
    '/resolve': 'resolve', '/issue': 'issue',
}
_GET_PATHS = {'/', '/guide', '/card', '/pair', '/separate', '/issue', '/read'}
_NOT_FOUND = (LessonNotFound, CueNotFound, ProofNotFound, PendingNotFound, IssuedSetNotFound)
_CONFLICT = (DraftConflict, ProofConflict, ResolutionConflict, IssueRejected)
_INVALID = (CatalogError, CardSelectionError, RangeError, FormError)


def _connect(database: str | Path) -> sqlite3.Connection:
    connection = sqlite3.connect(database, timeout=5)
    connection.execute('PRAGMA foreign_keys = ON')
    return connection


def dispatch_request(
    connection: sqlite3.Connection, default_lesson: str, method: str, path: str, fields: Fields
) -> tuple[int, str]:
    actions = TeacherActions(connection)
    if method == 'POST' and path in _POST_ACTIONS:
        return 200, getattr(actions, _POST_ACTIONS[path])(fields)
    if method == 'GET' and path in _GET_PATHS:
        if path in {'/', '/guide', '/issue'}:
            lesson_id = one(fields, 'lesson') if 'lesson' in fields else default_lesson
            view = actions.issue_page if path == '/issue' else actions.guide_page
            return 200, view(lesson_id)
        if path == '/card':
            return 200, actions.card_page(object_id(fields, 'card'))
        if path == '/pair':
            return 200, actions.proof_page(object_id(fields, 'proof'))
        if path == '/separate':
            return 200, actions.separation_page(object_id(fields, 'proof'))
        if 'number' in fields:
            issued = read_issued_set(IssuedCardStore(connection), object_id(fields, 'number'))
            return 200, render_reader_page(issued)
        return 200, render_reader_page()
    if path in _GET_PATHS or path in _POST_ACTIONS:
        return 405, '<h1>该入口不支持此请求方法</h1>'
    return 404, '<h1>页面未找到</h1>'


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


def _error_page(
    connection: sqlite3.Connection, method: str, path: str, fields: Fields, error: Exception
) -> str:
    actions = TeacherActions(connection)
    if method == 'POST' and path == '/edit':
        return actions.edit_error(fields, str(error))
    if isinstance(error, IssueRejected):
        return actions.issue_page(one(fields, 'lesson'), str(error))
    return '<h1>请求未办理</h1>' + notice(str(error))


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
                    status, fragment = dispatch_request(connection, lesson.lesson_id, method, path, fields)
            except _NOT_FOUND as error:
                status, fragment = 404, _error_page(connection, method, path, fields, error)
            except _CONFLICT as error:
                status, fragment = 409, _error_page(connection, method, path, fields, error)
            except _INVALID as error:
                status, fragment = 400, _error_page(connection, method, path, fields, error)
        body = layout(fragment).encode('utf-8')
        headers = [('Content-Type', 'text/html; charset=utf-8'), ('Content-Length', str(len(body))),
                   ('Cache-Control', 'no-store')]
        if status == 405:
            allow = ', '.join(name for name, paths in (('GET', _GET_PATHS), ('POST', _POST_ACTIONS)) if path in paths)
            headers.append(('Allow', allow))
        start_response(f'{status} {HTTPStatus(status).phrase}', headers)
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
