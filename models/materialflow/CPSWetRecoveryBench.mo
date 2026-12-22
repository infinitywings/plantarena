within ;
package CPSWetRecoveryBench "Recovery on real thermal headers, instrumented stock and metered draw fixtures"
  model Bench
    parameter Real blocked=0, noHeat=0, feedPPM=1;
    CPSWetRecovery.Recovery rec(noHeat=noHeat,feedPPM=feedPPM);
    CPSProcess.ThermalCircuit hot(exposeLoads=true,redeclare package UtilityWater=CPSProcess.Water,
      reservoir(medium(h(stateSelect=StateSelect.never),T(stateSelect=StateSelect.always))),
      jackets(each medium(p(stateSelect=StateSelect.never),h(stateSelect=StateSelect.never),T(stateSelect=StateSelect.always))));
    CPSProcess.ThermalCircuit cold(exposeLoads=true,nBranches=5,reservoirMass=30,
      initialTemperature=293.15,maximumPower=3000,heatSign=-1,redeclare package UtilityWater=CPSProcess.Water,
      reservoir(medium(h(stateSelect=StateSelect.never),T(stateSelect=StateSelect.always))),
      jackets(each medium(p(stateSelect=StateSelect.never),h(stateSelect=StateSelect.never),T(stateSelect=StateSelect.always))));
    Modelica.Thermal.HeatTransfer.Sources.FixedTemperature idle[5](each T=298.15);
    output Real stockKg(start=100,fixed=true), stockMarker(start=2e-4,fixed=true,nominal=1e-4);
    output Real stockJ(start=100*rec.hRaw,fixed=true,nominal=1e7);
    output Real stockOrigin[2](each start=0,each fixed=true);
    output Real drawKg(start=0,fixed=true), drawMarker(start=0,fixed=true,nominal=1e-5);
    output Real drawJ(start=0,fixed=true,nominal=1e6);
    output Real drawOrigin[2](each start=0,each fixed=true);
    output Real draw, levelSignal(start=100,fixed=true);
    output Real hotKg=hot.waterMass,coldKg=cold.waterMass,hotE=hot.storedEnergy,coldE=cold.storedEnergy;
    output Real sourceJ=hot.sourceHeat+cold.sourceHeat;
    output Real ambientJ=hot.ambientHeat+cold.ambientHeat;
    output Real utilityWork=hot.pumpWork+cold.pumpWork;
    output Real mechanicalJ=hot.mechanicalExchange+cold.mechanicalExchange;
    output Real hotSupply=hot.reservoirTemperature, coldSupply=cold.reservoirTemperature;
    output Real hotMeter=hot.deliveredHeat[3],coldMeter=cold.deliveredHeat[3],bMeter=cold.deliveredHeat[5];
    output Real hOpening=rec.hRaw;
  equation
    hot.sourceCommand=noEvent(max(0,min(1,(349.15-hotSupply)*.25)));
    cold.sourceCommand=noEvent(max(0,min(1,(coldSupply-292.15)*.45)));
    hot.pumpCommand=.8;
    cold.pumpCommand=.8;
    hot.wettedFraction={0,0,rec.wet[1]};
    cold.wettedFraction={0,0,rec.wet[2],0,rec.wet[3]};
    hot.branchCommand={0,0,rec.valve[1]};
    cold.branchCommand={0,0,rec.valve[2],0,rec.valve[3]};
    hot.loadTemperature=fill(298.15,3);
    cold.loadTemperature=fill(298.15,5);
    for i in 1:2 loop
      connect(hot.loadPort[i],idle[i].port);
      connect(cold.loadPort[i],idle[i+2].port);
    end for;
    connect(cold.loadPort[4],idle[5].port);
    connect(hot.loadPort[3],rec.evaporation);
    connect(cold.loadPort[3],rec.condensing);
    connect(cold.loadPort[5],rec.cooling);
    der(levelSignal)=(stockKg-levelSignal)/.25;
    rec.stockMassSignal=levelSignal;
    rec.stockPressure=100000+9.81*stockKg/.15;
    draw=if blocked<.5 and ((time>=60 and time<160) or (time>=3400 and time<3500)
       or (time>=6650 and time<6750)) then .06 else 0;
    der(drawKg)=draw;
    der(drawJ)=draw*stockJ/stockKg;
    der(drawMarker)=draw*stockMarker/stockKg;
    der(drawOrigin)=draw*stockOrigin/stockKg;
    der(stockKg)=rec.accepted-draw;
    der(stockMarker)=rec.accepted*rec.outPPM*1e-6-der(drawMarker);
    der(stockJ)=rec.accepted*rec.outH-der(drawJ);
    der(stockOrigin)=rec.accepted*rec.outOrigin-der(drawOrigin);
    assert(stockKg>1 and stockKg<=100.00001,"Receiving capacity");
    annotation(experiment(StartTime=0,StopTime=7200,Interval=0.2,Tolerance=1e-9));
  end Bench;
end CPSWetRecoveryBench;
