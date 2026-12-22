"""Recognize explicit uncertainty about pipe routing without dropping specifications."""
import re
import unicodedata

from .study_fairness import check, identity

VERSION = 'plantarena.service_intake.v1'
# The entire clause must ask about routing. Never remove another number,
# a negation about equipment, or a condition on water quality or demand.
END = re.compile(r'(?P<boundary>^|[。!?;,.\n])\s*(?P<clause>[^。!?;,.\n]+?)\s*(?:[。!?;.])?\s*$')
ZH = re.compile(
    r'(?:我(?:们)?(?:还)?|目前|现在)?(?:不确定|不清楚|不知道|未知|还没确定)'
    r'(?:(?P<two>(?:2|两|二)个(?:用水点|出水口|取水点|水龙头))(?:之间|间)?的?)?'
    r'(?:管路|供水管路|管道|管线|供水管线|配管)(?:布局|连接方式|怎么接|怎么连接|如何连接|如何布置|怎么布置)')
ZH_LAYOUT = re.compile(r'(?:供水)?(?:管路|管线|管道|配管)(?:布局|连接方式)?(?:还|暂时)?(?:未知|不确定|不清楚|未定)')
EN = re.compile(
    r"(?:(?:i am|i'm|we are|we're) (?:unsure|not sure)|(?:i|we) (?:do not|don't) know) "
    r"how (?:the |these )?(?P<two>(?:2|two) (?:taps|outlets|delivery points|customers)) are "
    r"(?:connected|piped|routed)")
EN_LAYOUT = re.compile(
    r"(?:(?:the|their) )?(?:pipe routing|pipe layout|piping|piping layout|distribution layout|routing|layout) "
    r"(?:is |remains )?(?:unknown|unspecified|not known|not specified|uncertain)")


def resolve(request):
    """Return a deterministic, lossless provenance record for the legacy parser."""
    text = request.get('brief')
    check(isinstance(text, str) and 0 < len(text) <= 4096, 'Expected a brief up to 4096 characters')
    normalized = unicodedata.normalize('NFKC', text).casefold()
    match = END.search(normalized)
    result = dict(version=VERSION, original=dict(request), effective=dict(request), uncertainty=None)
    if not match:
        return result
    clause = match['clause']
    m = next((r.fullmatch(clause) for r in (ZH, ZH_LAYOUT, EN, EN_LAYOUT) if r.fullmatch(clause)), None)
    if m is None:
        return result
    prefix = normalized[:match.start('clause')].rstrip()
    check(prefix and request.get('layout') in (None,'both'),
          'Routing is explicitly uncertain. Compare both layouts or clarify the installed layout.')
    check(not re.search(r'直连|共用|干管|主管|直接供水|分开供水|独立支管|'
                        r'\b(?:direct|directly|trunk|separate pipes|shared (?:pipe|main|header)|common main)\b',
                        prefix), 'The description specifies a route and also marks it unknown.')
    taps = list(re.finditer(r'(?:2|两|二)个(?:用水点|出水口|取水点|水龙头)|'
                            r'\b(?:two|2)\s+(?:taps|outlets|customers|delivery points)\b', prefix))
    check(len(taps) == 1 and request.get('outlets', 2) == 2,
          'Confirm the two outlets before comparing layouts. 请明确两个用水点再比较管路。')
    mention = m.groupdict().get('two')
    first = taps[0]
    if mention:
        def kind(label):
            return re.sub(r'^(?:two |2 |[两二2]个)', '', label)
        check(kind(first[0]) == kind(mention), 'Confirm whether the two outlet references refer to the same points.')
    result['effective'].update(brief=prefix, alternatives=True)
    result['uncertainty'] = dict(field='layout', normalized=normalized, clause=clause,
         clause_span=list(match.span('clause')), original_outlet_span=list(first.span()),
         repeated_outlets=mention, action='compare both layouts', inferred_alternatives=not request.get('alternatives',False))
    return result


def validate(provenance, plan):
    check(type(provenance) is dict and identity(resolve(provenance['original'])) == identity(provenance)
          and identity(plan['panels'][0]['request']) == identity(provenance['effective']),
          'Changed user request, clarification or completion')
    if provenance['uncertainty']:
        specs = [cell['spec'] for cell in plan['panels'][0]['cells']]
        check(len(specs)==2 and [s['layout'] for s in specs] == ['direct','trunk']
              and all(s['outlets']==2 for s in specs)
              and dict(specs[0],layout='trunk') == specs[1], 'Missing or unmatched alternative')
    return provenance
