# Can two identical stock grades be followed to both nozzles?

22 December 2026 · Three matched H-fix arms, at two horizons · G1 component evidence

**Yes, for the two commissioning inputs.** The [3,038 s comparison](../evidence/plantarena-recovery-20261222/outlet/review01.json) tracked each through both lines and into the first nozzle windows. The initial 100 kg stock charge, each injection and the chemical marker were measured separately. Most of the injected liquid remained inside the process. No recovered-stock production or dry packaging is credited here.

## Why a second measurement is needed

The [material design](MATERIAL_CHAIN_V2_EN.md) specifies the same nominal 2 ppm marker in external and recovered stock. A chemical reading of 2 ppm cannot distinguish the sources. The historical wet CSV also omits internal signed face flows at each solver iteration. During the original startup, for example, the first discharge on the second line included retained carrier water. A fraction computed from upstream stock alone would assign that water the wrong origin.

The [source generator](../../setup/generate_origin_medium.py) creates an isolated copy of each versioned Modelica package. The first trace field remains the chemical mass fraction. Fields two and three are passive liquid origin fractions. Their sum never adds to physical mass. Two finite, same-grade sources each start with 200 g. The [fixture](../../models/materialflow/CPSOriginBench.mo) admits 100 g from each into an additional S102 port during 112–117 and 130–135 s. The origin enters with the admitted mixture. Signed native stream transport carries each tag through the pump, pipes, mixer zones, waste and four heads. There is no second sampled integration of the chemical marker.

The generated model records [46 inventories and 18 signed transfer meters](../evidence/plantarena-recovery-20261222/origin/origin_manifest.json). Labelled and unlabelled cases receive the same timed liquid and chemical inputs. The sealed case keeps the same added port, with zero flow. All cases use the same 28 control values from each of the historical command epochs. The public controller has no origin channel. This is a fixed control replay on a newly solved liquid plant. Timing and control responses from an active robot require a separate acquisition.

## Meter and mixer witness

All three [160 s arms](../evidence/plantarena-recovery-20261222/origin/audit.json) ran from fresh initial conditions. Each consumed seven command changes. The control comparison used nine original H-fix checkpoints. The measured separation between labelled and unlabelled inventories was at most 0.1154 mg of bulk liquid and 9.17 × 10⁻¹⁴ kg of marker. The largest discrepancy against historical mass was 0.374 mg. These are finite numerical tolerances. The observed history does not imply bitwise equivalence.

| Input | Line A first meter witness | Line B first witness | In A mixer at 160 s | In B mixer at 160 s | Still in S102 |
|---|---:|---:|---:|---:|---:|
| First | 122.0 s | 114.4 s | 2.358 g | 2.960 g | 93.788 g |
| Second | 132.5 s | 132.4 s | 1.439 g | 1.671 g | 96.069 g |

First witness requires a cumulative amount above 1 mg. Both stocks have the same chemistry. The delayed first witness on A is consistent with its stock command opening only at 121.6 s. A controller reading only chemical concentration cannot recover the two labels.

## From meter to outlet

The [longer acquisition](../../setup/run_origin_outlet.py) retained all 51 historical command changes and 30,381 native endpoints per arm. The [fixed timing and ownership projection](../../configs/design/recovery_outlet_v1.json) defines each window by the original recorded aperture, owner and grant or closing tail. An interval starting at tick k uses the difference between cumulative quantities at k and k+1. New liquid simulation and old dry observations have separate provenance.

| Historical receiver window | Wet mass | Chemical marker | Origin 1 | Origin 2 | Included closing tail |
|---|---:|---:|---:|---:|---:|
| A000 | 1,006.524 g | 0.56804 ppm | 285.244 mg | 251.322 mg | 6.278 g |
| B000 | 1,005.637 g | 1.17871 ppm | 523.732 mg | 470.177 mg | 6.138 g |
| B startup collector | 255.742 g | 1.01702 ppm | 114.919 mg | 103.168 mg | 6.202 g |

The two first-article windows together account for 1.5305 g of the 200 g tagged input. Another 0.2181 g passed through the startup collector. At the end, 99.0761 and 99.1753 g of each respective origin remained in the wet system, including 0.7566 and 0.6648 g in line A waste. Waste stays inside the balance. Adding those quantities again would double count them. Total absolute unmatched wet mass over four heads was 4.76 × 10⁻¹⁰ kg.

The largest origin residual was 3.75 × 10⁻¹¹ kg. Labelled versus unlabelled mass and marker peaks across 182,286 observations each were 4.20 × 10⁻⁸ kg and 8.40 × 10⁻¹⁴ kg. The sealed arm differed from 14 historical checkpoints by at most 6.01 × 10⁻⁸ kg of bulk liquid. The labelled run kept 127 numerical advisories. They include tiny negative values near zero. No sign was clamped to manufacture a passing balance.

## Reproduction and failure history

The [first run](../evidence/plantarena-recovery-20261222/origin/pulse01/series.json) failed in all three arms because the solver could not find a linear-system sparsity file. The second launch reused the same executable and initialized model. It copied and checked all 227 sparsity files. The two packages below contain selected original logs and native liquid readings without requiring a solver installation. Use a new output basename when repeating.

~~~powershell
python -I -S -B setup/audit_origin_fixture.py
python -I -S -B setup/audit_origin_outlet.py --archive docs/evidence/plantarena-recovery-20261222/outlet/traces01.zip --zip-sha256 459aac585d42120ab161100a11646f9fa64d0e61d747d0fca075216ac708699f --series 191066a4a6017f113f73eac3b34a803b35113436b55c7c4f73d59b2093f10fe4 --output checkout-nozzle.json
~~~

The [short reader](../../setup/audit_origin_fixture.py) and [long reader](../../setup/audit_origin_outlet.py) use the Python standard library. The [checkout comparison](../evidence/plantarena-recovery-20261222/outlet/checkout01.json) uses a digest-bound projection of historical timing. The acquisition-host comparison used the original 201 MB CSV and the original ownership journal. Chemical shares and the two mass tags support transport claims only. Proof of an actual phase-to-package chain requires newly measured condensate, recovery, downstream consumption, physical package support and robot custody under common feedback.
