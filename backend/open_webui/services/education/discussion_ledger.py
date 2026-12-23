"""本轮已讨论问题台账：唯一持久化在单条 Chat 的 meta 里。

台账只记录学生自己认领的讨论要点，不删改任何消息，也不进入模型上下文。
撤回初稿会连同 Chat 一起删除，台账随之干净消失，不留残余数据。
"""

import time
import uuid

from fastapi import HTTPException

LEDGER_KEY = 'education_discussion_ledger'
MAX_ITEMS = 50
MAX_SUMMARY = 300
MAX_NOTE = 300
STATUSES = ('open', 'resolved', 'dismissed')
SOURCES = ('manual', 'first_read', 'revision_review', 'whole_review', 'chat')


def _text(value, limit, field):
    if value is None:
        return ''
    if not isinstance(value, str):
        raise HTTPException(422, f'{field} must be text')
    text = value.strip()
    if len(text) > limit:
        raise HTTPException(422, f'{field} is too long')
    return text


def stored_items(chat):
    if chat is None:
        return []
    items = (chat.meta or {}).get(LEDGER_KEY) or []
    return [dict(item) for item in items if isinstance(item, dict)]


def normalized_ledger(chat):
    """只读投影：每条都带完整字段，历史脏数据直接丢弃。"""
    return [
        {
            'id': item.get('id'),
            'summary': item.get('summary') or '',
            'note': item.get('note') or '',
            'status': item.get('status') if item.get('status') in STATUSES else 'open',
            'source': item.get('source') if item.get('source') in SOURCES else 'manual',
            'created_at': item.get('created_at'),
            'updated_at': item.get('updated_at'),
        }
        for item in stored_items(chat)
        if item.get('id') and item.get('summary')
    ]


def with_ledger(chat, items):
    """整体重新赋值 meta，交给 SQLAlchemy 脏检查落库。"""
    return {**(chat.meta or {}), LEDGER_KEY: list(items)}


def add_item(chat, summary, note=None, source=None):
    items = normalized_ledger(chat)
    if len(items) >= MAX_ITEMS:
        raise HTTPException(409, 'The discussion ledger is full')
    text = _text(summary, MAX_SUMMARY, 'summary')
    if not text:
        raise HTTPException(422, 'summary is required')
    now = int(time.time())
    item = {
        'id': str(uuid.uuid4()),
        'summary': text,
        'note': _text(note, MAX_NOTE, 'note'),
        'status': 'open',
        'source': source if source in SOURCES else 'manual',
        'created_at': now,
        'updated_at': now,
    }
    return item, [*items, item]


def update_item(chat, item_id, status=None, note=None):
    items = normalized_ledger(chat)
    index = next((position for position, item in enumerate(items) if item['id'] == item_id), None)
    if index is None:
        raise HTTPException(404, 'Discussion item not found')
    item = dict(items[index])
    if status is not None:
        if status not in STATUSES:
            raise HTTPException(422, 'Invalid discussion status')
        item['status'] = status
    if note is not None:
        item['note'] = _text(note, MAX_NOTE, 'note')
    item['updated_at'] = int(time.time())
    items[index] = item
    return item, items


def delete_item(chat, item_id):
    items = normalized_ledger(chat)
    remaining = [item for item in items if item['id'] != item_id]
    if len(remaining) == len(items):
        raise HTTPException(404, 'Discussion item not found')
    return remaining
