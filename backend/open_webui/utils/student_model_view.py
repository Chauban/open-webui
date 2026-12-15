"""Translate platform-owned model fields at the student/browser boundary.

Chat storage and teaching evidence retain canonical IDs. Draft text, message
content and document nodes are user data, never inputs to model-ID translation.
"""

import re

from open_webui.utils.model_identity import (
    GENERIC_NAME,
    internal_model_id,
    original_model_name,
    public_completion_id,
    public_model_id,
    student_model_name,
)

_MODEL_FIELDS = {
    'model',
    'modelId',
    'selectedModelId',
    'most_used_model',
    'base_model',
    'selectedModel',
    'modelExternal',
}
_MODEL_LISTS = {'models', 'model_ids', 'modelIds', 'pinnedModels', 'selectedModels', 'history_models'}
_RAW_FIELDS = {
    'binding',
    'teaching_evidence',
    'directConnections',
    'system_fingerprint',
    'provider_metadata',
    'provider_specific_fields',
}
_MODEL_META = {
    'capabilities',
    'hidden',
    'chat_variables_schema',
    'suggestion_prompts',
    'conversation_starters',
    'defaultFeatureIds',
    'defaultFilterIds',
    'skillIds',
    'toolIds',
    'filterIds',
    'terminalId',
    'tts',
}
_MODEL_ATTRIBUTES = {'arena', 'actions', 'filters', 'thinking_support', 'revision', 'thinking', 'change_summary'}
_ERROR = '模型服务暂时不可用，请稍后重试。'
_MODEL_MENTION = re.compile(r'<@M:([^|>]+)(?:\|([^>]+))?>')
_TEXT_FIELDS = {'content'}


def _is_model_id(field):
    return (
        field == 'model_id'
        or field.endswith(('_model_id', '_model_ids'))
        or field in _MODEL_FIELDS
        or field in _MODEL_LISTS
    )


class StudentModelView:
    def __init__(self, catalog, defaults):
        self.catalog = catalog
        self.defaults = defaults

    def contains_model_identity(self, diagnostic):
        diagnostic = str(diagnostic).casefold()
        return any(
            str(value).casefold() in diagnostic for value in (*self.catalog.keys(), *self.defaults.values()) if value
        )

    def name(self, model_id, saved_name=None):
        model = self.catalog.get(model_id) or {'id': model_id}
        return student_model_name(
            model_id, saved_name or (model.get('info') or {}).get('name'), original_model_name(model, self.defaults)
        )

    def model(self, model):
        mid = model['id']
        meta = (model.get('info') or {}).get('meta') or model.get('meta') or {}
        return {
            'id': public_model_id(mid),
            'name': self.name(mid, model.get('name')),
            'owned_by': 'arena' if model.get('arena') else 'openai',
            'info': {'meta': {k: v for k, v in meta.items() if k in _MODEL_META}},
            **{k: self.outgoing(v, k) for k, v in model.items() if k in _MODEL_ATTRIBUTES},
        }

    def outgoing(self, value, field=''):
        if isinstance(value, list):
            return [self.outgoing(item, '' if field == 'message_ids' else field) for item in value]
        if isinstance(value, dict):
            return self.record(value, field)
        if isinstance(value, str) and value:
            if field in ('default_models', 'default_pinned_models'):
                return ','.join(public_model_id(mid.strip()) for mid in value.split(',') if mid.strip())
            if field in _TEXT_FIELDS and '<@M:' in value:
                return _MODEL_MENTION.sub(lambda m: f'<@M:{public_model_id(m[1])}|{self.name(m[1])}>', value)
            if _is_model_id(field):
                return public_model_id(value)
            if field == 'change_summary' and value.startswith('教学模型调整：'):
                return '教学模型已调整'
        return value

    def record(self, value, field):
        if field == 'base_models':
            return {public_model_id(mid): public_model_id(base) if base else None for mid, base in value.items()}
        if field == 'models' and isinstance(value.get('items'), list):
            return {**value, 'items': [self.model(m) for m in value['items']]}
        if field in ('history_models', 'message_ids') or (
            field == 'models' and all(isinstance(v, (int, float)) for v in value.values())
        ):
            return {public_model_id(k): v for k, v in value.items()}
        if isinstance(value.get('id'), str) and (
            'owned_by' in value or 'base_model_id' in value or field in ('model_item', 'teaching_summary')
        ):
            return self.model(value)
        return self.record_fields(_completion_fields(value))

    def record_fields(self, value):
        result = {}
        if value.get('role') == 'assistant' and isinstance(value.get('model'), str):
            result['modelName'] = self.name(value['model'])
        for key, item in value.items():
            if key in _RAW_FIELDS:
                continue
            if key in ('modelName', 'model_name'):
                mid = value.get('model') or value.get('model_id')
                result[key] = self.name(mid) if isinstance(mid, str) else GENERIC_NAME
            elif key == 'error' and item:
                result[key] = {'content': _ERROR, 'message': _ERROR} if isinstance(item, dict) else _ERROR
            elif key == 'enable_direct_connections':
                result[key] = False
            elif key == 'id' and value.get('id_type') == 'M':
                result[key] = public_model_id(item)
            elif key == 'resource_id' and value.get('resource_type') == 'model':
                result[key] = public_model_id(item)
            else:
                result[key] = self.outgoing(item, key)
        return result


def _completion_fields(value):
    # Completion gateways may append arbitrary provider metadata, including
    # routing details and provider-issued IDs. Keep the chat protocol fields.
    if isinstance(value.get('choices'), list) and (
        'model' in value or str(value.get('object', '')).startswith('chat.completion')
    ):
        completion_id = value.get('id')
        value = {
            k: v
            for k, v in value.items()
            if k
            in {
                'object',
                'model',
                'choices',
                'usage',
                'created',
                'error',
                'done',
                'selected_model_id',
                'content',
                'output',
                'sources',
            }
        }
        if isinstance(completion_id, str):
            value['id'] = public_completion_id(completion_id)
    return value


def incoming(value, field=''):
    """Decode references in protocol fields only; downstream ACLs still authorize each operation."""
    if isinstance(value, list):
        return [incoming(item, '' if field == 'message_ids' else field) for item in value]
    if isinstance(value, dict):
        return _incoming_record(value, field)
    if isinstance(value, str) and value:
        if _is_model_id(field):
            return internal_model_id(value)
        if field in _TEXT_FIELDS and '<@M:' in value:
            return _MODEL_MENTION.sub(lambda m: f'<@M:{internal_model_id(m[1])}|{m[2] or GENERIC_NAME}>', value)
    return value


def _incoming_record(value, field):
    if field == 'base_models':
        return {internal_model_id(mid): internal_model_id(base) if base else None for mid, base in value.items()}
    if field == 'message_ids':
        return {internal_model_id(k): v for k, v in value.items()}
    if field == 'model_item':
        # Connection details are server-owned. The selected model is resolved from the catalog.
        return {}
    result = {}
    for key, item in value.items():
        if key == 'id' and value.get('id_type') == 'M':
            result[key] = internal_model_id(item)
        else:
            result[key] = incoming(item, key)
    return result
