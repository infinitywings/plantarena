# Reusing wet-line and phase evidence for G1 and G4

22 December 2026 · Read-only review of existing acquisitions · Both gates remain open

**Keep the dual H-fix wet plant as the production baseline.** Reuse the old equilibrium vessels and reference checks in a separate recovery component. First prove that recovered marker can travel through an actual later charge into a package. A longer run on the current assembly cannot answer that question. It has no return into the stock tank.

The [whole-testbed contract](../GOAL_TESTBED_CLOSED_LOOP_V1_EN.md) requires a continuous material and energy chain, repeated phase operation and two complete cycles per production line. The [G0 freeze, sections 4 and 6](../scenarios/G0_DESIGN_FREEZE_20261203_EN.md) deliberately excludes concentration from the original S1 and S2 claims.

## Which physical models are reusable?

| Evidence | Retain | Boundary to rebuild or qualify |
|---|---|---|
| [H-fix](../../models/materialflow/CPSWetHFix.mo) over [SLM-2b](../../models/materialflow/CPSWetThermalSLM.mo) and [wet thermal lines](../../models/materialflow/CPSWetThermal.mo) | Finite water and stock, two metered branches apiece, two-zone mixing, thermal reactors, buffer, receiver, four physical heads. The [eight H-fix checks](../scenarios/WET_HFIX_REQUALIFY_20261130_EN.md) include low/high switches, isolated recirculation, wet recipes and filling. | The [supply model](../../models/materialflow/CPSWetProduction.mo) uses both raw-tank ports for pump suction and bypass return. Neither tank has a refill port. Add measured B302 inflow with inventory, pressure and reverse-flow checks. |
| [CPSProcess.VacuumConcentration](../../models/processnet/CPSProcess.mo) and [phase controller](../../sim/processnet/concentration.py) | Prepared vacuum, 5 L evaporator and 10 L condenser, pressure-driven steam valve and liquid discharge, shared indirect heat, pump work and saturation checks. [Qualification](../../configs/scenarios/concentration_qualification_v1.json) and [independent reader](../../setup/audit_concentration.py) give regression fixtures. | Feed came from water branch 3. Product left through a 100 kPa boundary and a zero-volume pump. Condenser liquid accumulated behind a zero-flow boundary. The state machine stops at COMPLETE. No RW103 feed marker, B302, S102 receipt, condensate extraction or repeat. |
| [Four-branch factory](../../sim/processnet/factory.py) and [recovery results](../scenarios/MODELICA_FACTORY_RESULTS.md) | Finite day tank, indirect branch-4 heating, retained failed washes, drain-before-retry, explicit completion and backpressure checks. Two blocked washes timed out at 4,996 and 5,896 s. | Different process inventory, film and cleaning model. These are comparison cases for a new controller. They carry no H-fix cleaning, native robot or second phase-cycle credit. |

All 15 Modelica sources in the S1 campaign build matched the checkout byte for byte. The older phase build used `CPSProcess.ConcentratingNetwork` with file digest `b1c610b4…`. The four-branch recovery build and S1 both contain `CPSProcess.mo` digest `f1fabee3…`. The two definitions from `VacuumConcentration` through `ConcentratingNetwork` agree after newline normalization. Their surrounding circuits and instantiated top levels differ. The historical FMU and all 34 frozen input hashes were checked separately.

## The tracer discrepancy changes the design

In the active 4,800 s phase record, filling started at 400 s and the single discharge finished at 2,803.8 s. The vessel started with **3.000 mg of marker**. Its balance equation only subtracts product marker. The controller tests the true liquid fraction directly.

| Recorded quantity | Amount |
|---|---:|
| Water delivered through branch 3 | 2.226170 kg |
| Product exported and marker exported | 1.157142 kg and 2.315613 mg |
| Evaporator liquid and marker remaining | 0.341945 kg and 0.684387 mg |
| Steam transferred and condenser liquid gain | 1.710059 kg and 1.710465 kg |
| Net hot and cold transfers to the phase unit | +4.379129 MJ and −4.179642 MJ |

The final phase mass residual was −1.43 mg and the energy residual −3.03 J including 138.01 J pump work. The original audit recorded a 62.2 s delay in B heating, an 18.30 K peak cold-resource difference, and a 24.26 kPa condenser pressure difference in the cooling-loss comparison. Refinement from 100 to 50 ms changed product mass by 0.102 g. These results apply to the old network.

For the same measured feed mass, **1 ppm rework would carry only 2.226170 mg**, 0.089443 mg less than the old export alone. That accounting example does not predict the new yield. Freeze opening marker, incoming mass and composition, retained heel and outgoing marker independently. A fresh 3 mg injection every cycle would fabricate stock.

## Actual S1 stocks and timing

The [original mixed 56-order verdict](../evidence/plantarena-v1-20261221/campaign_verdict.json) remains negative. Offline extraction covered 119,015 wet endpoints and 388 recorded columns. Native seconds include conditioning before dry operation starts.

| Native time | Raw water W101, kg | Raw stock S102, kg | Receiver A / B, kg | Waste A / B, kg |
|---|---:|---:|---:|---:|
| 0 | 150.000 | 100.000 | 1.000 / 1.000 | 0.500 / 0.500 |
| 2,931.8, dry join | 126.785 | 80.220 | 19.777 / 17.802 | 2.023 / 0.500 |
| 11,901.4, endpoint | 93.341 | 62.890 | 5.544 / 5.556 | 13.099 / 13.043 |

Initial process liquid totaled **262.123926 kg**. Beyond the two raw tanks, each supply held about 0.705729 kg in suction, pump, header and bypass. Each line had 4.500 kg in vessels and 0.856234 kg in pumps and passages, including 35.082 g per head. Initial marker totaled 201.411457 mg. Separately, hot and cold circuits held 41.5 and 31.5 kg including their jacket inventories. Preserve these stores when changing topology.

The [two recipes](../../sim/materialflow/recipe_plc.py) target 20 kg at 30% stock and 18 kg at 60% stock. The measured A/B stock draws totaled 18.7318 / 18.3780 kg. The last stock-flow windows above 10⁻⁵ kg/s were **3,462.4–3,584.1 s and 3,720.4–3,781.9 s**. A subsequent recovery discharge into S102 could contribute to neither historical batch. Require a downstream provenance witness at a later draw and at the filling head. If two recoveries cannot feed the declared schedule, preregister another draw or a longer campaign before acquisition. Preserve any undrawn recovery as inventory.

## Integration and rerun order

1. **Qualify the material interface.** Follow the [D3 route](../scenarios/MATERIAL_CHAIN_V2_EN.md) from finite RW103 through E300, cooled 4 kg B302 and accepted 2 ppm S102, with C301 extraction to finite 5 kg COND304 and a measured external receipt. Resolve the original 20 kg RW103 versus the [proposed 30 kg geometric, 27 kg usable vessel](../../configs/design/wet_production_realization_v1.json) before setting limits. Retain IF97 for phase change. The [line liquid](../../models/materialflow/CPSWetMaterial.mo) uses linear water with one passive marker, while utilities use constant-property water. Use a conservative liquid interface with matched enthalpy references, measured pressure, flow, marker and heat. Check flashing, extraction heads, off-spec holding and both flow directions. Track recovered origin separately from marker mass. A marker fraction divided by 2 ppm cannot establish origin.
2. **Reuse the physical utilities once.** The two reactors already share 9 kW hot and 3 kW cold skids. Branch 3 is forced closed and unwetted. Couple E300 and C301 to actual branch-3 heat ports, add metered B302 cooling and remeasure shared return, wall storage and total jacket water. The [design map](../../configs/design/wet_production_realization_v1.json) reserves cold branch 5 for B302 and hot branch 4 for optional CIP601. Do not add a second independent utility source.
3. **Choose and declare the cleaning boundary.** Frozen S1 draws three 4 kg water rinses through each mixer and reactor, heats the first to 45 °C with a 60 s dwell and drains to separate finite 50 L tanks. The [DC1 check](../evidence/rq-hfix-20261130/dc1_audit_v1_readback.json) measured residual reactor fractions of 1.29×10⁻⁸ and 2.91×10⁻⁸. This does not prove film removal or cleaning of buffers, hoses or new phase plumbing. The [release policy](../scenarios/S1_W3B_PER_BATCH_JOIN_20261204_EN.md) blends a planned 1.75 kg downstream heel. The 56-order record sent 25.142 kg to waste across six drains. A shared 12 kg WASTE602 requires explicit discharge, simultaneous-flow, blockage and retry tests. Keep startup collection and condensate on separately identified routes.
4. **Run the modified wet model first.** Freeze two uninterrupted material-fed cycles, no-heat and no-feed controls, shared-load overlap, late or full receivers, rinse failure and recovery. Verify branch and global mass, marker, energy, hold-up, sensor delays, numerical refinement and every outlet against measured changes. Repeat affected H-fix tests, PLC image and command parity, wet-to-dry join, first-fill quality and stop/restart. The [build checker](../../sim/materialflow/s1_campaign.py) only carries a qualified build across a horizon-only rebuild. New equations, ports or media require new qualification.
5. **Rehearse the long configuration before spending a campaign.** The [driver](../../sim/materialflow/native_robot_cycle.py) restricts the guarded path to two orders. The [collector](../../sim/materialflow/collector_station.py) additionally pins build03 and a 400 s stop. The [restart reader](../../sim/materialflow/collector_redrive.py) and [dry replay](../../tests/test_collector_dry.py) bind the old join at tick 29,318. Create a versioned PLC, journal and verifier for the new plan. Derive the join from both measured releases, closed discharges and receiver readiness. Preserve the [clock checks](../scenarios/S1_BAND_STARTUP_20261222_EN.md), candidate grade, first-of-batch QA custody and a witnessed quiet stop. The current [QA policy](../../configs/design/s1_quality_release_v1.json) has no assay.

The earlier 56-order attempt occupied **27 h 16 min of wall time** for 8,969.6 coupled seconds. It shipped 54 conforming packages, rejected A000 and sent off-spec B000 to GOOD. Four packages remained in process. Keep the [five original failures](../scenarios/S1_DIAGNOSTICS_V2_20261220_EN.md), including the ROS2 command discrepancy and shipments during the protected hold. Its mixed-fault outcome and the [two-order rehearsals](../scenarios/S1_POINT_CLOSURE_20261222_EN.md) cannot establish the frozen 18.5 packages/h demand.

The historical 56-order plan requested a 300 s stop at coupled second 5,400 with a 10,800 s simulation ceiling. The short rehearsal requested 10 s at second 400. Freeze separate normal and mixed schedules, account for the [planned stop](../scenarios/S1_W5_PLANNED_STOP_20261204_EN.md), and report scheduled, filled, inspected, held, rejected and conforming counts separately, with backlog and endpoint stocks. Keep a non-phase regression separate from any G1 or whole-campaign claim.

## Local evidence

The [reader snapshot](../evidence/plantarena-phase-20261222/readback.py) and [meter digest](../evidence/plantarena-phase-20261222/readback.json) preserve the comparison. For a repeat, copy the reader to a fresh sibling of the original phase_reuse folder under the same outputs parent. It writes a new file next to the script and refuses to replace a prior readback. A Windows run uses CRLF for the JSON snapshot.

From the acquisition checkout, `outputs/plantarena_fixed_20261222/phase_reuse/readback.py` reads the archived phase FMU and reports, H-fix build and S1 CSV. Its exclusive output `readback.json` has SHA-256 `ccf2dec56f04835434c1b1319edd972fa69f00c4c3ceead22ceae0d5e93a3f5c`. The raw roots are `outputs/processnet_phase_qualification_v1`, `outputs/processnet_factory_recovery_v2` and `outputs/s1_speed_20261213/optimized/campaign/run02/attempt_1`. The phase-control observations use the original `audit_v2.json`. The wet CSV has SHA-256 `0b122c0511f94cd4f9eff26c38a3e592ec73f4f59d929a444f8c0253379af946`. No new physical run or empirical validation was performed.
