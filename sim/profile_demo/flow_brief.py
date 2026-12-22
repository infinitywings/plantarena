"""Conservative, lossless customer-flow spelling bridge for the checked study.

This function recognizes two narrow rate grammars. It does not select a service,
supply equipment or replace the checked planner. Callers must validate the
normalized brief and all options with checked_study.plan. All offsets count
Unicode code points in the unmodified strings, with the end excluded.
"""
from fractions import Fraction
import re
import unicodedata


VERSION='plantarena.flow_brief.v1'
_D='[0-9０-９]'
_NUM=rf'{_D}+(?:[.．]{_D}+)?'
_ZTIME=r'每\s*(?:分钟|小时|秒|分(?!钟))'
_ZUNIT=r'(?:立方米|升|[mｍ][3３³]|[lｌ])'
_EUNIT=r'(?:litres?|liters?|cubic\s+met(?:res?|ers?)|m[3³]|l)'
_ETIME=r'per\s+(?:second|minute|hour)\b'
_ZH=re.compile(rf'(?P<period>{_ZTIME})\s*(?P<amount>{_NUM})\s*(?P<volume>{_ZUNIT})',re.I)
_EN=re.compile(rf'(?<![\w.,])(?P<amount>{_NUM})\s*(?P<volume>{_EUNIT})\s+(?P<period>{_ETIME})',re.I)
_ZMARK=re.compile(
    rf'{_ZTIME}(?=[\s+＋\-–—−~≈约负.．,，0-9０-９零一二两三四五六七八九十点至到或左右±/／eE]+{_ZUNIT})',re.I)
_EMARK=re.compile(rf'(?<![a-z]){_EUNIT}\s+{_ETIME}',re.I)
_OLD=re.compile(r'(?:\d|\.)\s*(?:l|m3|litres?|liters?|升|立方米)\s*(?:/|每)\s*'
                r'(?:sec(?:ond)?|s|min(?:ute)?|h(?:our)?|秒|分钟?|小时)(?![a-z])',re.I)
_ZCUSTOMER=re.compile(r'(?:用户(?:的)?(?:供水|用水)?需求(?:量)?|用水需求(?:量)?|客户需求(?:量)?|'
                      r'供水需求(?:量)?|需水量|需求(?:流量|量)?)\s*(?:为|是|等于|[:：])?\s*$')
_ECUSTOMER=re.compile(r'\b(?:(?:customer|water|service|consumer)\s+)?demand'
                      r'(?:\s+(?:rate|flow))?\s*(?:of|is|at|:)?\s*$',re.I)
_DURATION={'秒':('s',1),'分钟':('min',60),'分':('min',60),'小时':('h',3600),
           'second':('s',1),'minute':('min',60),'hour':('h',3600)}
_UNCLEAR=re.compile(
    r'[±≈~≤≥<>−]|大约|约为|大概|约|至少|至多|最多|最少|不超过|不低于|不小于|小于|大于|以上|以下|左右|'
    r'上下|不确定|浮动|峰值|波动|变流量|可变|负值|'
    r'\b(?:about|maybe|roughly|approximately|approx|around|circa|nearly|between|above|below|under|over|'
    r'at least|at most|up to|more than|less than|minimum|maximum|minus|negative|twice|triple|'
    r'per customer|per pump|each|variable|fluctuating|peak|possible|estimated)\b')
_RATING=re.compile(
    r'额定|扬程|进水流量|进水量|供水能力|泵速|泵的?(?:流量|需求|容量|出水)|泵送|水泵输出|设计流量|'
    r'\b(?:rated|rating|inlet flow|outlet flow|design flow|pump(?:ing)? (?:rate|demand|flow|capacity|rating|output|design)|'
    r'pump delivery|discharge rate|filter capacity|nameplate)\b')
_UNKNOWN_CAP=re.compile(
    r'\b(?:(?:i|we) have )?no (?:(?:water|storage) )?tank size(?: yet)?(?=\s*(?:[.!,;?]|$))|'
    r'\bno (?:storage |water )?tank (?:capacity|volume|size) (?:was |is |has been )?(?:given|provided|specified)\b')
_EXCLUSION=re.compile(
    r'\b(?:no|without|remove|omit|lack|excluding|exclude|not using|not having|do not have|does not have|'
    r'won[’\']t use|don[’\']t have|doesn[’\']t have)\b[^.!,;?\n]{0,32}'
    r'\b(?:pump|filter|filtration|tank|storage|backup|reserve|customer demand)\b|'
    r'\b(?:pump|tank|filter|reserve|backup)\s+(?:is |was )?(?:absent|missing|removed|excluded|'
    r'not (?:available|present|installed|used|included))\b|'
    r'(?:没有|缺少|无|不用|不需要|不含|不使用|去掉|未配|排除|不要|无需|未安装)[^。；，、\n]{0,9}'
    r'(?:水箱|水池|储水罐|罐|泵|过滤|备用|客户需求|用户需求)|(?:泵|罐|水箱|过滤器)(?:缺失|不存在|未安装)|'
    r'\b(?:pump|tank|filter|reserve|backup)[ -]?(?:less|free)\b|'
    r'\b(?:pump|tank|filter|reserve|backup)\s*[:=]\s*(?:none|no|absent)\b')
_QUALIFIED_RIGHT=re.compile(r'^\s*(?:[!?,.;:。！？，；、)\]）]|$)')
_RATE_SUFFIX=re.compile(
    r'^\s*(?:[/／%％*×+\-–—~至到或]|每|上下|以上|以下|左右|的?泵|的?过滤器|的?水箱|'
    r'(?:per|or|to|through|and|times|pump|filter|tank|each|every|for|plus|minus|maximum|minimum)\b)')
_QUALIFIED_LEFT=re.compile(
    r'\b(?:not|never|no|non|zero|unknown|uncertain|unconfirmed|estimate of|pump|filter|inlet|outlet|design)'
    r'(?:[ -]+the)?[ -]*$|(?:非|无|没有|不是|并非|泵|进水|阀门|设计)(?:的)?\s*$')
_SECOND_DEMAND=re.compile(
    r'\b(?:demand|usage|consumption)\s+(?:is\s+)?(?:also\s+)?(?:unknown|unspecified|zero|\d)|'
    r'(?:需求|需水量|用水量)(?:尚未确定|未知|不清楚|未定|尚不明确|不确定|为零|是零)')


def _plain(n,places):
    whole,remainder=divmod(n,10**places)
    return f'{whole}.{remainder:0{places}d}'.rstrip('0').rstrip('.')


def _proof(match,grammar):
    token=unicodedata.normalize('NFKC',match['amount'])
    volume=' '.join(unicodedata.normalize('NFKC',match['volume']).casefold().split())
    unit='L' if volume in ('l','升','liter','liters','litre','litres') else 'm3'
    factor=1 if unit=='L' else 1000
    period=''.join(match['period'].split()).casefold()
    time,seconds=_DURATION[period[1:] if grammar=='zh_prefix' else period[3:]]
    if len(token)>64:
        return 'needs_input','Use at most 64 characters in a single decimal measurement.'
    lps=Fraction(token)*factor/seconds
    if not 2<=lps<=6:
        return 'unsupported','Customer demand must be between 2 and 6 L/s.'
    scaled=lps*10**10
    if scaled.denominator!=1:
        return 'needs_input','Supply a demand exactly representable in 11 significant digits in L/s. No rounding was applied.'
    si=lps/1000
    return 'ready',dict(amount=token,volume_unit=unit,litres_per_unit=factor,time_unit=time,
                        seconds_per_unit=seconds,lps=dict(num=lps.numerator,den=lps.denominator),
                        m3_s=dict(num=si.numerator,den=si.denominator),
                        decimal_lps=_plain(scaled.numerator,10),decimal_m3_s=_plain(scaled.numerator,13))


def resolve(brief:str)->dict:
    """Normalize a single explicit customer demand, retaining a reversible record.

    A pass-through record with no rewrites still requires normal downstream
    validation. Refusals never partially rewrite the input.
    """
    result=dict(version=VERSION,status='ready',original=brief,normalized=brief,rewrites=[])

    def refuse(reason,status='needs_input'):
        return dict(result,status=status,question=reason)

    if type(brief) is not str:
        return refuse('Provide the original text of the brief.')
    markers=sum(1 for _ in _ZMARK.finditer(brief))+sum(1 for _ in _EMARK.finditer(brief))
    if markers==0:
        return result
    if markers!=1:
        return refuse('Specify one constant customer demand, with one time basis.')
    normalized_text=unicodedata.normalize('NFKC',brief).casefold()
    if _RATING.search(normalized_text):
        return refuse('Pump or filter ratings cannot be used as customer demand.','unsupported')
    if _EXCLUSION.search(_UNKNOWN_CAP.sub(' ',normalized_text)):
        return refuse('This water model requires the pump, filter, storage and reserve.','unsupported')
    if _UNCLEAR.search(normalized_text) or _OLD.search(normalized_text):
        return refuse('Give one exact rate. Remove ranges, approximation, conflicting units or repeated claims.')
    hits=[(name,m) for name,pattern in [('zh_prefix',_ZH),('en_per',_EN)] for m in pattern.finditer(brief)]
    if len(hits)!=1:
        return refuse('State a positive decimal, one volume unit and one time unit for customer demand.')
    grammar,m=hits[0]
    start,end=m.span()
    left=unicodedata.normalize('NFKC',brief[:start]).casefold()
    right=unicodedata.normalize('NFKC',brief[end:]).casefold()
    customer=_ZCUSTOMER.search(left) or _ECUSTOMER.search(left)
    if not customer or _QUALIFIED_LEFT.search(left[:customer.start()]):
        return refuse('Identify this rate as customer demand, independently of pump or filter ratings.')
    if re.search(r'(?:泵|水泵|过滤器|进水口)(?:的)?需求(?:量)?\s*(?:为|是|:)?\s*$',left):
        return refuse('An equipment specification cannot replace customer demand.','unsupported')
    # Permit sentence punctuation and an explicit tank explanation after the
    # rate. Do not consume a second clause as part of a numeric token.
    if _SECOND_DEMAND.search(left[:customer.start()]) or _SECOND_DEMAND.search(right):
        return refuse('Reconcile the stated rate with the additional demand claim.')
    extra=right.lstrip().lstrip('.,;!?:').lstrip()
    next_clause=_QUALIFIED_RIGHT.match(right) or re.match(
        r'^\s+(?:from|using|with)\s+(?:an? |one |\d|the )',right)
    if (re.match(r'^\s*\.\d',right) or _RATE_SUFFIX.match(right) or not next_clause
            or re.match(r'(?:or|through|plus|minus|times|per|either)\b|[或至到+~]',extra)):
        return refuse('Separate the fixed customer rate from additional quantities or conditions.')
    if re.search(r'\b(?:and|or|to|plus|minus|through)\s*[0-9]|(?:到|至|加|或)\s*[0-9]',right):
        return refuse('Separate the customer requirement from any range or additional demand.')
    status,proof=_proof(m,grammar)
    if status!='ready':
        return refuse(proof,status)
    replacement=proof['decimal_lps']+' L/s'
    entry=dict(field='demand_lps',grammar=grammar,original=m[0],replacement=replacement,start=start,end=end,
               normalized_start=start,normalized_end=start+len(replacement),proof=proof)
    return dict(result,normalized=brief[:start]+replacement+brief[end:],rewrites=[entry])
