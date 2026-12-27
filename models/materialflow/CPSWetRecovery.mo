within ;
package CPSWetRecovery "Finite two-cycle dilute rework recovery, prepared vacuum"
  model MixedLine
    "Constant liquid holdup including discharge cavity, no free loss of heel"
    parameter Real hold=0.010;
    input Real flowRate, hIn, xIn, oIn[2];
    output Real h(start=104920, fixed=true, nominal=1e5);
    output Real x(start=0, fixed=true, nominal=1e-6);
    output Real origin[2](each start=0, each fixed=true);
  equation
    hold*der(h)=flowRate*(hIn-h);
    hold*der(x)=flowRate*(xIn-x);
    hold*der(origin)=flowRate*(oIn-origin);
  end MixedLine;

  model Recovery
    "Steam-only C301 link. Liquid is extracted by separate nonreturn metering pumps."
    package Water=Modelica.Media.Water.StandardWater;
    inner Modelica.Fluid.System system(p_ambient=100000,T_ambient=298.15,
      m_flow_small=1e-7,energyDynamics=Modelica.Fluid.Types.Dynamics.FixedInitial,
      massDynamics=Modelica.Fluid.Types.Dynamics.FixedInitial);
    parameter Real noHeat=0;
    parameter Real feedPPM=1;
    parameter Real hRaw=Water.specificEnthalpy(Water.setState_pT(100000,298.15));
    parameter Real hotTarget=20000;
    parameter Real stockLimit=99.80;
    parameter Real scan=0.2;
    parameter Real head=150000 "Metering pump pressure capability, Pa";
    Modelica.Thermal.HeatTransfer.Interfaces.HeatPort_a evaporation, condensing, cooling;
    input Real stockMassSignal, stockPressure;
    output Real valve[3], wet[3];
    Modelica.Fluid.Examples.DrumBoiler.BaseClasses.EquilibriumDrumBoiler evap(
        redeclare package Medium=Water,m_D=2,cp_D=500,V_t=.005,p_start=20000,V_l_start=.001,
        p(stateSelect=StateSelect.always),V_l(stateSelect=StateSelect.always));
    Modelica.Fluid.Examples.DrumBoiler.BaseClasses.EquilibriumDrumBoiler cond(
        redeclare package Medium=Water,m_D=2,cp_D=500,V_t=.01,p_start=15000,V_l_start=.001,
        p(stateSelect=StateSelect.always),V_l(stateSelect=StateSelect.always));
    Modelica.Fluid.Valves.ValveCompressible steamValve(redeclare package Medium=Water,
        m_flow_nominal=.001,dp_nominal=5000,p_nominal=20000,
        rho_nominal=Water.dewDensity(Water.setSat_p(20000)),
        checkValve=true,allowFlowReversal=false);
    Modelica.Fluid.Sources.MassFlowSource_h liquidPort(redeclare package Medium=Water,
        nPorts=1,use_m_flow_in=true,h=hRaw);
    Modelica.Fluid.Sources.MassFlowSource_h condPort(redeclare package Medium=Water,
        nPorts=1,use_m_flow_in=true,h=hRaw);
    CPSProcess.Actuator vaporDrive(tau=0.35,rate=2);
    CPSProcess.Actuator feedDrive(tau=0.25,rate=3);
    CPSProcess.Actuator drainDrive(tau=0.25,rate=3);
    CPSProcess.Actuator purgeDrive(tau=0.25,rate=3);
    CPSProcess.Actuator transferDrive(tau=0.20,rate=4);
    MixedLine productLine, returnLine;
    output Real evapP=evap.p, condP=cond.p, evapT=evap.T, condT=cond.T;
    output Real evapVol=evap.V_l, condVol=cond.V_l;
    output Real evapKg=evap.rho_l*evap.V_l, condKg=cond.rho_l*cond.V_l;
    output Real evapTotal=evap.m-evap.m_D, condTotal=cond.m-cond.m_D;
    output Real evapJ=evap.U-evap.m_D*evap.cp_D*273.15, condJ=cond.U-cond.m_D*cond.cp_D*273.15;
    output Real evMarker(start=0,fixed=true,nominal=1e-6);
    output Real evPPM=1e6*evMarker/evapKg;
    output Real rawKg(start=8,fixed=true), rawMarker(start=8e-6,fixed=false,nominal=1e-6);
    output Real bKg(start=.025,fixed=true), bMarker(start=0,fixed=true,nominal=1e-6);
    output Real bJ(start=0.025*hRaw,fixed=true,nominal=1e5);
    output Real bH=bJ/bKg, bPPM=1e6*bMarker/bKg;
    output Real bT=Water.temperature(Water.setState_ph(100000,bH));
    output Real bOrigin[2](each start=0,each fixed=true);
    output Real pumped[2](each start=0,each fixed=true);
    output Real condensateKg(start=0,fixed=true), condensateJ(start=0,fixed=true,nominal=1e5);
    output Real rejectKg(start=0,fixed=true), rejectJ(start=0,fixed=true,nominal=1e5);
    output Real rejectT(start=0,fixed=true,nominal=1e-6), rejectOrigin[2](each start=0,each fixed=true);
    output Real acceptedKg(start=0,fixed=true), acceptedJ(start=0,fixed=true,nominal=1e5);
    output Real acceptedT(start=0,fixed=true,nominal=1e-6), acceptedOrigin[2](each start=0,each fixed=true);
    output Real shaftJ(start=0,fixed=true,nominal=1e3), hotJ(start=0,fixed=true,nominal=1e6);
    output Real coldJ(start=0,fixed=true,nominal=1e6), bColdJ(start=0,fixed=true,nominal=1e5);
    output Real vaporKg(start=0,fixed=true), evaporatedJ(start=0,fixed=true,nominal=1e6);
    output Real outH=returnLine.h, outPPM=1e6*returnLine.x;
    output Real outT=Water.temperature(Water.setState_ph(100000,outH));
    output Real lineOrigin[2]=productLine.hold*productLine.origin + returnLine.hold*returnLine.origin;
    output Real lineMarker=productLine.hold*productLine.x + returnLine.hold*returnLine.x;
    output Real lineJ=productLine.hold*productLine.h + returnLine.hold*returnLine.h;
    output Real outOrigin[2]=returnLine.origin;
    output Real feed, product, purge, transfer, accepted, rejected, pumpSpecific[3];
    output Real mEv(start=1,fixed=true),mCond(start=1,fixed=true),mB(start=.025,fixed=true);
    output Real analyzer(start=0,fixed=true), bAnalyzer(start=0,fixed=true), pipeAnalyzer(start=0,fixed=true);
    output Real mBT(start=298.15,fixed=true),mOutletT(start=298.15,fixed=true);
    output Real mP(start=20000,fixed=true,nominal=20000);
    output Integer state(start=0,fixed=true) "0 standby 1 fill 2 concentrate 3 settle 4 pump 5 cool 6 transfer 7 drain tail 8 completed 9 held";
    output Integer lot(start=1,fixed=true);
    output Boolean divert(start=true,fixed=true);
    output Boolean trip(start=false,fixed=true);
    output Integer scanNumber(start=-1,fixed=true);
    output Integer entered(start=0,fixed=true);
    output Boolean extracting(start=false,fixed=true);
    output Real measuredCond(start=1,fixed=true);
    discrete Real since(start=0,fixed=true), steamDemand(start=0,fixed=true), integral(start=0,fixed=true);
    Real liquidH, steamPower, admittedPressure;
    Boolean headroom, safeSource;
    Real noFlowBand=1e-6;
  initial equation
    rawMarker=8*feedPPM*1e-6;
  equation
    connect(evap.heatPort,evaporation);
    connect(cond.heatPort,condensing);
    connect(evap.port_b,steamValve.port_a);
    connect(steamValve.port_b,cond.port_b);
    connect(liquidPort.ports[1],evap.port_a);
    connect(condPort.ports[1],cond.port_a);
    cooling.T=bT;
    der(hotJ)=evaporation.Q_flow;
    der(coldJ)=condensing.Q_flow;
    der(bColdJ)=cooling.Q_flow;
    der(vaporKg)=steamValve.port_a.m_flow;
    steamPower=steamValve.port_a.m_flow*actualStream(steamValve.port_a.h_outflow);
    der(evaporatedJ)=steamPower;
    vaporDrive.command=if trip then 1 else steamDemand;
    steamValve.opening=vaporDrive.position;
    valve={if state==2 and not trip and noHeat<.5 then 1 else 0,
           if (state>=2 and state<=5) or trip then 1 else 0,
           if state==4 or state==5 then 1 else 0};
    wet={1,1,noEvent(min(1,bKg/0.5))};
    headroom=stockMassSignal<stockLimit;
    safeSource=rawKg>.2;
    feedDrive.command=if state==1 and not trip and safeSource then 1 else 0;
    drainDrive.command=if state==4 and not trip and mB<3.7 then 1 else 0;
    purgeDrive.command=if extracting and condensateKg<4.8 and not trip then 1 else 0;
    transferDrive.command=if state==6 and headroom and not trip then 1 else 0;
    // A throttled gravity/vacuum feed and three swept-volume pumps with seated valves.
    feed=if feedDrive.position>noFlowBand then .045*feedDrive.position*
        sqrt(noEvent(max(0,(100000+9.81*rawKg/.035-evapP)/85000))) else 0;
    product=if drainDrive.position>noFlowBand and (100000-evapP)<head then .022*drainDrive.position else 0;
    purge=if purgeDrive.position>noFlowBand and (100000-condP)<head then .008*purgeDrive.position else 0;
    admittedPressure=noEvent(max(100000,stockPressure));
    transfer=if transferDrive.position>noFlowBand and (admittedPressure-100000)<head then .012*transferDrive.position else 0;
    pumpSpecific={noEvent(max(0,100000-evapP))/(.65*evap.rho_l),
                  noEvent(max(0,100000-condP))/(.65*cond.rho_l),
                  (admittedPressure-100000)/(.65*997)};
    der(shaftJ)=product*pumpSpecific[1]+purge*pumpSpecific[2]+transfer*pumpSpecific[3];
    liquidPort.m_flow_in=feed-product;
    condPort.m_flow_in=-purge;
    liquidH=evap.h_l;
    der(rawKg)=-feed;
    der(rawMarker)=-feed*rawMarker/rawKg;
    der(evMarker)=feed*rawMarker/rawKg-product*evMarker/evapKg;
    der(condensateKg)=purge;
    der(condensateJ)=purge*(cond.h_l+pumpSpecific[2]);
    productLine.flowRate=product;
    productLine.hIn=liquidH+pumpSpecific[1];
    productLine.xIn=evMarker/evapKg;
    productLine.oIn=if lot==1 then {1.0,0.0} else {0.0,1.0};
    der(pumped)=product*productLine.oIn;
    der(bKg)=product-transfer;
    der(bMarker)=product*productLine.x-transfer*bMarker/bKg;
    der(bJ)=product*productLine.h-transfer*bH+cooling.Q_flow;
    der(bOrigin)=product*productLine.origin-transfer*bOrigin/bKg;
    returnLine.flowRate=transfer;
    returnLine.hIn=bH+pumpSpecific[3];
    returnLine.xIn=bMarker/bKg;
    returnLine.oIn=bOrigin/bKg;
    accepted=if not divert and headroom and not trip then transfer else 0;
    rejected=transfer-accepted;
    der(acceptedKg)=accepted;
    der(acceptedJ)=accepted*outH;
    der(acceptedT)=accepted*returnLine.x;
    der(acceptedOrigin)=accepted*returnLine.origin;
    der(rejectKg)=rejected;
    der(rejectJ)=rejected*outH;
    der(rejectT)=rejected*returnLine.x;
    der(rejectOrigin)=rejected*returnLine.origin;
    // First-order measurement states. The transfer logic has no access to lot tags.
    der(mEv)=(evapKg-mEv)/.15;
    der(mCond)=(condKg-mCond)/.25;
    der(mB)=(bKg-mB)/.15;
    der(mP)=(evapP-mP)/.2;
    der(analyzer)=(evPPM-analyzer)/.5;
    der(bAnalyzer)=(bPPM-bAnalyzer)/.5;
    der(pipeAnalyzer)=(outPPM-pipeAnalyzer)/.25;
    der(mBT)=(bT-mBT)/.5;
    der(mOutletT)=(outT-mOutletT)/.3;
    assert(evapVol>1e-5 and evapVol<.00499 and condVol>1e-5 and condVol<.00999,"Vacuum vessel volume");
    assert(evapP>700 and condP>700 and evapP<50000 and condP<50000,"Vacuum pressure envelope");
    assert(rawKg>.1 and bKg>.005 and bKg<4 and condensateKg<5 and rejectKg<4,"Receiver or feed inventory");
    assert(not (feed>0 and product>0),"Conflicting liquid commands");
  algorithm
    when sample(0,scan) then
      scanNumber:=pre(scanNumber)+1;
      entered:=pre(entered);
      measuredCond:=mCond;
      extracting:=if pre(extracting) then measuredCond>1.02 else measuredCond>=1.16;
      state:=pre(state);
      lot:=pre(lot);
      since:=pre(since);
      trip:=pre(trip) or mP>=40000 or mEv<=.2 or mCond<.3 or mB>3.8;
      if trip then
        state:=9;
      elseif pre(state)==0 and scanNumber>=1000 then
        state:=1;
      elseif pre(state)==1 and mEv>=3.0 then
        state:=2;
      elseif pre(state)==2 and analyzer>=(if pre(lot)==1 then 2.085 else 2.015) then
        state:=3;
      elseif pre(state)==3 and scanNumber-pre(entered)>=25 then
        state:=4;
      elseif pre(state)==4 and mEv<=.35 then
        state:=5;
      elseif pre(state)==5 and scanNumber-pre(entered)>=40 and mBT<=306.15 and
            bAnalyzer>=1.96 and bAnalyzer<=2.08 and headroom then
        state:=6;
      elseif pre(state)==6 and mB<=.055 then
        state:=7;
      elseif pre(state)==7 and scanNumber-pre(entered)>=30 then
        if pre(lot)==1 then
          lot:=2;
          state:=1;
        else
          state:=8;
        end if;
      end if;
      if state<>pre(state) then
        entered:=scanNumber;
        since:=scanNumber*scan;
      end if;
      if state==2 and not trip then
        integral:=max(0,min(1,pre(integral)+scan*1e-6*(mP-hotTarget)));
        steamDemand:=max(0,min(1,integral+.0002*(mP-hotTarget)));
      else
        integral:=0;
        steamDemand:=0;
      end if;
      divert:=not (state==6 and not trip and headroom and pipeAnalyzer>=1.96 and pipeAnalyzer<=2.08
                   and mOutletT<=308.15 and bAnalyzer>=1.96 and bAnalyzer<=2.08 and mBT<=308.15);
    end when;
  end Recovery;
end CPSWetRecovery;
