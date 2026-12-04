"""Student model references on HTTP, including line-framed chat and export streams."""

import json
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from open_webui.services.education.identity import get_education_role
from open_webui.utils.auth import get_optional_verified_user_from_request
from open_webui.utils.model_identity import default_model_names, internal_model_id, public_model_id
from open_webui.utils.student_model_view import StudentModelView, incoming
from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse

CATALOG_PATHS = {'/api/models', '/api/v1/models'}
INFERENCE_PATHS = {
    '/api/chat/completions',
    '/api/v1/chat/completions',
    '/api/message',
    '/api/v1/messages',
    '/api/embeddings',
    '/api/v1/embeddings',
    '/api/message/count_tokens',
    '/api/v1/messages/count_tokens',
}
SAFE_HEADERS = {b'content-type', b'cache-control', b'vary', b'x-accel-buffering'}


def encode(value):
    return json.dumps(value, ensure_ascii=True, separators=(',', ':')).encode()


def project(data, path, status, view):
    if status == 200 and path == '/api/v1/tasks/config':
        return {k: v for k, v in data.items() if k.startswith('ENABLE_')}
    if status == 200 and path == '/api/v1/models/tags':
        return []
    if status == 200 and path == '/api/v1/configs/models/defaults':
        return {
            'DEFAULT_MODEL_METADATA': {
                'capabilities': (data.get('DEFAULT_MODEL_METADATA') or {}).get('capabilities', {})
            }
        }
    if path in CATALOG_PATHS and status == 200 and isinstance(data, dict) and 'data' in data:
        return {'data': [view.model(m) for m in data['data']]}
    if status == 422 and isinstance(data, dict) and isinstance(data.get('detail'), list):
        # Pydantic errors can echo the already-decoded request as "input".
        return {'detail': [{'loc': e.get('loc', []), 'msg': 'Invalid value'} for e in data['detail']]}
    if status >= 400 and (path in INFERENCE_PATHS or view.contains_model_identity(data)):
        return {'detail': '模型请求未完成，请检查输入后重试。'}
    return view.outgoing(data)


def stream_line(line, mode, project):
    if mode == 'sse':
        if not line.startswith(b'data:'):
            return line if line.startswith(b'event:') or not line.strip() else b''
        payload = line[5:].strip()
        if payload == b'[DONE]':
            return b'data: [DONE]'
        prefix = b'data: '
    else:
        payload, prefix = line.strip(), b''
    if not payload:
        return b''
    try:
        return prefix + encode(project(json.loads(payload)))
    except ValueError:
        # Non-JSON upstream diagnostics must never be forwarded verbatim.
        return prefix + encode({'error': '模型响应格式异常。'})


def model_query(query, path, convert):
    fields = {'model', 'model_id'}
    if path == '/api/v1/models/model':
        fields.add('id')
    return urlencode([(k, convert(v) if v and k in fields else v) for k, v in parse_qsl(query, keep_blank_values=True)])


def response_mode(message, path):
    headers = MutableHeaders(scope=message)
    if 300 <= message['status'] < 400 and 'location' in headers:
        # Slash redirects are constructed after the server resolves model query parameters.
        url = urlsplit(headers['location'])
        if url.query:
            headers['location'] = urlunsplit(url._replace(query=model_query(url.query, path, public_model_id)))
    media_type = Headers(raw=message['headers']).get('content-type', '').split(';')[0]
    mode = {'application/json': 'json', 'text/event-stream': 'sse', 'application/x-ndjson': 'ndjson'}.get(media_type)
    if path in INFERENCE_PATHS:
        message['headers'] = [(k, v) for k, v in message['headers'] if k.lower() in SAFE_HEADERS]
        if not mode:
            mode = 'diagnostic'
            MutableHeaders(scope=message)['content-type'] = 'application/json'
    if mode:
        headers = MutableHeaders(scope=message)
        if 'content-length' in headers:
            del headers['content-length']
        headers['cache-control'] = 'private, no-store'
    return mode


def public_chunk(message, mode, buffer, convert):
    buffer.extend(message.get('body', b''))
    more = message.get('more_body', False)
    if mode in ('json', 'diagnostic'):
        if more:
            return None
        if mode == 'diagnostic':
            message = {**message, 'body': encode({'detail': '模型请求未完成。'})}
        elif buffer:
            message = {**message, 'body': encode(convert(json.loads(buffer)))}
    else:
        lines = buffer.split(b'\n')
        buffer[:] = lines.pop()
        chunk = b''.join(stream_line(line, mode, convert) + b'\n' for line in lines)
        if not more and buffer:
            chunk += stream_line(buffer, mode, convert)
        message = {**message, 'body': chunk}
    return message


async def translate_request(request, scope, receive, path):
    if query := scope.get('query_string'):
        scope = {**scope, 'query_string': model_query(query.decode(), path, internal_model_id).encode()}
    content_type = request.headers.get('content-type', '').partition(';')[0].strip().lower()
    if (not content_type or content_type == 'application/json' or content_type.endswith('+json')) and scope[
        'method'
    ] in ('POST', 'PUT', 'PATCH', 'DELETE'):
        body = await request.body()
        body = encode(incoming(json.loads(body))) if body else b''
        headers = MutableHeaders(raw=list(scope['headers']))
        headers['content-length'] = str(len(body))
        scope = {**scope, 'headers': headers.raw}
        original_receive = receive

        async def receive():
            nonlocal body
            if body is not None:
                data, body = body, None
                return {'type': 'http.request', 'body': data}
            return await original_receive()

    return scope, receive


def student_route(path):
    if path == '/api/v1/models/model/profile/image':
        return RedirectResponse('/static/favicon.png', 302)
    if path.startswith('/openai/') or (
        path.startswith('/api/v1/models/')
        and path
        not in {
            '/api/v1/models/model',
            '/api/v1/models/list',
            '/api/v1/models/tags',
        }
    ):
        return JSONResponse({'detail': 'Model management is unavailable'}, 403)


class StudentModelMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get('path', '').rstrip('/')
        if scope['type'] != 'http' or not path.startswith(('/api/', '/openai/')):
            return await self.app(scope, receive, send)
        if (
            path == '/openai/audio/speech'
            or path.startswith('/api/v1/audio/')
            or (path.startswith('/api/v1/files/') and '/content' in path)
        ):
            return await self.app(scope, receive, send)
        request = Request(scope, receive)
        user = await get_optional_verified_user_from_request(request)
        if user:
            request.state.model_view_role = await get_education_role(user)
            if request.state.model_view_role in ('admin', 'teacher'):
                return await self.app(scope, receive, send)
        # Anonymous shared-chat reads also require the student-safe projection.
        aliases = {'/openai/models': '/api/models', '/openai/chat/completions': '/api/chat/completions'}
        if path in aliases:
            path = aliases[path]
            scope = {**scope, 'path': path, 'raw_path': path.encode()}
        if (response := student_route(path)) is not None:
            return await response(scope, receive, send)
        try:
            scope, receive = await translate_request(request, scope, receive, path)
        except ValueError:
            return await JSONResponse({'detail': 'Invalid request or model selection'}, 400)(scope, receive, send)
        return await self.app(scope, receive, StudentResponse(request, path, send))


class StudentResponse:
    def __init__(self, request, path, send):
        self.request = request
        self.path = path
        self.send = send
        self.mode = None
        self.buffer = bytearray()

    def convert(self, data):
        return project(data, self.path, self.status, self.view)

    async def __call__(self, message):
        if message['type'] == 'http.response.start':
            self.status = message['status']
            self.mode = response_mode(message, self.path)
            if self.mode:
                state = self.request.app.state
                self.view = StudentModelView(getattr(state, 'MODELS', {}), default_model_names(self.request))
        elif message['type'] == 'http.response.body' and self.mode:
            message = public_chunk(message, self.mode, self.buffer, self.convert)
        if message is not None:
            await self.send(message)
