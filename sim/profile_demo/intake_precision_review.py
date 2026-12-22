"""Read exact decimal quantities directly from the saved hydraulic inputs.

This reader uses rationals for the scale conversion. It does not invoke the
planner, simulator or detector and does not use the metric tolerance for demand.
"""
import csv
from decimal import Decimal
from fractions import Fraction
import json
import re
import unicodedata

from .study_fairness import check, unique_object


def json_numbers(path):
    def reject(value):
        raise ValueError('Nonfinite JSON scalar '+value)
    return json.loads(path.read_bytes(), parse_float=Decimal, object_pairs_hook=unique_object,
                      parse_constant=reject)


def measured(value):
    check(type(value) is str and len(value)<=64 and re.fullmatch(r'[0-9]+(?:\.[0-9]+)?',value),
          'Expected a nonnegative plain decimal')
    return Fraction(value)


def exact_json(value, expected):
    check(type(value) is Decimal and value.is_finite() and Decimal('.002')<=value<=Decimal('.006')
          and Fraction(value)==expected,'Demand differs from the approved decimal')


def profile_demand(profile, expected):
    customers=[c for c in profile['objects']['testbed']['components'] if c['id']=='customer']
    check(len(customers)==1,'Expected one customer')
    item=customers[0]['parameters']['demand']
    check(item['unit']=='m3/s','Incorrect customer demand unit')
    exact_json(item['value'],expected)


def source(record):
    """Recover the declared rate from each original token without the planner's scale table."""
    text=unicodedata.normalize('NFKC',record['brief']).casefold()
    values=[]
    for mention in record['flow_mentions']:
        check(mention in text,'Missing rate in source')
        token=''.join(mention.split()).replace('每','/').replace('立方米','m3').replace('升','l')
        token=token.replace('小时','h').replace('分钟','min').replace('分','min').replace('秒','s')
        numerator,unit=token.split('/')
        multiplier={'s':3600,'min':60,'h':1}[unit]
        if numerator.endswith('m3'):
            litres=measured(numerator[:-2])*1000
        else:
            check(numerator.endswith('l'),'Unsupported flow dimension')
            litres=measured(numerator[:-1])
        values.append(litres*multiplier/3600)
    if 'demand_lps' in record['request']:
        values.append(Fraction(Decimal(str(record['request']['demand_lps']))))
    check(bool(values)==(record['origins']['demand_lps']!='default'),'Changed demand provenance')
    for cell in record['candidates']:
        lps=measured(cell['flow']['lps'])
        si=measured(cell['flow']['m3_s'])
        check(2<=lps<=6 and si*1000==lps and all(value==lps for value in values),
              'Source and executable rate differ')
        if not values:
            check(lps==cell['variation'].get('demand_lps',4),'Wrong default or sensitivity setting')


def plan_demands(path,record):
    source(record)
    raw=json_numbers(path)
    for a,b in zip(raw['candidates'],record['candidates'],strict=True):
        q=measured(b['flow']['lps'])
        profile_demand(a['profile'],q/1000)
        value=a['assumptions']['demand_lps'][0]
        check(type(value) is Decimal and 2<=value<=6 and Fraction(value)==q,'Changed flow assumption')
    if 'demand_lps' in raw['request']:
        option=raw['request']['demand_lps']
        check(type(option) is Decimal and 2<=option<=6 and
              Fraction(option)==measured(record['candidates'][0]['flow']['lps']),'Changed flow option')


def native_demand(path, expected):
    """Check the literal junction token in the file consumed by EPANET."""
    sections={}
    group=None
    for line in path.read_text(encoding='ascii').splitlines():
        data=line.split(';',1)[0].strip().upper()
        if not data:
            continue
        if data.startswith('['):
            check(data.endswith(']') and data not in sections,'Duplicate or broken INP section')
            group=sections[data]=[]
        else:
            check(group is not None,'INP fields outside a section')
            group.append(data.split())
    opts=sections['[OPTIONS]']
    check([r for r in opts if r[0]=='UNITS']==[['UNITS','LPS']],'Expected LPS')
    check([r for r in opts if r[:2]==['DEMAND','MULTIPLIER']]==[['DEMAND','MULTIPLIER','1']],
          'Changed global demand multiplier')
    check(sections['[DEMANDS]']==sections['[PATTERNS]']==[],'Additional demands or patterns')
    rows=sections['[JUNCTIONS]']
    check(len([r for r in rows if r[0]=='CUSTOMER'])==1,'Customer junction count')
    for row in rows:
        check(len(row)==3 and measured(row[2])==(expected if row[0]=='CUSTOMER' else 0),
              'Native junction demand changed')


def boundary(path, expected):
    with path.open(encoding='ascii',newline='') as f:
        rows=csv.DictReader(f)
        check(rows.fieldnames is not None and len(set(rows.fieldnames))==len(rows.fieldnames),
              'Duplicate or missing fields')
        clock='tick' if 'tick' in rows.fieldnames else 't_s'
        for t,row in zip(range(3600),rows,strict=True):
            check(None not in row and row[clock]==str(t) and measured(row['demand_m3_s'])==expected,
                  'Boundary demand or timestamp changed')


def inspect(folder,cell):
    """Bind the profile, 7,200 release rows and 3,600 judge intervals to one flow."""
    request=cell['flow']
    lps=measured(request['lps'])
    si=measured(request['m3_s'])
    check(2<=lps<=6 and si*1000==lps,'Unverified decimal conversion')
    pair=folder/'pair'
    for path in [folder/'profile.json',pair/'approved-profile.json',pair/'profile.json']:
        profile_demand(json_numbers(path),si)
    for arm in ('reference','case'):
        native_demand(pair/arm/'hydraulic.inp',lps)
        boundary(pair/arm/'boundary.csv',si)
    ctx=json_numbers(pair/'judge-input.json')
    for t,row in zip(range(3600),ctx['flows'],strict=True):
        check(len(row)==5 and all(type(x) is int for x in row[:2]) and row[:2]==[t,t+1],
              'Judge demand clock')
        exact_json(row[2],si)
    return dict(**request,native_inputs=2,boundary_rows=7200,judge_rows=3600)
