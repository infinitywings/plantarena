within ;
package CPSRecoveredPlant
  "Continuous S102 return with independent chemical and recovery provenance"
  model Coupled
    package StockMedium=CPSWetMaterial.Medium;
    CPSOriginHFix.RecoveryDual wet;
    CPSWetRecovery.Recovery rec;
    Modelica.Fluid.Sources.MassFlowSource_h pumpOutlet(
      redeclare package Medium=StockMedium,nPorts=1,use_m_flow_in=true,use_C_in=true,use_h_in=true);
    input Real requested[28](each start=0);
    input Real requestedEpoch(start=0);
    input Boolean commitRequest(start=false);
    output Real applied[28]=wet.applied;
    output Real consumedEpoch=wet.consumedEpoch,consumedAt=wet.consumedAt;
    output Real rejectedCommits=wet.rejectedCommits;
    output Real measuredStockKg(start=100,fixed=true);
    output Real junctionKg=wet.admittedMass-rec.acceptedKg;
    output Real junctionJ=wet.admittedEnthalpy-rec.acceptedJ;
    output Real junctionT=wet.admittedTracer-rec.acceptedT;
    output Real junctionOrigin[2]=wet.admittedOrigin-rec.acceptedOrigin;
    output Real stockInletT=StockMedium.temperature(StockMedium.setState_phX(wet.recovery.p,rec.outH));
    output Real equivalentT=Modelica.Media.Water.StandardWater.temperature(
      Modelica.Media.Water.StandardWater.setState_ph(wet.recovery.p,rec.outH));
    output Real bridgeTemperatureError=stockInletT-equivalentT;
    output Real netOrigin[2]=rec.lineOrigin+rec.bOrigin+rec.rejectOrigin+
        wet.storedOrigin+wet.exportedOrigin-rec.pumped;
  equation
    wet.requested=requested;
    wet.requestedEpoch=requestedEpoch;
    wet.commitRequest=commitRequest;
    // This pump boundary has no independent feed. It returns only the measured accepted stream.
    der(measuredStockKg)=(wet.stock.raw.mass-measuredStockKg)/0.25;
    rec.stockMassSignal=measuredStockKg;
    rec.stockPressure=wet.recovery.p;
    pumpOutlet.m_flow_in=rec.accepted;
    pumpOutlet.h_in=rec.outH;
    pumpOutlet.C_in={1e-6*rec.outPPM,rec.outOrigin[1],rec.outOrigin[2]};
    connect(pumpOutlet.ports[1],wet.recovery);
    connect(wet.evaporatorHeat,rec.evaporation);
    connect(wet.condenserHeat,rec.condensing);
    connect(wet.receiverHeat,rec.cooling);
    wet.recoveryValve=rec.valve;
    wet.recoveryWet=rec.wet;
    assert(wet.stock.raw.mass<=100.00001,"Stock tank admission exceeded");
    assert(wet.reverseMass<=1e-8,"Recovery branch backflow");
    assert(rec.accepted<=1e-10 or abs(bridgeTemperatureError)<=.05,
      "IF97 and linear water disagree at stock receipt");
    annotation(experiment(Tolerance=1e-9));
  end Coupled;
end CPSRecoveredPlant;
