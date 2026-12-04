"""Names for presentation and opaque model references for the student protocol."""

import base64
import hmac
from functools import lru_cache

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESSIV
from open_webui.env import WEBUI_SECRET_KEY

PREFIX = 'rw-model-'
GENERIC_NAME = '写作助手'


@lru_cache(maxsize=1)
def _cipher():
    if not WEBUI_SECRET_KEY:
        raise RuntimeError('A server secret is required for student model references')
    key = hmac.digest(WEBUI_SECRET_KEY.encode(), b'rightwrite/student-model/v1', 'sha512')
    return AESSIV(key)


@lru_cache(maxsize=2048)
def public_model_id(model_id):
    """Deterministic authenticated encryption keeps selections stable across workers."""
    encrypted = _cipher().encrypt(model_id.encode(), [b'model'])
    return PREFIX + base64.urlsafe_b64encode(encrypted).decode().rstrip('=')


def internal_model_id(reference):
    if not isinstance(reference, str) or not reference.startswith(PREFIX):
        raise ValueError('Invalid model selection')
    data = reference[len(PREFIX) :]
    try:
        encrypted = base64.b64decode(data + '=' * (-len(data) % 4), altchars=b'-_', validate=True)
        return _cipher().decrypt(encrypted, [b'model']).decode()
    except (InvalidTag, ValueError, UnicodeError) as exc:
        raise ValueError('Invalid model selection') from exc


@lru_cache(maxsize=256)
def public_completion_id(completion_id):
    # Providers choose these IDs and some include the serving model in them.
    digest = hmac.digest(WEBUI_SECRET_KEY.encode(), b'completion\0' + completion_id.encode(), 'sha256')
    return 'chatcmpl-' + digest.hex()[:32]


def staff_model_name(name, original):
    return f'{name}（{original}）' if original and original != name else name


def default_model_names(request):
    return {m['id']: m.get('name') or m['id'] for m in getattr(request.app.state, 'BASE_MODELS', [])}


def original_model_name(model, defaults):
    base_id = model.get('base_model_id') or (model.get('info') or {}).get('base_model_id') or model['id']
    return defaults.get(base_id) or (model.get('openai') or {}).get('name') or base_id


def staff_model_label(model, defaults):
    return staff_model_name(model.get('name') or model['id'], original_model_name(model, defaults))


def student_model_name(model_id, name, original):
    if name and name not in (model_id, original):
        return name
    # Distinguish selectable models even when the administrator has not supplied an alias.
    return f'{GENERIC_NAME} {public_model_id(model_id)[len(PREFIX) : len(PREFIX) + 5]}'
