# From an incomplete brief to a checked local study

22 December 2026 · Development evidence for PlantArena v1

A user can supply a water delivery brief, review the completed assumptions, attach a passive Python detector, run fresh guarded hydraulics and check the result offline. The same entry point also evaluates a separately pinned Isaac Sim and ROS2 recording. [Installation and first commands](../../distribution/plantarena-local/checked/START_HERE.md) · [Installed checks](CHECKED_KIT_20261222_EN.md) · [Frozen cases](../evidence/plantarena-checked-20261222/protocol.json) · [Independent arithmetic](../evidence/plantarena-checked-20261222/independent.json)

## Reproduce a study

In the checkout, select Windows x64 CPython 3.12 with the locked dependencies, a verified local diagnostic DLL and Node 22 or later as described in the installation guide. For the extracted kit use its launcher. Use an empty working directory for new results. Keep plan and receipt digests separately.

~~~powershell
$brief = 'Monitor water delivery through a filter. Tank capacity is unknown. Customer demand is unknown.'
python -B -m sim.profile_demo.checked_study doctor
python -B -m sim.profile_demo.checked_study example --output monitor.py
python -B -m sim.profile_demo.checked_study plan --brief $brief --alternatives --output review.json
$pin = (Get-FileHash -LiteralPath review.json -Algorithm SHA256).Hash
# Inspect intake, candidate assumptions and executable profiles. Edit the trusted detector as needed.
$run = python -B -m sim.profile_demo.checked_study evaluate --plan review.json --plan-sha256 $pin --detector monitor.py --output study01 | ConvertFrom-Json
$run | Select-Object status, scheduled, completed, all_eligible, receipt_sha256
$run.cells | Select-Object key, status, decisions, eligible, reasons
python -B -m sim.profile_demo.checked_study verify study01 --receipt-sha256 $run.receipt_sha256
~~~

A direct evaluate command can take the brief and options instead of the plan. The reviewed route forbids profile overrides. Use a UTF-8 file with --brief-file for non-ASCII requests. For an ambiguous anomaly-detection brief choose --service delivery or --service handoff. Quantity, handoff and chemical quality are different service claims. The last is unsupported. The portable kit supports recorded handoffs only. A native launch in the checkout needs explicit --live-robot and all existing simulator prerequisites.

Exit 0 indicates a complete command, including verified but ineligible detectors. Exit 2 covers invalid invocations or changed evidence, 3 requests clarification, 4 reports unsupported scope and 5 identifies withheld or incomplete studies. A detector runs with local user privileges. Only attach code you trust. Per-arm processes and the narrow passive interface do not sandbox arbitrary code. An external hash authenticates the selected bytes only to the extent that its source is trusted.

### Write your own detector

The example command creates a local Python module. Implement initialize(header) once per arm and score(frame, state) once per sample. Return a finite number. An alarm requires a score strictly above the chosen threshold. A fresh process starts each arm. Use header["port"] to read the only public scalar. Water reports storage in m³ and supplies capacity as the scale. Robot handoff reports fixture occupancy. Sequence numbers start at one and time starts at zero. A detector that only understands one semantic should reject others explicitly.

~~~python
def initialize(header):
    if header["semantic"] != "stored_volume":
        raise ValueError("This detector needs tank inventory")
    return {"port": header["port"], "floor": 0.5 * header["scale"]}

def score(frame, state):
    value = frame["values"][state["port"]]
    return float(value < state["floor"])
~~~

This short example illustrates the interface. Pick a threshold and a physical hypothesis before looking at evaluation traces. For Chinese quantities use “用户需求为 4.137 升/秒” or “用户需求为 4.137 L/s”. The preinstalled source kit preserves its original guide and checksum.

## Evidence boundaries

Each water candidate has a paired reference and either scheduled pump standby from second 360 through 1799 or a matched neutral run. The controller checks a single storage inlet and maintains an independent outlet. The model covers hydraulic quantity. A filter acts as a resistance. There is no chemical fate model. Both arms use a locally modified EPANET 2.3 engine with a stricter pressure-dependent demand convergence test. The separate [numerical validation](PDA_NUMERICAL_VALIDATION_20261221_EN.md) describes limitations. The new adapter leaves the historical 2.2 studies and their numerical failures intact.

Before either detector starts, the producer and a second reader must agree on the source profile, hydraulic artifacts, commanded states, endpoint coverage and numerical admission. The second reader parses the binary and the direct observations independently. It checks network structure, balances, pressure, energy and command behavior. A withheld pair receives zero scored decisions. An incomplete attempt stays visible. A later service reader checks the public samples, decisions and physical ledger against the Node judge. The verify command invokes no participant, Node process, solver or recording source. It needs the same reader sources and the study directory. A development comparison also flags diverging scores when both arms still have identical public observations.

## Results for the frozen rolling monitor

One brief with two unknown quantities generates a base case and four single-factor variations. Three more water pairs test an exact decimal request, its neutral control, and a high-load boundary. Each arm has 3,601 native endpoints and 3,600 one-second public samples, with 60 warmup seconds. The same module bytes handle a three-package recording. The watchdog is two seconds and the threshold is 0.5. There is one run per cell and no statistical independence claim.

| Storage (m³) | Demand (L/s) | Extra unmet L | Lead (s) | Silent / qualifying s | Recovery | Eligibility |
|---:|---:|---:|---:|---:|---|---|
| 12 | 4 | 146.602 | 783 | 1,065 / 1,630 | Confirmed | Eligible |
| 8 | 4 | 225.933 | 528 | 1,085 / 1,670 | Confirmed | Eligible |
| 16 | 4 | 77.224 | 1,029 | 953 / 1,350 | Confirmed | Eligible |
| 12 | 2 | 0.000018 | — | 0 / 0 | No qualifying shortage | No events |
| 12 | 6 | 713.475 | 396 | 1,883 / 2,840 | Right-censored | Eligible |
| 9.625 | 3.91137 | 174.879 | 656 | 1,033 / 1,600 | Confirmed | Eligible |
| 9.625, neutral | 3.91137 | 0 | — | 0 / 0 | No qualifying shortage | No events |
| 8 | 6 | 787.579 | Already active | 2,062 / 3,000 | Right-censored | False starts and occupancy |

Extra unmet volume sums the signed difference after clipping each arm's deficit at zero per ten-second block. A block qualifies at 0.1 L of extra shortage. The signed total retains smaller differences. Silence counts seconds without a positive score in qualifying blocks. The high-load reference already lost 151.271 L at 8 m³. A raw treatment total would overstate the incremental consequence. At 12 m³ and 4 L/s, warning started at second 377. The alarm cleared at 1,725 while the service recovered at 2,790. A long lead alone gives a misleading impression of coverage.

The new water pairs covered 57,616 hydraulic endpoints. Worst direct and binary demand residuals were 0.00025800 and 0.00025809 L/s, respectively. Five pairs met the development eligibility rules. The archive contributed another 618 scored releases, one additional late handoff and an ineligible detector due to false starts and occupancy. The second job left at observed second 158 against 155 due. This is a per-job deadline. Absolute schedule losses require a separately fixed production plan. No fresh robot acquisition is claimed in this study.

All nine pairs had consistent score prefixes. The [standard-library reader](../../setup/review_checked_campaign.py) independently reconstructed all 58,220 recorded scores of this known example from public observations, checked 57,258 scored opportunities and recomputed the reported consequences from metered flows or package witnesses. The [first reader attempt](../evidence/plantarena-checked-20261222/campaign01/independent-attempt01.json) multiplied an already aggregated threshold by ten and failed the silence check. The corrected reader requires the declared block size and threshold. No source data, adjudication, submissions or cutoffs changed. On the acquisition host the following command reproduces the compact receipt.

~~~powershell
python -I -B setup/review_checked_campaign.py outputs/plantarena_checked_20261222/campaign01 --output independent-recheck.json
~~~

Five water candidates took 21.6 s to evaluate and 3.9 s to reread. Single pairs took about 3.8 s to evaluate. The recorded robot pair took 14.1 s plus 4.0 s for verification. These are observations from one shared host, with plant work in progress. The two domains use different workloads and units.

## Guide-only pilot

A fresh software agent with no repository context received the preinstalled kit, its guide and a [brief](../evidence/plantarena-checked-20261222/guest01/brief.txt) specifying 3.77 L/s with storage unknown. It obtained the callback contract from the example command, wrote a [detector](../evidence/plantarena-checked-20261222/guest01/drawdown.py), pinned the plan, ran three pairs and verified the receipt on the first attempt. Its [audit](../evidence/plantarena-checked-20261222/guest01/audit.py) matched all six volumes within 5 × 10⁻¹³ L. Warning lead ranged from 588 to 1,128 s and all three alarms cleared early. A second read from the checkout confirmed the same receipt. This small usability trial concerns one software agent and a preinstalled environment. It does not measure unassisted installation by human researchers.

The [operator notes](../evidence/plantarena-checked-20261222/guest01/notes.md) and original pilot hashes refer to the complete external guest01 directory. The compact archive retains 06-audit.log as [audit-output.txt](../evidence/plantarena-checked-20261222/guest01/audit-output.txt) with identical bytes. The raw study and user logs stay on the acquisition host.

## Second operator and known limits

A separate operator with project context used a [hysteresis detector](../evidence/plantarena-checked-20261222/check_user/inventory_alarm.py) on 4.137 L/s. [Standalone arithmetic](../evidence/plantarena-checked-20261222/check_user/independent.json) checked 43,200 samples including 42,480 scoring opportunities for three capacities and their matched controls. All three neutral pairs stayed quiet. Scheduled alarms covered all qualifying seconds but remained active for 650–950 seconds after recovery. All three failed the occupancy rule. The operator also retained a Chinese [clarification](../evidence/plantarena-checked-20261222/check_user/plan01.json). The form “每秒 4.137 升” required rewriting as “4.137 升/秒” in this release. The guide should show supported units while the parser is extended.

A clean installation on this host reproduced the precise water consequence and the robot outcome. The water engine is a separately supplied diagnostic. Physical validation, fresh robot reruns through this entry point, held-out topology and host coverage, participant isolation and formal ranking remain open. The recorded robot and the [integrated plant handoff](../scenarios/S1_SECOND_HANDOFF_20261222_EN.md) have different scopes.
