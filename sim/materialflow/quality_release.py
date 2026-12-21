"""First-article handling at the external S1 receiving boundary.

No quality labels or composition inputs. A release ordinal is the wet PLC's
production batch counter. An external receipt is never a customer certificate.
"""
from copy import deepcopy
import re


def require(ok, reason):
    if not ok:
        raise ValueError('QA: '+reason)


def checked_config(cfg, lines):
    required={'revision','mode','recipes','assay','slot_count','scan_ticks','dwell_ticks'}
    require(set(cfg)==required and cfg['revision']==1 and cfg['assay']=='none'
            and cfg['mode']=='first_per_released_batch','unknown policy')
    require(type(cfg['slot_count']) is int and 0<=cfg['slot_count']<=4 and
            type(cfg['dwell_ticks']) is int and cfg['dwell_ticks']==6000 and cfg['scan_ticks']==30,
            'slot or clock configuration')
    require(lines['lane_heads']=={'A':[1,'A'],'B':[2,'B']},'unknown head mapping')
    for lane,(i,_) in lines['lane_heads'].items():
        program=lines['lines'][i-1]['program'].split(',')
        require(program==[cfg['recipes'][lane][0],'CIP',cfg['recipes'][lane][1]]
                and len(cfg['recipes'][lane])==2 and set(cfg['recipes'][lane])=={'R1','R2'},'recipe configuration')
    return deepcopy(cfg)


class Segregation:
    """A fixed-capacity store. This version has no path from QA hold to release."""

    def __init__(self, cfg, join, emit):
        self.cfg=deepcopy(cfg)
        self.emit=emit
        self.join=join
        self.last_wet=join-1
        self.last_tick=0
        self.lots={}
        self.last_grant={'A':None,'B':None}
        self.last_batch={'A':0,'B':0}
        self.waiting={}
        self.pending={}
        self.receipts={}
        self.slots={}
        self.count=0
        self.failed=False

    def _event(self,event,tick,uid,values):
        self.emit(dict(event=event,tick=tick,item_id=uid,**values))

    def grant(self,tick,wet,feed):
        """Consume a wet scan and the S scan that issued its request one interval earlier."""
        require(not self.failed,'latched')
        self.failed=True
        require(type(tick) is int and type(wet) is dict and set(wet)=={'wet_tick','A','B'} and
                type(wet['wet_tick']) is int and wet['wet_tick']==self.last_wet+1 and
                tick==(wet['wet_tick']-self.join+1)*60,'wet scan continuity')
        require(set(feed)=={'A','B'},'incomplete dry image')
        for lane in 'AB':
            action=wet[lane]
            require(type(action) is dict and set(action)=={'batch','granted'} and
                    type(action['batch']) is int and type(action['granted']) is bool,'public grant image')
            batch=action['batch']
            require(0<=batch<=len(self.cfg['recipes'][lane]),'unknown release ordinal')
            if not action['granted']:
                self.last_grant[lane]=None
                continue
            uid=feed[lane]
            require(type(uid) is str and re.fullmatch(lane+r'\d{3}',uid) and uid[1:]!='999','unbound fill')
            require(batch>0 and self.last_batch[lane]<=batch<=self.last_batch[lane]+1,'release gap')
            if self.last_grant[lane] is not None:
                require((uid,batch)==self.last_grant[lane],'identity or batch changed mid-dose')
                continue
            require(uid not in self.lots,'duplicate dose')
            lot=dict(lane=lane,batch=batch,first=batch>self.last_batch[lane],wet_tick=wet['wet_tick'],
                     recipe=self.cfg['recipes'][lane][batch-1])
            self.lots[uid]=dict(lot,tick=tick)
            self._event('grant',tick,uid,lot)
            self.last_grant[lane]=(uid,batch)
            self.last_batch[lane]=batch
        self.last_wet=wet['wet_tick']
        self.failed=False

    def collect(self,tick,requests,images,shipped):
        """Return authorizations for this scan, subject to physical boundary acceptance."""
        require(not self.failed,'latched')
        self.failed=True
        require(type(tick) is int and tick==self.last_tick+self.cfg['scan_ticks'],'dry scan continuity')
        require(type(shipped) is int and shipped==self.count+len(self.pending),'unconfirmed or extra removals')
        require(len({r['item_id'] for r in requests})==len({r['route'] for r in requests})==len(requests),
                'duplicate request')
        current={r['item_id'] for r in requests}
        require(set(self.waiting)<=current,'pending collection disappeared')
        for uid,res in self.pending.items():
            require(tick==res['removed_tick']+self.cfg['scan_ticks'] and uid not in current and
                    all(uid not in z.present for z in images.values()),'no physical absence confirmation')
            self.receipts[uid]=dict(res,received_tick=tick)
            self._event('received',tick,uid,{k:v for k,v in res.items() if k!='removed_tick'})
        self.pending={}
        self.count=shipped
        permissions={}
        for req in requests:
            uid=req['item_id']
            route=req['route']
            at=req['requested_tick']
            require(uid in self.lots and uid not in self.receipts,'unknown or collected body')
            require(route in ('GOOD','REJECT') and req['zone']==route+'_07','wrong terminal')
            require(type(at) is int and at<=tick and at-req['rest_start_tick']>=36000,'rest or request time')
            zone=images[req['zone']]
            require(tuple(zone.present)==(uid,) and uid in zone.fully_inside and uid in zone.stopped,
                    'lost terminal occupancy')
            if uid in self.waiting:
                require(self.waiting[uid]==req,'changed pending request')
            else:
                require(at==tick,'unobserved initial request')
            dest='REJECT' if route=='REJECT' else ('QA' if self.lots[uid]['first'] else 'OUTBOUND')
            row=dict(route=route,requested_tick=at,destination=dest,slot=None)
            if dest=='QA':
                if uid not in self.waiting:
                    self.waiting[uid]=dict(req)
                    self._event('hold_begin',tick,uid,row)
                if tick-at<self.cfg['dwell_ticks']:
                    continue
                available=next((s for s in range(1,self.cfg['slot_count']+1) if str(s) not in self.slots),None)
                if available is None:
                    continue
                row['slot']=available
                self.slots[str(available)]=uid
                del self.waiting[uid]
            self.pending[uid]=dict(row,removed_tick=tick)
            self._event('reserved',tick,uid,row)
            permissions[uid]=row
        self.last_tick=tick
        self.failed=False
        return permissions

    def summary(self):
        return deepcopy(dict(lots=self.lots,receipts=self.receipts,qa_slots=self.slots,pending=self.pending,
                             waiting=self.waiting,customer_released=[],whole_testbed_qualified=False,
                             failed=self.failed,last_dry_tick=self.last_tick,last_wet_tick=self.last_wet))
