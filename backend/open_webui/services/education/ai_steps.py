"""教学模块的每一处模型调用都登记为一个「AI 步骤」，用哪个模型、思考多少都由步骤决定。

管理员「写作辅导」里的 AI 步骤设置表、教师作业页的 AI 设置卡都按这里的登记生成，说明不会和
实际行为脱节。除辅导对话走聊天流水线外，每处调用都先经 resolve_step_model 解析模型、再经
call_step_model 发出并写明步骤；测试逐一核对教学代码里的模型调用，新加一处调用就得先在这里登记。

只有辅导对话的思考档位可以交给教师（及学生）；通读与补看、读者试读、图片识别、班级论证归纳
始终按管理员的设定，各班结果才可比——试跑里关掉通读的思考，漏判误判明显增多。
辅导对话的模型始终是学生在写作区选的：学生能选哪些由模型访问控制决定，不另设固定模型。
"""

import logging
from datetime import datetime
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field

from open_webui.models.config import Config
from open_webui.models.education import (
    AssignmentModelParams,
    ThinkingControl,
    ThinkingSetting,
)
from open_webui.utils.chat import generate_chat_completion
from open_webui.utils.provider_quirks import step_quirks
from open_webui.utils.models import get_all_models
from open_webui.utils.retry import RETRY_TRANSIENT_FLAG
from open_webui.utils.thinking import THINKING_LEVEL_PARAM, ThinkingSupport

log = logging.getLogger(__name__)

StepKey = Literal[
    'coaching_chat',
    'first_read',
    'revision_review',
    'whole_review',
    'reader_check',
    'photo_transcription',
    'image_parsing',
    'class_insight',
]
PlatformStepKey = Literal[
    'first_read',
    'revision_review',
    'whole_review',
    'reader_check',
    'photo_transcription',
    'image_parsing',
    'class_insight',
]
# 管理员没给这一步指定模型时用谁的：学生在写作区选的 / 教师触发时选的 / 没有可回落的（必须指定）。
ModelSource = Literal["student_chat_model", "teacher_chat_model", "admin_model"]


class AiStep(BaseModel):
    key: StepKey
    model_source: ModelSource
    # 管理员能否给这一步指定固定模型；辅导对话不能（见模块说明）。
    model_configurable: bool
    teacher_controllable: bool


AI_STEPS: tuple[AiStep, ...] = (
    AiStep(
        key='coaching_chat',
        model_source='student_chat_model',
        model_configurable=False,
        teacher_controllable=True,
    ),
    # 修订初稿的第一次通读，以及暂缓项的补看：补看按通读的结论复核，两者必须同一个模型、同一种想法。
    AiStep(key='first_read', model_source='student_chat_model', model_configurable=True, teacher_controllable=False),
    AiStep(
        key='revision_review', model_source='student_chat_model', model_configurable=True, teacher_controllable=False
    ),
    AiStep(key='whole_review', model_source='student_chat_model', model_configurable=True, teacher_controllable=False),
    AiStep(key='reader_check', model_source='student_chat_model', model_configurable=True, teacher_controllable=False),
    # 两类图片识读没有可回落的模型：没指定就关闭对应识读，原图仍可上传。
    AiStep(key='photo_transcription', model_source='admin_model', model_configurable=True, teacher_controllable=False),
    AiStep(key='image_parsing', model_source='admin_model', model_configurable=True, teacher_controllable=False),
    AiStep(key='class_insight', model_source='teacher_chat_model', model_configurable=True, teacher_controllable=False),
)
AI_STEPS_BY_KEY = {step.key: step for step in AI_STEPS}


RetryScopeKey = Literal["assignment_chat", "platform_steps", "personal_writing"]


class RetryScope(BaseModel):
    """一处在服务商一时出错（429、5xx、连接或超时）时自动重发的模型调用，见 utils/retry.py。

    admin_toggle 为假的始终重发；为真的由管理员在「写作辅导」设置里开关（education.auto_retry）。
    """

    key: RetryScopeKey
    admin_toggle: bool


# 管理员设置页的「自动重发」按这张表生成，发请求时是否重发也读这张表，两边不会说法不一。
RETRY_SCOPES: tuple[RetryScope, ...] = (
    RetryScope(key="assignment_chat", admin_toggle=False),
    # call_step_model 发出的通读与补看、读者试读、班级归纳；图片识别按页自己重发，不在这里。
    RetryScope(key="platform_steps", admin_toggle=False),
    # 个人写作的辅导对话：不是作业，默认不重发，管理员可打开。
    RetryScope(key="personal_writing", admin_toggle=True),
)
RETRY_SCOPES_BY_KEY = {scope.key: scope for scope in RETRY_SCOPES}
# 写作会话的 scope → 它的辅导对话属于哪一处
_CHAT_RETRY_SCOPE = {"assignment": "assignment_chat", "personal": "personal_writing"}


class AutoRetryPolicy(BaseModel):
    """管理员能开关的那几处（RETRY_SCOPES 里 admin_toggle 为真的），各一项。"""

    model_config = ConfigDict(extra="forbid")

    personal_writing: bool


async def get_auto_retry_policy() -> AutoRetryPolicy:
    return AutoRetryPolicy.model_validate(await Config.get("education.auto_retry"))


async def writing_chat_retries(session_scope: Optional[str]) -> bool:
    """写作区辅导对话要不要自动重发：作业的始终重发，个人写作看管理员设置；不在写作区的普通对话不重发。"""
    key = _CHAT_RETRY_SCOPE.get(session_scope or "")
    if key is None:
        return False
    if not RETRY_SCOPES_BY_KEY[key].admin_toggle:
        return True
    return getattr(await get_auto_retry_policy(), key)


class CoachingChatPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    control: ThinkingControl
    default: ThinkingSetting


class PlatformStepPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # 空：按登记的 model_source 用学生 / 教师选的模型；两类图片识读为空即关闭对应调用。
    model: Optional[str] = Field(default=None, min_length=1, max_length=256)
    thinking: ThinkingSetting


class EducationAiStepPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    coaching_chat: CoachingChatPolicy
    revision_review: PlatformStepPolicy
    whole_review: PlatformStepPolicy
    first_read: PlatformStepPolicy
    reader_check: PlatformStepPolicy
    photo_transcription: PlatformStepPolicy
    image_parsing: PlatformStepPolicy
    class_insight: PlatformStepPolicy


async def get_ai_step_policy() -> EducationAiStepPolicy:
    return EducationAiStepPolicy.model_validate(await Config.get("education.ai_steps"))


def thinking_params(setting: ThinkingSetting) -> dict:
    return {} if setting == "model_default" else {THINKING_LEVEL_PARAM: setting}


class StepModel(BaseModel):
    """一个平台步骤这次实际用的模型。fixed：管理员为这一步指定的，学生 / 教师未必有权在聊天里用它。"""

    model_id: str
    fixed: bool


async def staff_step_models(request, user):
    from open_webui.utils.model_identity import default_model_names, staff_model_label

    models = await available_models(request, user)
    defaults = default_model_names(request)
    return {mid: {**model, 'name': staff_model_label(model, defaults)} for mid, model in models.items()}


async def available_models(request, user) -> dict:
    # 模型列表是进程内缓存，重启后要等有人请求过才会填上，与对话接口一样先补一次。
    if not request.app.state.MODELS:
        await get_all_models(request, user=user)
    return request.app.state.MODELS


class ImageParsingModelView(BaseModel):
    id: str
    name: str
    available: bool


async def describe_image_parsing_model(
    request,
    user,
    policy: EducationAiStepPolicy,
    step: Literal['image_parsing', 'photo_transcription'] = 'image_parsing',
) -> ImageParsingModelView | None:
    """Read-only platform selection; never substitutes the assignment's coaching model."""
    model_id = getattr(policy, step).model
    if not model_id:
        return None
    model = (await staff_step_models(request, user)).get(model_id)
    capabilities = ((model or {}).get('info') or {}).get('meta', {}).get('capabilities') or {}
    return ImageParsingModelView(
        id=model_id,
        name=(model or {}).get('name') or model_id,
        available=model is not None and capabilities.get('vision') is not False,
    )


async def resolve_step_model(
    request,
    user,
    step: PlatformStepKey,
    requested_model_id: Optional[str] = None,
    policy: Optional[EducationAiStepPolicy] = None,
) -> Optional[StepModel]:
    """这一步此刻用哪个模型；None 表示没有可用的。

    管理员指定的模型还在就用它（fixed）；指定的已被删掉时记一条告警，回落到学生 / 教师选的模型
    （管理员页同时标红提示）。图片识别没有回落，指定的不在了就是 None。
    """

    policy = policy or await get_ai_step_policy()
    configured = getattr(policy, step).model
    if configured:
        if configured in await available_models(request, user):
            return StepModel(model_id=configured, fixed=True)
        log.warning("AI step %s: configured model %s is not available", step, configured)
    if AI_STEPS_BY_KEY[step].model_source == "admin_model" or not requested_model_id:
        return None
    return StepModel(model_id=requested_model_id, fixed=False)


def with_teaching_date(messages: list[dict]) -> list[dict]:
    """Add Beijing's date to this request only, leaving prompts and reusable history intact."""
    today = datetime.now(ZoneInfo('Asia/Shanghai')).date()
    weekday = '一二三四五六日'[today.weekday()]
    stamp = f'【当前日期】今天是{today.year}年{today.month}月{today.day}日，星期{weekday}（北京时间，UTC+8）。'
    if not messages or messages[0].get('role') != 'system':
        return [{'role': 'system', 'content': stamp}, *messages]

    system = messages[0]
    content = system['content']
    if isinstance(content, list):
        content = [*content, {'type': 'text', 'text': stamp}]
    else:
        content = f'{content}\n\n{stamp}'
    return [{**system, 'content': content}, *messages[1:]]


async def call_step_model(
    request,
    user,
    step: PlatformStepKey,
    model: StepModel,
    messages: list[dict],
    policy: Optional[EducationAiStepPolicy] = None,
):
    """平台步骤的单次非流式模型调用：按该步骤的思考档位发出；管理员指定的模型跳过模型访问控制。"""

    policy = policy or await get_ai_step_policy()
    payload = {
        'model': model.model_id,
        'messages': with_teaching_date(messages),
        'stream': False,
        **thinking_params(getattr(policy, step).thinking),
        # 服务商一时出错时由 OpenAI 兼容路由自动重发;图片识别逐页自己重发(draft_import),这里不叠加。
        'metadata': {RETRY_TRANSIENT_FLAG: step not in ('image_parsing', 'photo_transcription')},
    }
    return await generate_chat_completion(
        request, form_data=payload, user=user, bypass_filter=model.fixed,
        bypass_system_prompt=step in ('first_read', 'revision_review', 'whole_review'),
    )


class StepModelNotAllowed(ValueError):
    pass


async def call_captured_model(request, user, step: StepKey, config, messages, stream=False):
    """Assignment-bound execution retains the same stage registry as other teaching."""
    if step not in ('first_read', 'coaching_chat', 'revision_review', 'whole_review'):
        raise ValueError('This stage does not use an assignment teaching model')
    return await generate_chat_completion(request, {
        'model': config['ai']['model_id'], 'messages': with_teaching_date(messages), 'stream': stream,
        **config['binding']['params'], **thinking_params(config['ai']['thinking']),
        'metadata': {RETRY_TRANSIENT_FLAG: True},
    }, user=user, bypass_system_prompt=True)


def ensure_step_models_valid(
    policy: EducationAiStepPolicy, previous: EducationAiStepPolicy, models: dict
) -> None:
    """保存设置时：新选的模型必须存在，图片识别的还得能看图。

    没改动的不再校验——已被删掉的模型照旧留着，由管理员页标红提示，不挡住保存别的设置。
    """

    for step in (step for step in AI_STEPS if step.model_configurable):
        model_id = getattr(policy, step.key).model
        if not model_id or model_id == getattr(previous, step.key).model:
            continue
        model = models.get(model_id)
        if model is None:
            raise StepModelNotAllowed(f"Model {model_id} is not available")
        capabilities = ((model.get("info") or {}).get("meta") or {}).get("capabilities") or {}
        if step.key in ('image_parsing', 'photo_transcription') and capabilities.get('vision') is False:
            raise StepModelNotAllowed(f"Model {model_id} cannot read images")


class ModelParamsNotAllowed(ValueError):
    pass


def ensure_model_params_allowed(params: AssignmentModelParams, policy: EducationAiStepPolicy) -> None:
    """教师只能设管理员下放了的部分：仅管理员时什么都不能设，交给学生开关要管理员允许。"""

    control = policy.coaching_chat.control
    if control == "admin" and params != AssignmentModelParams():
        raise ModelParamsNotAllowed("Thinking for the coaching chat is set by the administrator")
    if control == "teacher" and params.students_choose_thinking:
        raise ModelParamsNotAllowed("The administrator has not allowed students to switch thinking")


class CoachingThinking(BaseModel):
    """一次辅导对话实际用的思考档位，以及它从哪来。"""

    control: ThinkingControl
    level: ThinkingSetting
    # admin：管理员默认；teacher：本作业设的；student：学生这轮关掉了。
    source: Literal["admin", "teacher", "student"]
    students_choose: bool


def resolve_coaching_thinking(
    policy: EducationAiStepPolicy,
    params: AssignmentModelParams,
    student_choice: Optional[str] = None,
) -> CoachingThinking:
    """辅导对话的思考档位：按管理员此刻的下放方式解读作业设置。

    管理员事后收回下放时，作业里存的设置不再生效，直接回到管理员默认。学生只能在允许时
    把这一轮关掉（student_choice == "off"），其余值一律按作业设的档位。
    """

    control = policy.coaching_chat.control
    default = policy.coaching_chat.default
    if control == "admin":
        return CoachingThinking(control=control, level=default, source="admin", students_choose=False)

    level, source = (params.thinking, "teacher") if params.thinking else (default, "admin")
    students_choose = control == "student" and params.students_choose_thinking
    if students_choose and student_choice == "off":
        return CoachingThinking(control=control, level="off", source="student", students_choose=True)
    return CoachingThinking(control=control, level=level, source=source, students_choose=students_choose)


class StepView(BaseModel):
    """管理员表与教师卡的一行：步骤、模型从哪来、由谁定、当前生效的档位。

    model_id 是管理员为这一步指定的模型（没指定为空）；model_available 为假时它已被删掉，
    这一步回落到 model_source（图片识别则不可用）。
    """

    key: StepKey
    model_source: ModelSource
    model_id: Optional[str] = None
    model_name: Optional[str] = None
    model_available: bool = True
    control: ThinkingControl
    thinking: ThinkingSetting
    # 所选模型的思考格式（服务商），以及所选模型与档位要提醒管理员的事（utils/provider_quirks.py）。
    thinking_format: Optional[str] = None
    quirks: list[dict] = []


def describe_steps(
    policy: EducationAiStepPolicy, models: dict, coaching: Optional[CoachingThinking] = None
) -> list[StepView]:
    """按登记顺序列出各步骤；给出 coaching 时辅导对话那一行用作业的实际生效值。"""

    rows = []
    for step in AI_STEPS:
        if step.key == "coaching_chat":
            control = coaching.control if coaching else policy.coaching_chat.control
            thinking = coaching.level if coaching else policy.coaching_chat.default
            model_id = None
        else:
            step_policy = getattr(policy, step.key)
            control, thinking, model_id = "admin", step_policy.thinking, step_policy.model
        model = models.get(model_id) if model_id else None
        support = (model or {}).get("thinking_support")
        thinking_format = (model or {}).get("thinking_format")
        quirks = step_quirks(step.key, thinking, thinking_format, ThinkingSupport(**support) if support else None)
        rows.append(
            StepView(
                key=step.key,
                model_source=step.model_source,
                model_id=model_id,
                model_name=(model or {}).get("name") or model_id,
                model_available=model_id is None or model is not None,
                control=control,
                thinking=thinking,
                thinking_format=thinking_format,
                quirks=quirks,
            )
        )
    return rows
