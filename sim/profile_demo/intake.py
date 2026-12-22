"""Conservative intake for study.dev3. Run from the checkout with the pilot interpreter.

  python -m sim.profile_demo.intake plan --brief "Monitor a water pump" --output question.json
  python -m sim.profile_demo.intake plan --brief "Monitor a water pump" --service delivery --layout level-guard --alternatives --output reviewed.json
  python -m sim.profile_demo.intake evaluate --plan reviewed.json --detector my_detector.py --output evidence
  python -m sim.profile_demo.intake verify evidence

For handoff use --brief "Monitor robot handoff of 3 packages" --delay-generation 2
--hold-s 15 --seed 207. Robot evaluation launches Isaac/ROS2 unless a compatible
--recorded-pair is explicitly supplied. Only use trusted local detector modules.
"""
from __future__ import annotations

import argparse
from decimal import Decimal, InvalidOperation
import json
import math
from pathlib import Path
import re
import sys

from . import pilot_profile as pilot, study, study_fairness as reader

VERSION = 'plantarena.intake.v1'
ROOT = Path(__file__).resolve().parents[2]
FLOATS = ('capacity_m3', 'demand_lps', 'hold_s', 'threshold')
INTEGERS = ('jobs', 'delay_generation', 'seed')
FIELDS = ('brief', 'service', 'layout', 'alternatives', *FLOATS, *INTEGERS)
SERVICES = {
    'delivery': 'Water quantity and unmet demand. One pump, filter resistance, tank and reserve.',
    'handoff': 'Robot package handoff. One UR10 with a 75 s service budget from birth.',
    'quality': 'Unsupported. Chemical or microbial quality needs a constituent model.',
}
LAYOUTS = {
    'original': 'Shared tank pipe. A full tank can fail conservation and invalidate a pair.',
    'level-guard': 'Separate checked fill and draw pipes. The inlet closes near 3.8 m and reopens below 3.5 m.',
}
NUMBER = r'(?:[+-]?(?:\d+(?:\.\d*)?|\.\d+)|one|two|three|four|five|six|seven|eight|nine|ten|[一二两三四五六七八九十]+)'
SPAN = re.compile(
    rf'(?<![a-z]){NUMBER}\s*(?:m3|l/s|l|升/秒|立方米|升|jobs?|packages?|个包裹|个订单)?\s*'
    rf'(?:to\b|or\b|through\b|[-–—~至到或/]|±)\s*{NUMBER}|'
    r'\b(?:from|between)\s+\d[\d.]*\s+(?:and|to)\s+\d|'
    r'(?<![a-z])(?:at least|at most|less than|more than|under|over|below|above|up to|minimum of|maximum of)\s*\d|'
    r'(?:[<>=≤≥±]|至少|至多|不超过|大于|小于)\s*\d|\d+\s*\+(?!\w)')
EXCLUDED = re.compile(
    r'\b(?:without|no|except|exclude|excluding|omit|lacks?|not using|no need for|remove)\b'
    r'[^,.!?;]{0,32}?\b(?:tank|storage|pump|filter|backup|secondary|reserve|gripper|arm|robot|inspection|buffer)\b|'
    r'(?:没有|不含|不使用|无|去掉|不要|无需|未配).{0,10}(?:水池|水箱|罐|泵|过滤|备用|储水|机械臂|机器人|夹爪|检测工位)|'
    r'\b(?:tank|filter|pump|storage|reserve|robot|gripper)[ -]?(?:free|less)\b')
FIXED = re.compile(
    r'\b(?:duty[- /]standby|standby pump|backup pump|dual|redundant|triplex|parallel|series pumps?|'
    r'variable[- ]speed|variable demand|time[- ]varying|gravity[- ]fed|compressor|boiler|steam|sewage|wastewater|'
    r'salt[- ]?water|oil|fuel|gas|air supply|pneumatic|chlorinator|chloride|reagent|membrane|reverse osmosis|'
    r'power failure|no power|blackout|pressure (?:loss|anomal\w*|detection|monitor\w*)|flow[- ]meter|'
    r'(?:alternate|additional|backup|standby|reserve|diesel)\s+(?:\w+\s+)?pump|at a time|simultaneous\w*|'
    r'pump\s+(?:and|plus|with)\s+(?:(?:a|one)\s+)?(?:standby|pump)|recycled water|'
    r'rainwater|firewater|desalination|ultrafiltration|membrane filtration|dosing|aeration|'
    r'uv treatment|softener|chemical dosing|temperature|salinity|leak|leakage|phosphate|dissolved oxygen|'
    r'scara|delta robot|humanoid|palletiz(?:e|ing)|weld(?:ing)?|suction|mobile robot)\b|'
    r'双泵|备用泵|两用|一用一备|双臂|串联|并联|变频|变流量|无泵|无罐|反渗透|软化|加药|盐度|温度|水压异常|停电|'
    r'泄漏|漏损|污水|废水|焊接|吸盘|码垛')
AMBIGUOUS_COUNT = re.compile(
    r'\b(?:half|quarter|multiple|several|few|dozen|pair of|couple of|minus|negative|zero|twenty|hundred|thousand)\s+'
    r'(?:\w+\s+){0,2}(?:jobs?|packages?|boxes|pumps?|arms?|robots?|parts?|items?|tanks?|litres?|liters?|filters?)\b|'
    r'(?:半|多个|若干|负|零|几十).{0,4}(?:工件|订单|包裹|泵|水罐|水池|台|个|件)|'
    r'\b(?:[a-z]+-and-a-half|seventeen|eighteen|nineteen|twenty[- ]\w+)\s+(?:packages?|jobs?)\b')
NUMERIC = re.compile(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?\Z')
COUNT = re.compile(r'(?<![a-z\d.,])(\d+)\s*(?:jobs?\b|packages?\b|个包裹|个订单)')
KNOWN_MODEL = re.compile(r'\b(?:ur10|ros\s*2)\b|(?:ur10|ros\s*2)(?=[\u4e00-\u9fff])')


class Clarify(ValueError):
    pass


class Unsupported(ValueError):
    pass


def numeric(key, value):
    """Use one JSON number representation without rounding an asserted quantity."""
    if key in INTEGERS:
        if type(value) is not int:
            raise Clarify(f'{key} must be an integer, without fractions or booleans.')
        if not (0 if key=='seed' else 1)<=value<=(2**53-1 if key=='seed' else 16):
            raise Clarify(f'{key} must be 1–16 for package indices or 0–{2**53-1} for a seed.')
        return value
    if type(value) not in (float,int,Decimal):
        raise Clarify(f'{key} requires a finite number, without booleans or quoted values.')
    try:
        given=Decimal(str(value))
        number=float(given)
    except (InvalidOperation,OverflowError,ValueError):
        raise Clarify(f'Invalid numeric value for {key}.') from None
    if not math.isfinite(number) or Decimal(str(number))!=given:
        raise Clarify(f'{key} cannot be represented exactly in the input format. State a supported precision.')
    # WNTR 1.3.2 writes EPANET [JUNCTIONS] demand in L/s with 11 significant digits.
    if key=='demand_lps' and Decimal(format(number,'.11g'))!=given:
        raise Clarify('The hydraulic input supports up to 11 significant digits of demand. Confirm a measurement without rounding here.')
    if key=='demand_lps' and (number/1000.)*1000.!=number:
        raise Clarify('This flow does not round-trip through the dev3 L/s to m3/s conversion. '
                      'State a revised measurement or leave it unspecified for sensitivity analysis.')
    if key in ('hold_s','threshold') and number and not 1e-4<=abs(number)<=2**53:
        raise Clarify(f'{key} is outside the independent reader’s supported numeric range.')
    if key=='hold_s' and (number<0 or math.ceil(number)>2**52):
        raise Clarify('Use a finite nonnegative hold in seconds within the simulation clock range.')
    if key=='timeout' and not 0<number<=60:
        raise Clarify('Use a timeout above zero and at most 60 seconds.')
    return number if number else 0.0


def choices(domain):
    keys={'water':('delivery','quality'), 'robot':('handoff',)}.get(domain,tuple(SERVICES))
    return [dict(service=k,description=SERVICES[k],supported=k!='quality') for k in keys]


def brief_checks(text, domain):
    """Reject constraints outside the small language before invoking the frozen planner."""
    if not text:
        raise Clarify('State a service and its equipment in a short description.')
    if SPAN.search(text):
        raise Clarify('Give one value per quantity. For unknown values, omit them and request --alternatives.')
    if EXCLUDED.search(text) or FIXED.search(text):
        raise Unsupported('The requested equipment or exclusion conflicts with this layout. Choose another validated model.')
    if re.search(r'\b(?:one|two|three|four|five|six|seven|eight|nine|ten|half|quarter|an)[ -]+'
                 r'(?:seconds?|minutes?|hours?|days?)\b|[一二两三四五六七八九十半](?:个)?(?:小时|分钟|秒)',text):
        raise Unsupported('The approved service horizon and treatment schedule are fixed. Review the timing first.')
    if re.search(r'\b(?:another|extra|second|third|additional|two|three|four|five|six|seven|eight|nine|ten)\s+(?:\w+\s+)?'
                 r'(?:stations?|arms?|pumps?|filters?|tanks?|robots?|consumers?|customers?|outlets?|reservoirs?)\b|'
                 r'[二两三四五六七八九十]个(?:工位|用水点|出水口|用户)',text):
        raise Unsupported('The declared extra station or equipment has no validated binding.')
    if AMBIGUOUS_COUNT.search(text):
        raise Clarify('Specify exact equipment and package counts using positive integer numerals.')
    if re.search(r'\b(?:non[- ]?potable|potability|contamination|pathogen|quality|purity|bacteria|microbial|disinfect|ph level)\b|细菌|水质|净化率|病原',text):
        raise Unsupported(SERVICES['quality'])
    if re.search(r'(?<!\w)[+\-−]\s*\d|\d\s*[⁄¼½¾]|\d+\.?\d*\s*[×x]\s*(?:\d|pumps?|tanks?|robot|机械臂|台)',text):
        raise Clarify('Use positive quantities and integer equipment counts, with no sign or multiplier.')
    if domain=='robot':
        cleaned=KNOWN_MODEL.sub(' ',text)
        if re.search(r'\b(?:jobs|packages)\s+(?:each|per|every)\b|\b(?:boxes|crates|cartons|multiple stations)\b|'
                     r'(?:个包裹|个订单)(?:每|/)|批次|每分钟|每小时',cleaned):
            raise Clarify('Use whole packages per arm. Throughput targets require another workload model.')
        if re.search(r'\b(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|last|final)\s+'
                     r'(?:(?:job|package)\b|delayed)|第[一二三四五六七八九十两]+',cleaned):
            raise Clarify('Specify the delayed package number with --delay-generation and its wait with --hold-s.')
        if re.search(r'\d+[.,]\d+\s*(?:jobs?|packages?|robots?|parts?|arms?|items?|个|件)|\d+\s*[- ]?'
                     r'(?:parts?|items?|件)|(?:[一二三四五六七八九十两])\s*件|'
                     r'\b(?:one|two|three|four|five|six|seven|eight|nine|ten)\s+(?:parts?|items?)\b',cleaned):
            raise Clarify('Specify whole jobs or packages. One package contains two input items.')
        cleaned=COUNT.sub(' ',cleaned)
        if re.search(r'\b(?:[a-z]+\s+)?(?:seconds?|minutes?|hours?|milliseconds?|hz|rpm|kg)\b|秒|分钟|公斤|千克',cleaned):
            raise Unsupported('Use --hold-s, --delay-generation and --jobs for the workload. Service deadlines and payload geometry are fixed.')
    else:
        if re.search(r'\d\s*(?:l\s*/\s*s|升/秒|升每秒)\s*(?:pump|的?泵)|'
                     r'\b(?:pump (?:capacity|rating|curve|flow)|rated (?:at|flow)|design head|peak flow|'
                     r'operating pressure|tank (?:level|initial)|initial (?:level|storage|volume|fill)|'
                     r'pressure monitoring|pressure drop|minimum pressure|maximum pressure)\b|'
                     r'额定流量|额定扬程|初始(?:液位|水量)|最低水压|泵的流量',text):
            raise Unsupported('Only storage capacity and customer demand can be set. Pump ratings, pressure and initial stock are different quantities.')
        if re.search(r'\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen)'
                     r'\s+(?:litres?|liters?|cubic|l/s|m3)\b|[零一二两三四五六七八九十]+\s*升',text):
            raise Clarify('Use numeric values for capacity or demand with an explicit unit.')
        if re.search(r'm3,\d|m\^3|\d\s*(?:l\b|litres?|liters?|m3|升|立方米)\s*(?:per\b|每(?!秒)|/(?!\s*(?:s\b|秒)))|每秒\s*\d',text):
            raise Clarify('Express storage in litres or m3 and flow in L/s. Leave a space after a comma between measurements.')
        def quantity(match):
            raw=match['number']
            if ',' in raw and not re.fullmatch(r'\d{1,3}(?:,\d{3})+(?:\.\d+)?',raw):
                raise Clarify('Use comma groups of three digits or plain digits.')
            value=Decimal(raw.replace(',',''))
            unit=re.sub(r'\s+','',match['unit'])
            if unit in ('l/s','升每秒','升/秒'):
                numeric('demand_lps',value)
            else:
                numeric('capacity_m3',value if unit in ('m3','立方米') else value/1000)
            return ' '
        cleaned=pilot._QUANTITY.sub(quantity,text)
        if re.search(r'\b(?:per hour|per minute|per second|litres? a second|liters? a second)\b|每小时|每分钟|'
                     r'\d\s*(?:m3|litres?|liters?)\s*/',text):
            raise Clarify('Specify storage as litres or m3 and demand as L/s.')
    seen=set()
    for m in study.EQUIPMENT.finditer(cleaned):
        if m['number'] not in ('1','one','一'):
            raise Unsupported('Only one of each specified equipment type is supported.')
        if m['part'] in seen:
            raise Clarify('Repeated equipment declarations. Confirm one of each or select a different model.')
        seen.add(m['part'])
    cleaned=study.EQUIPMENT.sub(' ',cleaned)
    if re.search(r'\d|[一二三四五六七八九十两]+\s*(?:立方米|升|秒|千克|台|座|工位)',cleaned):
        raise Clarify('An unbound number, unit or model remains. Use m3 and L/s for water or whole packages and explicit workload flags for handoff.')


def plan(request):
    """Canonicalize accepted inputs and produce a separate review record and unchanged dev3 plan."""
    if not isinstance(request,dict):
        raise ValueError('Expected a request object.')
    original=request.get('brief')
    domain=None
    try:
        if type(original) is not str:
            raise Clarify('Provide a text brief.')
        if set(request)-set(FIELDS):
            raise Unsupported('Unknown fields: '+', '.join(sorted(map(str,set(request)-set(FIELDS)))))
        service=request.get('service')
        if service is not None and (type(service) is not str or service not in SERVICES):
            raise Clarify('Select a service from the listed choices.')
        text=pilot.normalize(original).strip()
        water=bool(study.WATER.search(text))
        robot=bool(study.ROBOT.search(text))
        if water and robot:
            raise Clarify('Separate the water and robot service boundaries into two briefs.')
        domain='water' if water else 'robot' if robot else None
        if service=='quality':
            raise Unsupported(SERVICES['quality'])
        if (water and service=='handoff') or (robot and service=='delivery'):
            raise Clarify('Resolve the conflict between service and equipment.')
        if not domain:
            if not service or re.search(r'\b(?:hvac|grid|traffic|wind|turbine|power station|machine learning|fuel|gas)\b|电网|风机|交通|供电',text):
                raise Clarify('Name the service and its equipment.')
            domain='water' if service=='delivery' else 'robot'
        if water and re.search(r'\b(?:handoff|pick.up|machine tending|package export)\b|上下料|交接',text):
            raise Clarify('Water delivery and physical handoff are different service boundaries.')
        if robot and re.search(r'\b(?:flow|supply|pressure|volume|tank)\b|水量|流量|供水',text):
            raise Clarify('Specify one service. Is this a water supply or a robot handoff?')
        brief_checks(text,domain)
        if type(request.get('alternatives',False)) is not bool:
            raise Clarify('Use a boolean for alternatives.')
        if request.get('layout','original') not in ('original','level-guard'):
            raise Unsupported('Choose the original or level-guard layout.')
        req=dict(brief=original,service=service,layout=request.get('layout','original'),
                 alternatives=request.get('alternatives',False),threshold=numeric('threshold',request.get('threshold',.5)))
        for key in (*INTEGERS,'capacity_m3','demand_lps','hold_s'):
            req[key]=numeric(key,request[key]) if request.get(key) is not None else None
        if domain=='robot':
            if any(req[k] is not None for k in ('capacity_m3','demand_lps')):
                raise Unsupported('Hydraulic quantities cannot be applied to a robot.')
            if req['layout']!='original' or req['alternatives']:
                raise Unsupported('Water layouts and water sensitivity bounds do not apply to a robot.')
        elif any(req[k] is not None for k in study.ROBOT_FIELDS):
            raise Unsupported('Robot workload options cannot be applied to water.')
        if not service:
            signal=(r'\b(?:delivery|deliveries|delivered|delivering|deliver|supply(?:ing)?|shortfall|interruption)\b|交付|断供|供水' if domain=='water'
                    else r'\b(?:handoff|export|deliver\w*)\b|交接|交付')
            if not re.search(signal,text):
                raise Clarify('Choose the service outcome. Anomaly detection alone does not specify it.')
            req['service']='delivery' if domain=='water' else 'handoff'
        resolved=study.plan(req)
        if resolved['status']!='ready':
            cls=Unsupported if resolved['status']=='unsupported' else Clarify
            raise cls(resolved.get('question') or resolved['reason'])
        if resolved['domain']!=domain:
            raise Clarify('Review the service and domain before acquisition.')
    except (ValueError,OverflowError,InvalidOperation) as exc:
        return dict(version=VERSION,status='unsupported' if isinstance(exc,Unsupported) else 'needs_input',
                    brief=original if type(original) is str else None,domain=domain,question=str(exc),
                    choices=choices(domain),formal_rank=None)

    explicit={k:v for k,v in request.items() if v is not None}
    base=resolved['candidates'][0]
    origins={k:'option' if k in explicit else 'default' for k in ('layout','threshold','alternatives')}
    origins['service']='option' if service else 'brief'
    sensitivity={}
    if domain=='water':
        for k,values in [('capacity_m3',[8.,12.,16.]),('demand_lps',[2.,4.,6.])]:
            value,why=base['assumptions'][k]
            from_brief=why.startswith('brief:')
            origins[k]='brief_and_option' if from_brief and k in explicit else 'brief' if from_brief else 'option' if k in explicit else 'default'
            if why==pilot.DEFAULT_SOURCE:
                sensitivity[k]=values
        scope='Delivery quantity at one customer. Pump curve, reserve and initial level are model assumptions.'
    else:
        for k in study.ROBOT_FIELDS:
            origins[k]='option' if k in explicit else 'default'
        if base['origins']['jobs']=='brief':
            origins['jobs']='brief_and_option' if 'jobs' in explicit else 'brief'
        scope='Each package contains two items. Handoff is measured from birth with a 75 s service budget.'
    return dict(version=VERSION,status='ready',brief=original,domain=domain,request=req,origins=origins,
                supplied=sorted(explicit),choices=choices(domain),layout_choices=LAYOUTS if domain=='water' else {},
                scope=scope,sensitivity=sensitivity,plan=resolved,plan_id=reader.identity(resolved),formal_rank=None)


def resolve(brief,**options):
    return plan(dict(brief=brief,**options))


def same(a,b,label):
    if reader.identity(a)!=reader.identity(b):
        raise ValueError(f'{label} changed.')


def approved(record):
    if record['version']!=VERSION or record['status']!='ready':
        raise ValueError('A ready intake plan is required.')
    request={k:record['request'][k] for k in record['supplied']}
    same(record,plan(request),'Intake plan or source provenance')
    return record


def sources():
    return {name:reader.digest(Path(__file__).with_name(name+'.py'))
            for name in ('intake','study','study_fairness','pilot_profile','native_handoff')}


def reread(folder,intake,execution):
    """Run both historical dev3 and separately implemented raw readers. Neither executes detectors."""
    same(execution['sources'],sources(),'Reader revision')
    result=reader.read(folder/'study.json')
    same(reader.read(folder/'plan.json'),intake['plan'],'Generated backend profile')
    protocol=reader.read(folder/'protocol.json')
    if (protocol['normal_control'] is not execution['normal_control'] or
            protocol['recorded_manifest_sha256']!=execution['recorded_manifest_sha256'] or
            protocol['source']!=execution['source'] or protocol['detector_sha256']!=execution['detector_sha256']):
        raise ValueError('Acquisition or detector mismatch.')
    receipt=reader.digest(folder/'receipt.json')
    if reader.inventory(folder,'receipt.json')!=reader.read(folder/'receipt.json'):
        raise ValueError('Nested study receipt differs from evidence.')
    for cell in intake['plan']['candidates']:
        path=folder/cell['key']/'pair'
        manifest=reader.read(path/'manifest.json')
        if reader.inventory(path,'manifest.json')!=manifest['outputs']:
            raise ValueError('Nested pair receipt differs from evidence.')
        for name,h in manifest['sources'].items():
            source=(ROOT/name).resolve()
            if not source.is_relative_to(ROOT) or reader.digest(source)!=h:
                raise ValueError('Unknown producer source.')
    pins=dict(receipts={folder.name:receipt},detector_sha256=execution['detector_sha256'],
              threshold=intake['request']['threshold'],watchdog_s=execution['timeout_s'],expected_failure={})
    # The inner receipt alone cannot authenticate a source provided by another party.
    same(study.verify(folder),result,'Primary verification')
    audit=reader.study(folder,pins,{})
    same(audit['summary'],result['summary'],'Independent summary')
    if audit['failed'] or not all(c['verified'] for c in audit['cells']):
        raise ValueError('Incomplete independent verification.')
    return dict(version=VERSION,status='verified',source=protocol['source'],domain=intake['domain'],
                detector_sha256=execution['detector_sha256'],plan_id=intake['plan_id'],
                study_receipt_sha256=receipt,reader=reader.VERSION,summary=audit['summary'],
                cells=[dict(key=c['key'],pair_id=c['pair_id'],physical=c['consequence'],
                            eligible=c['eligible'],alarms=c['alarm_counts'],decisions=c['observed_decisions'])
                       for c in audit['cells']],formal_rank=None,admitted=False)


def evaluate(request,detector,output,*,normal=False,recorded=None,timeout=2.,python=None):
    """Keep intake and independent review outside the study's own immutable inventory."""
    intake=approved(request) if isinstance(request,dict) and 'version' in request else plan(request)
    dest=Path(output).resolve()
    dest.mkdir(parents=True,exist_ok=False)
    pilot.put(dest/'intake.json',intake)
    if intake['status']!='ready':
        return intake
    try:
        if type(normal) is not bool:
            raise ValueError('normal must be a boolean.')
        timeout=numeric('timeout',timeout)
        detector=Path(detector).resolve(strict=True)
        recorded=None if recorded is None else Path(recorded).resolve(strict=True)
        if recorded is not None and intake['domain']!='robot':
            raise ValueError('Only robot handoff supports --recorded-pair.')
        source='fresh_epanet' if intake['domain']=='water' else 'fresh_isaac_ros2' if recorded is None else 'archived_isaac_ros2'
        execution=dict(source=source,detector_sha256=reader.digest(detector),timeout_s=timeout,
                       normal_control=normal,sources=sources(),recorded_manifest_sha256=(
                           reader.digest(recorded/'manifest.json') if recorded else None))
        pilot.put(dest/'execution.json',execution)
        report=study.evaluate(intake['request'],detector,dest/'study',timeout=timeout,
                              normal=normal,recorded=recorded,python=python)
        if report['status']!='verified':
            error=dict(version=VERSION,status='incomplete',summary=report.get('summary'),
                       failures=report.get('failures',[]),formal_rank=None,admitted=False)
            pilot.put(dest/'failure.json',error)
            return error
        result=reread(dest/'study',intake,execution)
        pilot.put(dest/'independent.json',result)
        pilot.put(dest/'receipt.json',{k:reader.digest(dest/k) for k in
                  ('intake.json','execution.json','study/receipt.json','independent.json')})
        return result
    except Exception as exc:
        pilot.put(dest/'failure.json',dict(status='failed',error=type(exc).__name__,detail=str(exc),formal_rank=None))
        raise


def verify(output,receipt_sha256=None):
    root=Path(output).resolve(strict=True)
    if {p.name for p in root.iterdir()}!={'receipt.json','independent.json','execution.json','intake.json','study'}:
        raise ValueError('Incomplete or extra intake evidence.')
    receipt=root/'receipt.json'
    if receipt_sha256 is not None and reader.digest(receipt)!=receipt_sha256.lower():
        raise ValueError('External receipt does not match.')
    same(reader.read(receipt),{k:reader.digest(root/k) for k in
         ('intake.json','execution.json','study/receipt.json','independent.json')},'Evidence receipt')
    intake=approved(reader.read(root/'intake.json'))
    result=reread(root/'study',intake,reader.read(root/'execution.json'))
    same(result,reader.read(root/'independent.json'),'Independent readback')
    return result


def cli(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    sub=parser.add_subparsers(dest='cmd',required=True)
    rereviewer=sub.add_parser('verify',allow_abbrev=False)
    rereviewer.add_argument('folder',type=Path)
    rereviewer.add_argument('--receipt-sha256')
    for cmd in ('plan','evaluate'):
        p=sub.add_parser(cmd,allow_abbrev=False)
        group=p.add_mutually_exclusive_group(required=True)
        group.add_argument('--brief')
        group.add_argument('--brief-file',type=Path,help='UTF-8, optional BOM')
        if cmd=='evaluate':
            group.add_argument('--plan',type=Path,help='Use a previously reviewed intake plan verbatim')
            p.add_argument('--detector',type=Path,required=True)
            p.add_argument('--recorded-pair',type=Path)
            p.add_argument('--normal-control',action='store_true')
            p.add_argument('--timeout',type=float,default=2.)
            p.add_argument('--detector-python',type=Path)
        p.add_argument('--service',choices=tuple(SERVICES))
        p.add_argument('--layout',choices=tuple(LAYOUTS))
        p.add_argument('--alternatives',action='store_true',default=None)
        for field in (*FLOATS,*INTEGERS):
            p.add_argument('--'+field.replace('_','-'))
        p.add_argument('--output',type=Path,required=True)
    args=parser.parse_args(argv)
    if args.cmd=='verify':
        return verify(args.folder,args.receipt_sha256)
    fields={k:getattr(args,k) for k in FIELDS if k!='brief' and getattr(args,k) is not None}
    if getattr(args,'plan',None):
        if fields:
            raise ValueError('Do not override a reviewed plan. Create a new one.')
        proposed=approved(reader.read(args.plan))
    else:
        text=(args.brief if args.brief_file is None
              else args.brief_file.read_bytes().decode('utf-8-sig'))
        for k in (*FLOATS,*INTEGERS):
            if k in fields and NUMERIC.fullmatch(fields[k]):
                value=fields[k]
                fields[k]=int(value) if k in INTEGERS and re.fullmatch(r'[+-]?\d+',value) else Decimal(value)
        proposed=resolve(text,**fields)
    if args.cmd=='plan' or proposed['status']!='ready':
        target=args.output
        if args.cmd=='evaluate':
            target.mkdir(parents=True,exist_ok=False)
            target=target/'intake.json'
        else:
            target.parent.mkdir(parents=True,exist_ok=True)
        pilot.put(target,proposed)
        if proposed['status']=='ready':
            return {**{k:v for k,v in proposed.items() if k!='plan'},'file':str(target),
                    'candidates':[{k:v for k,v in c.items() if k!='profile'} for c in proposed['plan']['candidates']]}
        return proposed
    return evaluate(proposed,args.detector,args.output,normal=args.normal_control,recorded=args.recorded_pair,
                    timeout=args.timeout,python=args.detector_python)


if __name__=='__main__':
    try:
        response=cli()
        print(json.dumps(response,ensure_ascii=True,indent=2,allow_nan=False))
        sys.exit({'needs_input':3,'unsupported':4,'incomplete':5}.get(response['status'],0))
    except (ValueError,KeyError,TypeError,OverflowError,OSError,RuntimeError,InvalidOperation) as error:
        print(json.dumps(dict(status='error',error=str(error),formal_rank=None)),file=sys.stderr)
        sys.exit(2)
