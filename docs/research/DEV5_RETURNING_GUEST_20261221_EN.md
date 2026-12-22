# Returning guest test of an incomplete water brief

21 December 2026 · Local Windows AI proxy · Development evidence

## What the guest saw

A separate agent received the dev4 ZIP, digests, runtime locations and this incomplete request. It had no checkout instructions or detector source. The same agent later received the dev5 ZIP and repeated the request with its own unchanged detector. The repair developer had no direct contact with the guest. The follow-up is a returning-user test on the same machine. The developer had seen the original wording, so it cannot estimate generalization to unseen briefs.

> I want to test an anomaly detector for water delivery. There is a pump and one storage tank, and customer demand is 14.292 m³/h. I have no tank size yet.

The [original refusal](../evidence/plantarena-controller-20261221/guest_dev4/plan.json) classified missing capacity as an equipment conflict. Substituting “Tank capacity is unspecified” allowed the first study. The initial launcher resolved a stale interpreter shortcut. The sandbox denied temporary-directory access on the first evaluation and all three cases returned incomplete. Both the failure and the retry remain in the original archive. The user trial also exposed the need for a separately communicated wheel digest.

With the [new installer](../../distribution/plantarena-local/dev5/README.md) the guest supplied the full interpreter path, offline cache and a writable temporary directory. The [returned plan](../evidence/plantarena-controller-20261221/guest_dev5/review.json) preserved every character of the original brief. It labeled character offsets [129, 152) as unknown capacity. The user selected the level-guard layout and requested alternatives. This made the 12 m³ default and 8 and 16 m³ assumptions visible. Each run held demand fixed at 3.97 L/s. Tank sizes are sensitivity cases. No tank size was inferred from the measurement.

## What changed in evaluation

The [guest detector](../evidence/plantarena-controller-20261221/guest_dev4/draw.py) receives stored volume alone. It enters alarm after six consecutive one-second drops above a quarter of the requested demand and clears after five consecutive quiet seconds. It warned at second 366 in every scheduled standby case. The reference arms had no alarms. The [independent reconstruction](../evidence/plantarena-controller-20261221/guest_dev4/guest-check.json) shows why a timely first alarm alone is a limited service metric.

| Assumed tank | Additional unmet volume | First affected 10 s block | Alarm ends | Entire affected blocks without alarm |
| --- | ---: | ---: | ---: | ---: |
| 8 m³ | 209.490 L | 1,090 s | 1,642 s | 91 / 147 |
| 12 m³ | 125.493 L | 1,450 s | 1,805 s | 96 / 132 |
| 16 m³ | 51.165 L | 1,800 s | 1,805 s | 92 / 93 |

The alarm can clear once rapid drawdown stops while service is still impaired. Affected blocks exceed 0.1 L of additional shortfall. Totals include smaller positive shortfalls. The [10 s ledger](../evidence/plantarena-controller-20261221/guest_dev4/guest-bins.csv) records overlap in seconds. All three clean pairs had zero excess unmet demand, zero alarms and no qualifying event. They remain ineligible for event detection.

## Independent reproduction and limits

The [comparison record](../evidence/plantarena-controller-20261221/guest_dev5/compare.json) has 62 matches, including unchanged raw inputs, boundaries, detector observations, decisions, judge flows and independent outputs. The [guest calculation](../evidence/plantarena-controller-20261221/guest_dev4/guest-check.py) used standard-library decimal arithmetic and logical windows. It checked 12 native inputs, 43,200 ledger rows, 21,600 paired judge rows and all 43,200 detector outputs including warmup. Each six-pair suite produced 42,480 scored decisions. A repeat of the same physical pair adds no independent topology or seed.

The two host directories are `outputs/plantarena_dev4_guest_20261221` and `outputs/plantarena_dev5_guest_20261221`. Their [235-file](../evidence/plantarena-controller-20261221/guest_dev4/GUEST-SHA256SUMS) and [187-file](../evidence/plantarena-controller-20261221/guest_dev5/GUEST-SHA256SUMS) inventories were checked against all original files. The compact archive contains the selected inputs and results. The guest checker requires a copy of the complete original trial directory and writes its local result files. Preserve the original directory when repeating.

The [developer test](DEV5_INTAKE_REPAIR_20261221_EN.md) used a different monitor. Its detector results cannot be substituted for those of the independent guest. Remaining validation needs new users, unseen requests, additional hosts, independent structure families, trusted submission isolation and a separate policy for reporting time under alarm.
