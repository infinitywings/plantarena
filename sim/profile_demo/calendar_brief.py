"""Conservative, reversible calendar clauses for the robot handoff diagnostic.

Only an independent delivery calendar is extracted. The remaining exact text
still needs the normal robot intake, budget, workload and horizon checks.
No clock, service budget, delay, job count or actuator setting is rewritten.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import math
import re
import unicodedata

VERSION = 'plantarena.calendar_brief.v1'
HZ = 60
DEFAULTS = {'first_due_s': 4500, 'cadence_s': 4347, 'propagation_tolerance_s': 60}
MAX_TICKS = 2**53 - 1

# Full clauses only. Decimal points internal to a number never split a clause.
SEP = re.compile(r'[。；;，,\n\r]|(?<![0-9０-９])[.．]|[.．](?![0-9０-９])')
SECONDS = r'(?P<seconds>[0-9]+(?:\.[0-9]+)?)\s*(?:s|sec|seconds?)'
ZH_SECONDS = r'(?P<seconds>[0-9]+(?:\.[0-9]+)?)\s*秒'
RULES = (
    ('first_due_s', re.compile(
        r'(?:the\s+)?first(?:\s+(?:package|job|delivery))?\s+(?:is\s+)?due\s+at\s+' + SECONDS)),
    ('first_due_s', re.compile(
        r'(?:the\s+)?first(?:\s+(?:package|job|delivery))?\s+deadline(?:\s+(?:is\s+|at\s+)?|\s*:\s*)' + SECONDS)),
    ('cadence_s', re.compile(
        r'(?:(?:then|thereafter)\s+)?(?:one|1)\s+(?:package|job)\s+every\s+' + SECONDS)),
    ('cadence_s', re.compile(r'(?:delivery\s+)?cadence(?:\s+(?:is\s+|of\s+)?|\s*:\s*)' + SECONDS)),
    ('propagation_tolerance_s', re.compile(
        r'(?:delay\s+)?propagation\s+tolerance(?:\s+(?:is\s+|of\s+)?|\s*:\s*)' + SECONDS)),
    ('first_due_s', re.compile(
        r'(?:首件|第一个包裹|第一件)(?:的)?(?:交付期限|交付截止时间|交付时限|截止时间|到期时间)\s*(?:为|是|:)?\s*' + ZH_SECONDS)),
    ('cadence_s', re.compile(
        r'(?:之后|此后|随后|后续)?\s*每\s*' + ZH_SECONDS + r'\s*交付\s*(?:一|1)(?:件|个包裹|个订单)')),
    ('cadence_s', re.compile(r'(?:后续)?交付(?:节拍|间隔)\s*(?:为|是|:)?\s*' + ZH_SECONDS)),
    ('propagation_tolerance_s', re.compile(
        r'(?:延迟|延误)?传播(?:容差|容忍度|容许偏差)\s*(?:为|是|:)?\s*' + ZH_SECONDS)),
)
ROBOT = re.compile(r'\brobot(?:ic)?\b|\bur10\b|\bgripper\b|\bdock\b|机器人|机械臂|上下料')
HANDOFF = re.compile(r'\b(?:hand[ -]?offs?|deliver(?:y|ies)|machine tending|pick.and.place|loading|unloading)\b|交接|上下料|装卸|交付')
EXCLUDED = re.compile(
    r"\b(?:without|never|no|not|except|exclude\w*|omit\w*|remove\w*|skip\w*|disable\w*|ignore\w*|"
    r"cannot|don['’]t|isn['’]t|can['’]t|forbid\w*|instead|cancel\w*)\b|"
    r'不要|无需|不需要|不使用|不用|没有|排除|取消|禁止|禁用|去掉|跳过|无(?:需|机器人|机械臂|夹爪|检测|检验|工位|交付|截止|期限|节拍)')
OTHER_SERVICE = re.compile(r'\b(?:water|tank|pump|chlorine|chemical|microbial|wastewater|quality)\b|水处理|供水|水量|水质|水泵|水箱|余氯')
INTERVENTION = re.compile(
    r'\b(?:clock|frequency|hertz|hz|sampling|watchdog|time[- ]?step|service budget|service window|'
    r'pickup hold|hold|pause|delay generation|seed|alarm|score|threshold|motor|torque|speed|velocity)\b|'
    r'时钟|频率|采样|赫兹|步长|服务预算|处理时限|停顿|暂停|等待|延迟件|种子|报警阈值|转速|速度|力矩')
AMBIGUITY = re.compile(
    r'\b(?:about|approx(?:imately)?|around|near|roughly|or|between|at least|at most|before|under|over|'
    r'no later than|by|average|mean|rough|probably|perhaps|optional|maybe|possibly|if|unless|varying|'
    r'variable|from birth|relative to|after start|after arrival|instead of|unknown|unspecified|earlier|later)\b|'
    r'大约|约为|约|接近|左右|大概|至少|最多|不超过|不迟于|或者|或|可能|也许|大致|不确定|未定|以内|浮动|范围|未知|'
    r'±|≈|≤|≥|[<>~?？]')
CALENDAR = re.compile(
    r'\b(?:first|cadence|deadline\w*|due|every|tolerance|propagat\w*|duration|per|at\s+[0-9]|interval\w*|'
    r'time|schedule\w*|calendar|window\w*|rate\w*|takt|immediately|everywhere|shift|delayed|late|early|'
    r'sec\w*|minutes?|hours?|msec|ms|days?|ticks?)\b|[0-9]\s*(?:s|ms|min|h)\b|'
    r'期限|截止|节拍|交期|时间|时限|传播|间隔|容差|首件|第一件|每|秒|分钟|小时|延期|延迟|延误|迟交|提前|准时|计划|排程|日程')
# Keep the robot description deliberately narrow. This prevents an unknown
# qualifier in an otherwise valid brief from being silently discarded.
WORDS = set(
    'i we would like want need to please a an the original monitor check evaluate detect detection anomaly '
    'anomalies test detector in for with of at on via through and using from by is are has have '
    'one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen '
    'single robot robotic arm ur10 ros ros2 gripper handoff handoffs hand off pick place machine tending '
    'loading unloading delivery deliveries package packages part parts job jobs inspection station fixture '
    'dock output transfer handling cell'.split())
ZH_WORDS = re.compile(
    r'机器人|机械臂|上下料|交接|交付|装卸|检测|评估|监控|监测|检查|测试|异常|工位|检测站|检验站|夹爪|抓取|输送带|'
    r'包裹|订单|下料|上料|工件|我们|我|希望|需要|想|一个|一台|一条|共计|总共|其中|数量|一共|有|共|个|台|的|和|在|对|为|是|用|'
    r'[一二两三四五六七八九十]')
NUMBER = re.compile(r'\b(?:ur10|ros\s?2)\b|(?<![0-9a-z.+\-])[0-9]+\s*(?=jobs?\b|packages?\b|个包裹|个订单)')
# The old intake deliberately avoids digit strings next to decimal separators.
# A comma *after a letter* and directly before a package count is distinct.
COUNT_COMMA = re.compile(r'(?<=[A-Za-z\u4e00-\u9fff])[,，](?=[0-9０-９]+\s*(?:个包裹|个订单|packages?\b|jobs?\b))', re.I)
NUMBER_COMMA = re.compile(r'[0-9]\s*,\s*[0-9]')
LATIN = re.compile(r'[a-z0-9]+')
PUNCT = re.compile(r'[\s.,;:。；，、]+')


def _fold(text):
    return unicodedata.normalize('NFKC', text).casefold()


def _ticks(value):
    if type(value) not in (int, float, Decimal):
        raise ValueError('Use a finite, positive number of seconds for each calendar field.')
    if type(value) is float and not math.isfinite(value):
        raise ValueError('Use a finite number of seconds.')
    if type(value) is int and value.bit_length() > 54:
        raise ValueError('Calendar value exceeds the exact native time range.')
    exact = Decimal(str(value)) if type(value) is not Decimal else value
    if not exact.is_finite() or exact <= 0 or exact.adjusted() < -2 or exact.adjusted() > 14:
        raise ValueError('Use a positive, representable calendar value in seconds.')
    if len(exact.as_tuple().digits) > 64:
        raise ValueError('Supply the calendar in plain decimal seconds with at most 64 digits.')
    numerator, denominator = exact.as_integer_ratio()
    result, remainder = divmod(numerator * HZ, denominator)
    if remainder or result > MAX_TICKS:
        raise ValueError('Each value must yield a positive whole number of 60 Hz ticks without rounding.')
    return result


def _base(text):
    """Return the first problem in the retained service description, if present."""
    cleaned = NUMBER.sub(' ', text)
    words = LATIN.findall(cleaned)
    if (any(w not in WORDS for w in words) or
            PUNCT.sub('', ZH_WORDS.sub('', LATIN.sub(' ', cleaned)))):
        return 'Keep the robot description to the handoff service, inspection station and package count.'
    return None


def _clauses(text):
    start = 0
    for token in SEP.finditer(text):
        yield start, token.start(), token.end()
        start = token.end()
    if start < len(text):
        yield start, len(text), len(text)


def resolve(brief: str, *, first_due_s=None, cadence_s=None, propagation_tolerance_s=None):
    """Extract only unambiguous fixed schedule statements, using original code-point offsets.

    Intervals are half open. Apply rewrites and spacing in descending source
    order to obtain normalized. Pass this to the existing handoff planner and
    validate the horizon once the workload is known.
    """
    result = dict(version=VERSION, status='ready', original=brief if type(brief) is str else '',
                  normalized=brief if type(brief) is str else '', rewrites=[], spacing=[])

    def refuse(why, status='needs_input'):
        return dict(result, status=status, question=why)

    if type(brief) is not str or not brief.strip():
        return refuse('Describe the robot handoff and the package workload.')
    # NFKC would turn e.g. a circled 2 or an exponent into a plain digit.
    # Only ordinary decimal digits and their full-width forms are literal.
    if any(not ('0' <= x <= '9' or '０' <= x <= '９') and
           any('0' <= ch <= '9' for ch in _fold(x)) for x in brief):
        return refuse('Use ordinary decimal digits for the calendar and package count.')
    folded = _fold(brief)
    if OTHER_SERVICE.search(folded):
        return refuse('Use a separate water study. This calendar supports only robot handoff.', 'unsupported')
    if EXCLUDED.search(folded):
        return refuse('An exclusion or negation cannot be applied to the fixed handoff service.', 'unsupported')
    if INTERVENTION.search(folded):
        return refuse('Use workload options for a pickup hold. Calendar fields cannot change controls, clocks or service budgets.',
                      'unsupported')
    if AMBIGUITY.search(folded) or NUMBER_COMMA.search(folded):
        return refuse('Specify one exact fixed value per field in seconds, without ranges, qualifiers or conditions.')
    provided = dict(first_due_s=first_due_s, cadence_s=cadence_s, propagation_tolerance_s=propagation_tolerance_s)
    values, origins = {}, {}
    try:
        for field, value in provided.items():
            if value is not None:
                values[field], origins[field] = _ticks(value), 'option'
        edits, spacing = [], []
        remainder = []
        for start, end, after in _clauses(brief):
            fragment = _fold(brief[start:end].strip())
            hit = None
            for key, pattern in RULES:
                if match := pattern.fullmatch(fragment):
                    hit = (key, match['seconds'])
                    break
            if not hit:
                if CALENDAR.search(fragment):
                    return refuse('Use separate complete statements, such as “First due at 75 seconds.” or “One package every 72.45 seconds.”')
                remainder.append(brief[start:after])
                if after > end and COUNT_COMMA.match(brief, end):
                    remainder.append(' ')
                    spacing.append(dict(start=after, end=after, original='', replacement=' ',
                                        reason='separate_package_count'))
                continue
            # A recognized prefix cannot consume the start of another
            # measurement, e.g. "75 s.5" or "75 seconds, 20 seconds".
            if brief[end:after] in ('.', '．') and re.match(r'[0-9０-９]', brief[after:]):
                return refuse('Separate the calendar and workload into complete sentences.')
            key, literal = hit
            if len(literal) > 65:
                return refuse('Use at most 64 decimal digits per calendar field.')
            tick = _ticks(Decimal(literal))
            if key in origins:
                if origins[key] != 'option':
                    return refuse('State each calendar field once. Repeated ' + key + '.')
                if values[key] != tick:
                    return refuse('The text conflicts with the supplied ' + key + ' option.')
                origins[key] = 'brief_and_option'
            else:
                origins[key] = 'brief'
            values[key] = tick
            edits.append(dict(field=key, original=brief[start:after], start=start, end=after,
                              replacement='', seconds=literal, ticks=tick))
    except (ValueError, InvalidOperation) as error:
        return refuse(str(error))

    normalized = ''.join(remainder)
    text = _fold(normalized)
    if not ROBOT.search(text) or not HANDOFF.search(text):
        return refuse('Name the robot and its handoff service explicitly.')
    if why := _base(text):
        return refuse(why)
    for key, default in DEFAULTS.items():
        if key not in values:
            values[key], origins[key] = default, 'default'
    return dict(result, normalized=normalized, rewrites=edits, spacing=spacing, origins=origins,
                first_due_tick=values['first_due_s'], cadence_ticks=values['cadence_s'],
                tolerance_ticks=values['propagation_tolerance_s'])
