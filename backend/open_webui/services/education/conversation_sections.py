"""Read-only conversation section markers inside the single assignment conversation.

A revision workspace keeps exactly one Chat row. Opening a new section only appends a
marker to that row's meta; no historical message is ever deleted or rewritten. The
marker decides where the model-facing context starts, while the full timeline stays
readable for the student and for the teacher's process replay.
"""

import time
import uuid

from fastapi import HTTPException

SECTIONS_KEY = 'education_sections'


def bare_message_id(chat_id, message_id):
    """Chat messages are stored as '<chat id>-<message id>'; markers use the bare id."""
    if not message_id:
        return None
    prefix = f'{chat_id}-'
    return message_id[len(prefix) :] if message_id.startswith(prefix) else message_id


def stored_sections(chat):
    if chat is None:
        return []
    sections = (chat.meta or {}).get(SECTIONS_KEY) or []
    return [dict(section) for section in sections if isinstance(section, dict)]


def normalized_sections(chat):
    """Sections with bare message ids, oldest first."""
    return [
        {
            'id': section.get('id'),
            'index': section.get('index'),
            'after_message_id': bare_message_id(chat.id, section.get('after_message_id')),
            'created_at': section.get('created_at'),
        }
        for section in stored_sections(chat)
    ]


def latest_boundary(chat):
    sections = normalized_sections(chat)
    return sections[-1]['after_message_id'] if sections else None


def valid_chain_message(chat, db):
    """The nearest message on the saved dialogue chain, or None when there is none.

    `saved_dialogue` only keeps a user message, or an assistant message that finished
    without an error. A marker must land on such a message, otherwise it would trim
    nothing while the UI still promises a fresh context.
    """
    from open_webui.models.chat_messages import ChatMessage

    if chat is None or not chat.current_message_id:
        return None
    prefix = f'{chat.id}-'
    messages = {
        row.id.removeprefix(prefix): row for row in db.query(ChatMessage).filter_by(chat_id=chat.id).all()
    }
    current = chat.current_message_id.removeprefix(prefix)
    seen = set()
    while current and current not in seen:
        seen.add(current)
        row = messages.get(current)
        if row is None:
            return None
        if row.role == 'user' or (row.role == 'assistant' and row.done and not row.error):
            return current
        current = row.parent_id.removeprefix(prefix) if row.parent_id else None
    return None


def append_section(chat, db):
    """Return the new marker for this chat, refusing an empty section at the same boundary."""
    sections = normalized_sections(chat)
    boundary = valid_chain_message(chat, db)
    if boundary is None:
        raise HTTPException(409, 'Send at least one message before opening a new conversation section')
    if sections and sections[-1]['after_message_id'] == boundary:
        raise HTTPException(409, 'A new conversation section has already been opened here')
    return {
        'id': str(uuid.uuid4()),
        'index': len(sections) + 1,
        'after_message_id': boundary,
        'created_at': int(time.time()),
    }


def with_section(chat, section):
    return {**(chat.meta or {}), SECTIONS_KEY: [*normalized_sections(chat), section]}
