within ;
package CPSOriginBench "Commissioning only, no phase yield or production credit"
  model Pulse
    CPSOriginHFix.OpenDual plant;
    parameter Real arm=0 "0 sealed, 1 unlabelled and 2 labelled";
    Modelica.Fluid.Sources.MassFlowSource_T feed(redeclare package Medium=CPSWetMaterial.Medium,
      nPorts=1,T=298.15,use_m_flow_in=true,use_C_in=true);
    Real flowA,flowB;
    output Real sourceA(start=.2,fixed=true),sourceB(start=.2,fixed=true);
    output Real massLeft=plant.stock.raw.mass;
    output Real m1[2]=plant.line[1].mix1.originMass+plant.line[1].mix2.originMass;
    output Real m2[2]=plant.line[2].mix1.originMass+plant.line[2].mix2.originMass;
    output Real f1[2]=plant.line[1].stockFeed.transferredOrigin;
    output Real f2[2]=plant.line[2].stockFeed.transferredOrigin;
    output Real rawOrigins[2]=plant.stock.raw.originMass;
    output Integer instruction;
  equation
    instruction=if time<.1 then 0 elseif time<2.0 then 1 elseif time<23.3 then 2
                elseif time<60 then 3 elseif time<90.3 then 4 elseif time<105.3 then 5
                elseif time<121.6 then 6 else 7;
    plant.requestedEpoch=instruction;
    plant.commitRequest=mod(instruction,2)==1;
    for j in 1:28 loop
      plant.requested[j]=if instruction==0 then 0.0
        elseif j==1 or j==2 or j==16 or j==18 then .8
        elseif (j==3 and instruction>=2 and instruction<7) or (j==4 and instruction>=7)
           or (j==5 and instruction>=3) or (j==9 and instruction>=4 and instruction<6)
           or (j==10 and instruction>=6) or (j==11 and instruction>=5) then 1.0
        else 0.0;
    end for;
    flowA=if arm>.5 and time>=112 and time<117 then .02 else 0;
    flowB=if arm>.5 and time>=130 and time<135 then .02 else 0;
    der(sourceA)=-flowA;
    der(sourceB)=-flowB;
    feed.m_flow_in=flowA+flowB;
    feed.C_in={2e-6,if arm>1.5 and flowA>0 then 1.0 else 0.0,
                   if arm>1.5 and flowB>0 then 1.0 else 0.0};
    connect(feed.ports[1],plant.recovery);
    assert(sourceA>.05 and sourceB>.05 and plant.stock.raw.mass<=100.00001,"Supply envelope");
    annotation(experiment(StopTime=160,Interval=.1,Tolerance=1e-9));
  end Pulse;
end CPSOriginBench;
