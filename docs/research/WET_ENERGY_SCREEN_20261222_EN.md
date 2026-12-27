# Production prefix failure and numerical experiment

## Decision

The registered 11,500 s wet production experiment first failed the frozen energy criterion at 2,878.7 s. Preserve the acquisition, including subsequent cleaning, return, recovery and stand observations. A later decrease in a residual cannot erase a peak failure. The two-joule limit remains unchanged for every boundary. The experiment runs on measured wet collection stands. It has no physical dry package, shipment or whole-plant ranking credit.

The [4,010 s owner readback](../evidence/plantarena-recovery-20261222/joint/live05/live05-prefix06.json) and [separate grid review](../evidence/plantarena-recovery-20261222/joint/live05/margin4010.json) agree on the first crossing of each energy bound. The [portable reconstruction](../evidence/plantarena-recovery-20261222/joint/live05/portable4010.json) reads the same 40,101 grid rows from the repository without a live simulator.

| Boundary | First excess in simulation seconds | Signed first residual in J | Peak magnitude through 4,010 s in J |
|---|---:|---:|---:|
| Recovery and phase equipment | 2,878.7 | +2.000387 | 7.409644 |
| Combined plant | 2,879.1 | +2.000571 | 4.580473 |
| Wet process | 3,419.9 | −2.000964 | 4.866006 |

Component errors can cancel. Peak utility energy error was 0.000444 J. The stock admission enthalpy meters differed by at most 1.46 × 10⁻¹¹ J. The combined mass residual stayed below 3.04 × 10⁻⁷ kg in this prefix. These checks do not resolve the wet process energy discrepancy that appears later during discharge. The original log also contains lower-bound warnings on trace species near zero. They remain part of the record.

## Diagnosis

The [independent thermodynamic reader](../../setup/review_phase_residual.py) reconstructed saturated liquid, vapor and metal energy using iapws 1.5.5 at every recorded pressure and liquid volume through 3,000 s. The [30,001-point comparison](../evidence/plantarena-recovery-20261222/joint/live05/residual-3000-if97.json) shifted the phase residual by at most 0.000084 J and retained the first crossing. This makes a difference in pointwise thermodynamic values an inadequate explanation. Derivatives, solver restarts and integration of nonlinear states remain relevant.

Between 2,870 and 3,000 s the steam and liquid exchange witnesses remained constant or zero. The condenser lost 46,919.19484 J of reconstructed energy while its utility meter recorded −46,920.90778 J. The resulting +1.71294 J accounts for nearly all +1.71300 J of additional phase drift in this window. At the endpoint, the apparent condenser mass had decreased by about 75 micrograms. Earlier drift was already present before this interval.

The [inverse calculation](../../setup/phase_flash_check.py) starts with the observed mass and energy at 2,870 s and then uses only the cumulative heat input. It solves the rigid-volume saturation equations for both drums at all 1,301 samples. At 3,000 s the condenser solution differed from the native values by −0.110222 Pa, −4.20 × 10⁻¹¹ m³ of liquid and −0.000310 K. The [recorded inversion](../evidence/plantarena-recovery-20261222/joint/live05/flash3000.json) is conditional on common heat measurements. Its calculated closure is imposed by the equations. The observed pressure, liquid volume and temperature differences provide the comparison.

## Process continuity

The first two reactor releases started at 3,354.4 and 3,398.9 s. Cleaning began at 3,699.8 and 3,709.7 s. The first common stand opportunity and requested opening occurred at 3,902.8 s, 97.2 s before the limit. Both active meters first showed flow at 3,902.9 s. Gross crossings through 4,010 s were 2.00817 kg on 1A and 1.26415 kg on 2B. These figures include prime, unfinished collection and trailing liquid. The first recovered source crossed the admission threshold at 3,295.3 s. Of 0.55920 kg admitted at S102, approximately 0.52963 kg was attributed to the first lot. Neither downstream head showed recovered-source mass above the registered threshold yet. Both lines were circulating cleaning fluid at the checkpoint. Completed washing, second batches and product delivery remain open.

## Registered next comparison

The [diagnostic registration](../evidence/plantarena-recovery-20261222/joint/live05/screen02-screen.json) binds four independent 300 s runtime copies. DASSL integrates drum pressures and liquid volumes. The original template reports 1,000,000 Pa nominal pressure for both units and leaves the liquid-volume nominal unset. The tested initialization settings are the following.

| Copy | DASSL tolerance | Numerical state scales |
|---|---:|---|
| unchanged | 10⁻⁹ | As compiled |
| tolerance | 10⁻¹⁰ | As compiled |
| scales | 10⁻⁹ | 20,000 Pa evaporator, 15,000 Pa condenser, 0.001 m³ for both liquid volumes |
| combined | 10⁻¹⁰ | Same physical scales |

The solver executable, physical parameters, 0.1 s output grid, 0.2 s recovery scan, controller and balance gates are fixed. The [implementation](../../setup/wet_numerical_screen.py) verifies all 231 runtime members against a private copy of the original plus the declared numerical change. Each variant reads back its own initialization file. An unchanged arm must reproduce the historical 3,001-row startup exactly. Compare the histories of all 28 applied commands and their consumption timestamps before attributing differences to numerical settings. A shorter test can show sensitivity. It cannot confirm a fix past the observed failure or both cycles. The [first registration error](../evidence/plantarena-recovery-20261222/joint/live05/screen01-registration-failure.json) occurred before any solver launch. The reader requested an owner-only field missing from the public CSV. The replacement uses the actual consumption timestamp, epoch, rejected count and applied controls.

The four copies were prepared locally and the second registration passed its preflight. Execution waits for the existing production launcher and independent reader to exit. The queued operation requires an intact original receipt and the exclusive runtime lock. No numerical result for these four copies is asserted here. Subsequent full-duration production needs independent validation of all inventories, both return cycles, cleaning, complete stand records, clock integrity and the unchanged release gates.

## Offline reproduction

Run the following command in the checkout using CPython 3.12 with LZMA support.

~~~powershell
python -I -S -B setup/review_live05_archive.py
~~~

The [readback](../../setup/review_live05_archive.py) joins the [original startup rows](../evidence/plantarena-recovery-20261222/joint/shared.zip) and [next 28,100 original rows](../evidence/plantarena-recovery-20261222/joint/live05/rows12001-40100.zip) with no interpolation or repeated boundary. The complete 286,255,123-byte prefix has SHA-256 `f4ab83c24ec6b15a5b66ad0fb930b715040bf8685803a98624a2b411c11bcccf`. A successful command reproduces a failed experiment. The owner event log, full solver stream and registered runtime remain separate on the acquisition machine.
