"""Associate wet head, carrier and batch identities without using composition as control.

Consume one wet image after each 12 physics steps and the *preceding* S image.
An energized head is not evidence of delivery. Receiving geometry is a separate
witness. Keep the same package through the tail, even after the head returns
idle. The production mass ledger remains the sole owner of quantities.
"""
from dataclasses import dataclass
import math
import re


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


@dataclass(frozen=True)
class Holder:
    tag: str
    batch: int


class ReceiptRouter:
    """One simulation session. A protocol failure invalidates all subsequent data."""
    def __init__(self,join):
        require(type(join) is int and join>0,'Join tick')
        self.join=join
        self.next=join
        self.held={'A':None,'B':None}
        self.prime_seen=False
        self.prime_closed=False
        self.claimed=set()
        self.finished=set()
        self.failed=False

    def observe(self,wet_tick,prior_s_tick,bulk,station,receiver,packet):
        """Return package-only QA grants and measured routing without altering plant state.

        bulk per lane contains grant state, wet release ordinal and prime ownership.
        station contains the previous S scan item and the independent feed request.
        receiver is the uniquely observed aperture or None. Ambiguity is an error.
        """
        require(not self.failed,'Latched custody fault')
        self.failed=True
        require(type(wet_tick) is int and wet_tick==self.next and type(prior_s_tick) is int
                and prior_s_tick==(wet_tick-self.join)*60,'Discontinuous clocks')
        require(all(type(x) is dict and set(x)=={'A','B'} for x in (bulk,station,receiver,packet)),
                'Both lanes are required')
        grants={'wet_tick':wet_tick}
        requests={}
        receipts={}
        for lane in ('A','B'):
            state=bulk[lane]
            dry=station[lane]
            require(type(state) is dict and set(state)=={'state','batch','prime'} and
                    type(state['state']) is int and state['state'] in (1,2,3,4) and
                    type(state['batch']) is int and 0<=state['batch']<=2 and type(state['prime']) is bool,
                    'Malformed grant')
            require(type(dry) is dict and set(dry)=={'item','feed'} and type(dry['feed']) is bool,'Dry station image')
            item=dry['item']
            prime=state['prime']
            granted=state['state']==2
            waiting=state['state']==3
            tail=state['state']==4
            seen=receiver[lane]
            qty=packet[lane]
            require(type(qty) in (tuple,list) and len(qty)==3 and
                    all(type(x) in (int,float) and math.isfinite(x) for x in qty),'Invalid finite transfer')
            tiny=all(abs(x)<=limit for x,limit in zip(qty,(1e-9,1e-14,1e-5)))
            require(tiny or min(qty)>=0,'Reverse transfer')
            if item is not None:
                require(type(item) is str and re.fullmatch(lane+'[0-9]{3}',item) and item[1:]!='999',
                        'Invalid dry item')
            require(seen is None or type(seen) is str and
                    (re.fullmatch(lane+'[0-9]{3}',seen) or (lane=='B' and seen=='CUP_B')),'Invalid aperture')
            owner=self.held[lane]
            if prime:
                require(lane=='B' and not dry['feed'] and item is None and seen=='CUP_B' and not waiting,
                        'Ambiguous collector grant')
                if owner is None:
                    require(granted and not self.prime_seen and not any(k.startswith('B') for k in self.claimed),
                            'Collector needs a unique initial grant')
                    self.prime_seen=True
                    owner=Holder('CUP_B',state['batch'])
                require(owner.tag=='CUP_B' and state['batch']==owner.batch>0,'Collector release changed')
                if not granted:
                    self.prime_closed=True
                require(not (self.prime_closed and granted),'Repeated collector opening')
            else:
                if owner and owner.tag=='CUP_B':
                    require(not tail and tiny and not granted,'Unsettled collector release')
                    owner=None
                if dry['feed']:
                    require(item is not None and (granted or waiting),'Feed without a request identity or response')
                if granted:
                    require(dry['feed'] and item is not None and seen==item and state['batch']>0,'Unbound wet grant')
                    require(item not in self.finished,'Repeated package grant')
                    if owner is None:
                        require(item not in self.claimed,'Repeated package')
                        owner=Holder(item,state['batch'])
                        self.claimed.add(item)
                    require(owner==Holder(item,state['batch']),'Grant identity changed')
                if waiting:
                    require(dry['feed'] and owner is None and tiny,'Waiting head received material or lost its request')
                if owner:
                    if not granted:
                        self.finished.add(owner.tag)
                    if item!=owner.tag:
                        require(not granted and not tail and tiny and seen!=owner.tag,'Identity lost before quiet')
                        owner=None
                    elif tail or not tiny:
                        require(seen==owner.tag and state['batch']==owner.batch,'Unsupported package tail')
                elif tail:
                    raise ValueError('Tail without an owner')
            if not tiny:
                require(owner is not None and seen==owner.tag,'Missing recipient')
            package=granted and not prime
            grants[lane]=dict(batch=state['batch'],granted=package)
            requests[lane]=item if dry['feed'] else None
            self.held[lane]=owner
            receipts[lane]=dict(owner=owner.tag if owner else None,aperture=seen,
                                collector_grant=prime and granted,package_grant=package,waiting=waiting,
                                tail=owner is not None and not granted and not tiny,
                                unassigned_roundoff=not owner and tiny)
        self.next+=1
        self.failed=False
        return dict(wet=grants,feed=requests,receipts=receipts)
