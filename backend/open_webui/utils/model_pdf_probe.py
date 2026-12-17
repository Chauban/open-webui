from __future__ import annotations

import asyncio
import base64
import json
import secrets
import time
from typing import Any

from fastapi import HTTPException
from fpdf import FPDF
from open_webui.models.models import ModelForm, ModelMeta, ModelParams, Models
from open_webui.utils.models import get_all_models
from starlette.responses import JSONResponse


def build_probe_pdf(code: str) -> bytes:
    """Build a minimal single-page PDF containing only a verification code."""
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font('Helvetica', size=14)
    pdf.text(20, 30, f'PDF PROBE CODE: {code}')
    return bytes(pdf.output())


def _extract_error_text(payload: Any) -> str:
    if isinstance(payload, dict):
        if isinstance(payload.get('error'), dict) and payload['error'].get('message'):
            return str(payload['error']['message'])
        for key in ('detail', 'message', 'error'):
            value = payload.get(key)
            if value:
                return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        return json.dumps(payload, ensure_ascii=False)
    return str(payload or '')


def _extract_assistant_text(payload: Any) -> str:
    if isinstance(payload, str):
        return payload
    if not isinstance(payload, dict):
        return ''
    choices = payload.get('choices')
    if isinstance(choices, list) and choices:
        message = choices[0].get('message') if isinstance(choices[0], dict) else None
        if isinstance(message, dict):
            content = message.get('content')
            if isinstance(content, str):
                return content
            if isinstance(content, list):
                return ''.join(
                    str(part.get('text') or '')
                    for part in content
                    if isinstance(part, dict) and part.get('type') in (None, 'text', 'output_text')
                )
    if isinstance(payload.get('output_text'), str):
        return payload['output_text']
    output = payload.get('output')
    if isinstance(output, list):
        chunks = []
        for item in output:
            if not isinstance(item, dict):
                continue
            for part in item.get('content') or []:
                if isinstance(part, dict) and isinstance(part.get('text'), str):
                    chunks.append(part['text'])
        if chunks:
            return ''.join(chunks)
    return ''


async def probe_model_pdf_input(
    request,
    user,
    model_id: str,
    *,
    base_model_id: str | None = None,
    name: str | None = None,
    save: bool = False,
    db=None,
) -> dict[str, Any]:
    """Send a minimal 1-page PDF directly to verify native PDF file reception (`pdf_input`)."""
    if not getattr(request.app.state, 'MODELS', None):
        await get_all_models(request, user=user)

    catalog = request.app.state.MODELS or {}
    invoke_model_id = model_id if model_id in catalog else (base_model_id or model_id)
    if invoke_model_id not in catalog:
        await get_all_models(request, user=user)
        catalog = request.app.state.MODELS or {}
    if invoke_model_id not in catalog:
        raise HTTPException(status_code=404, detail='Model not found')

    code = f'RW-{secrets.randbelow(900000) + 100000}'
    pdf_b64 = base64.b64encode(build_probe_pdf(code)).decode('ascii')
    form_data = {
        'model': invoke_model_id,
        'stream': False,
        'max_tokens': 64,
        'temperature': 0,
        'metadata': {'disable_fallback': True, 'capability_probe': True},
        'messages': [
            {
                'role': 'user',
                'content': [
                    {
                        'type': 'text',
                        'text': (
                            'Read the attached PDF file and reply ONLY with the exact code after '
                            '"PDF PROBE CODE:". If you cannot read the PDF, reply ONLY with "NO_PDF".'
                        ),
                    },
                    {
                        'type': 'file',
                        'file': {
                            'filename': 'pdf-capability-probe.pdf',
                            'file_data': f'data:application/pdf;base64,{pdf_b64}',
                        },
                    },
                ],
            }
        ],
    }

    from open_webui.utils.chat import generate_chat_completion

    status = 'rejected'
    supported = False
    detail = ''

    try:
        async with asyncio.timeout(30):
            response = await generate_chat_completion(
                request,
                form_data,
                user=user,
                bypass_filter=True,
                bypass_system_prompt=True,
            )
    except HTTPException as error:
        detail = str(error.detail or '请求被拒绝')[:200]
    except TimeoutError:
        detail = '请求超时'
    except Exception as error:
        detail = f'{type(error).__name__}: {error}'[:200]
    else:
        payload: Any = response
        http_status = 200
        if isinstance(response, JSONResponse):
            http_status = response.status_code
            try:
                payload = json.loads(bytes(response.body).decode('utf-8'))
            except Exception:
                payload = bytes(response.body).decode('utf-8', 'ignore')
        if http_status >= 400:
            detail = (_extract_error_text(payload) or f'HTTP {http_status}')[:200]
        else:
            text = _extract_assistant_text(payload)
            if code.lower() in text.lower():
                status = 'supported'
                supported = True
                detail = ''
            else:
                status = 'ignored'
                supported = False
                detail = 'API 返回成功但未读取到 PDF 内容（可能被网关忽略）'

    probe_record = {
        'status': status,
        'supported': supported,
        'checked_at': int(time.time()),
        'detail': detail,
    }

    if save:
        existing = await Models.get_model_by_id(model_id, db=db)
        if existing is not None:
            meta_dict = existing.meta.model_dump() if existing.meta else {}
            caps = dict(meta_dict.get('capabilities') or {})
            caps['pdf_input'] = supported
            meta_dict['capabilities'] = caps
            meta_dict['pdf_input_probe'] = probe_record
            await Models.update_model_by_id(
                model_id,
                ModelForm(
                    id=existing.id,
                    base_model_id=existing.base_model_id,
                    name=existing.name,
                    meta=ModelMeta(**meta_dict),
                    params=existing.params,
                    access_grants=None,
                    is_active=existing.is_active,
                ),
                db=db,
            )
        else:
            await Models.insert_new_model(
                ModelForm(
                    id=model_id,
                    name=name or model_id,
                    meta=ModelMeta(capabilities={'pdf_input': supported}, pdf_input_probe=probe_record),
                    params=ModelParams(),
                ),
                user.id,
                db=db,
            )

    return {
        'model_id': model_id,
        'supported': supported,
        'status': status,
        'detail': detail,
        'probe': probe_record,
        'saved': save,
    }
