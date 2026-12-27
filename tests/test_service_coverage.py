"""Deterministic service-coverage tests and optional blind archive replay."""
from copy import deepcopy
import importlib.util
from pathlib import Path
import tempfile
import unittest

from sim.profile_demo import service_coverage as sc

RULES=sc.Rules(10,100,10,.0001,20,.5)
ROOT=Path(__file__).resolve().parents[1]
BLIND=ROOT/"outputs/plantarena_blind_20261221"
PINS=ROOT/"outputs/plantarena_service_20261221/intake.json"


def sample(case_ticks=range(30,60),alarms=(),*,ref_ticks=(),event=(20,40)):
    ref=[.003 if t in ref_ticks else .004 for t in range(100)]
    case=[.002 if t in case_ticks else ref[t] for t in range(100)]
    return sc.service(ref,case,.004,alarms,RULES,event)


class ServiceRules(unittest.TestCase):
    def test_block_and_volume_partition(self):
        s=sample(alarms={*range(30,41)})
        self.assertEqual((s["qualifying_bins"],s["fully_active_bins"],s["partly_active_bins"],s["wholly_silent_bins"]),(3,1,1,1))
        self.assertEqual((s["active_s"],s["silent_s"],s["longest_silent_streak_s"]),(11,19,19))
        self.assertAlmostEqual(s["wholly_silent_excess_L"],20)
        self.assertAlmostEqual(s["partly_active_excess_L"],20)
        self.assertAlmostEqual(s["qualifying_excess_L"],60)
        self.assertAlmostEqual(s["active_fraction"],11/30)

    def test_aggregation_before_positive_part(self):
        r=[.004]*100
        c=r[:]
        c[30]=.001
        c[31]=.007
        z=sc.service(r,c,.004,[],RULES,(20,40))
        self.assertEqual(z["qualifying_bins"],0)
        self.assertAlmostEqual(z["case_unmet_L"],0)
        self.assertIsNone(z["wholly_silent_fraction"])
        # A single anomalous second can qualify the entire block.
        c[31]=.004
        z=sc.service(r,c,.004,[39],RULES,(20,40))
        self.assertEqual(z["qualifying_s"],10)
        self.assertEqual(z["partly_active_bins"],1)
        self.assertEqual(z["wholly_silent_excess_L"],0)
        self.assertAlmostEqual(z["partly_active_excess_L"],3)

    def test_first_arm_already_impaired(self):
        s=sample(range(30,40),ref_ticks=range(10,90))
        self.assertEqual(s["reference_first_impaired_bin_s"],10)
        self.assertEqual(s["case_first_impaired_bin_s"],10)
        self.assertEqual(s["first_incremental_bin_s"],30)
        self.assertEqual(s["reference_impaired_s"],80)
        self.assertEqual(s["incremental_and_reference_impaired_s"],10)
        self.assertAlmostEqual(s["wholly_silent_case_unmet_L"],20.)
        self.assertAlmostEqual(s["wholly_silent_excess_L"],10.)
        self.assertEqual(s["recovery_start_s"],40)
        self.assertEqual(s["post_recovery"]["healthy_observed_s"],10)
        self.assertEqual(s["post_recovery"]["reference_impaired_s"],50)

    def test_improving_blocks_are_signed(self):
        r=[.003]*100
        c=r[:]
        c[20:30]=[.002]*10
        c[30:40]=[.004]*10
        s=sc.service(r,c,.004,[],RULES,(20,40))
        self.assertAlmostEqual(s["signed_excess_L"],0.)
        self.assertAlmostEqual(s["outside_qualifying_signed_L"],-10.)
        self.assertAlmostEqual(s["qualifying_excess_L"],10.)
        self.assertEqual(s["post_recovery"]["healthy_observed_s"],0)
        self.assertIsNone(s["post_recovery"]["healthy_active_fraction"])

    def test_recovery_needs_consecutive_blocks(self):
        z=sample([*range(30,40),*range(50,60)],range(21,75))
        self.assertEqual(z["qualifying_intervals_s"],[[30,40],[50,60]])
        self.assertEqual((z["recovery_start_s"],z["recovery_confirmation_s"]),(60,80))
        self.assertEqual(z["post_recovery"]["active_s"],15)
        self.assertEqual(z["post_recovery"]["active_after_confirmation_s"],0)
        self.assertEqual(z["post_recovery"]["healthy_active_s"],15)

    def test_recovery_confirmation_exactly_at_horizon(self):
        s=sample(range(30,80),range(12,100))
        self.assertEqual(s["recovery_state"],"confirmed")
        self.assertEqual(s["recovery_confirmation_s"],100)
        self.assertEqual(s["post_recovery"]["active_s"],20)
        self.assertTrue(s["alarm_right_censored"])
        self.assertIsNone(s["first_inactive_after_last_alarm_s"])
        s=sample(range(30,90),range(12,80))
        self.assertEqual(s["recovery_state"],"right_censored")
        self.assertFalse(s["alarm_right_censored"])
        self.assertIsNone(s["post_recovery"])
        self.assertIsNone(s["alarm_cleared_before_recovery_s"])

    def test_late_onset_and_recurrence(self):
        s=sample(range(70,80),range(20,100))
        self.assertEqual(s["recovery_start_s"],80)
        s=sample([*range(20,30),*range(80,100)],range(20,100))
        self.assertEqual(s["recovery_start_s"],40)
        self.assertEqual(s["post_recovery"]["recurrent_shortage_s"],20)
        self.assertEqual(s["post_recovery"]["healthy_active_s"],40)
        self.assertEqual(s["post_recovery"]["active_s"],60)

    def test_warning_states(self):
        for active,label,lead in [([],"no_warning",None),([21],"early",9),([30],"at_onset",0),
                                   ([32],"delayed",-2),([61],"no_warning",None),
                                   (range(19,61),"preexisting_only",None),([19,20,24],"early",6)]:
            with self.subTest(active=active):
                w=sample(alarms=active)["warning"]
                self.assertEqual((w["classification"],w["lead_s"]),(label,lead))
                if lead is not None:
                    self.assertEqual(w["delay_s"],max(0,-lead))

    def test_controls_and_no_effect(self):
        z=sample([],range(10,100),event=None,ref_ticks=range(15,68))
        self.assertEqual(z["warning"]["classification"],"no_incremental_shortage")
        self.assertTrue(z["alarm_right_censored"])
        self.assertEqual(z["recovery_state"],"no_incremental_shortage")
        self.assertIsNone(z["active_fraction"])
        self.assertIsNone(z["post_recovery"])
        self.assertEqual(z["qualifying_s"],0)
        self.assertGreater(z["reference_impaired_s"],0)
        with self.assertRaisesRegex(ValueError,"Changed neutral"):
            sample(event=None)

    def test_synthetic_response_controls(self):
        r=[.004]*100
        c=r[:30]+[.002]*30+r[60:]
        probes=sc.controls(r,c,.004,(20,40),RULES,sample())
        self.assertEqual(probes["never"]["warning"]["classification"],"no_warning")
        self.assertEqual(probes["illustrative_delayed"]["warning"]["delay_s"],1)
        self.assertEqual(probes["always"]["active_fraction"],1)
        self.assertEqual(probes["always"]["warning"]["classification"],"preexisting_only")
        self.assertEqual(probes["alternating"]["active_fraction"],.5)
        self.assertEqual(probes["alternating"]["wholly_silent_bins"],0)
        self.assertEqual(probes["maintenance_only"]["active_s"],10)

    def test_coverage_requires_valid_decisions(self):
        rows=[[t,t,.5] for t in range(100)]
        rows[9][2]=1.
        self.assertEqual(sc.flags(rows,RULES),set())
        rows[10][2]=.51
        self.assertEqual(sc.flags(rows,RULES),{10})
        for v in ([10,11,.9],[9,9,.9],[10,10,True],[10,10,float('nan')],[10,10,.1,.2]):
            with self.subTest(row=v),self.assertRaises(ValueError):
                bad=deepcopy(rows)
                bad[10]=v
                sc.flags(bad,RULES)
        with self.assertRaises(ValueError):
            sc.flags(rows[:-1],RULES)

    def test_bad_clock_and_truncation(self):
        for bad in [(10,99,10,.1,20,.5),(10,100,10,.1,15,.5),(10,100,10,0.,20,.5)]:
            with self.assertRaises(ValueError):
                sc.Rules(*bad)
        with self.assertRaises(ValueError):
            sample(event=(29,40))
        with self.assertRaises(ValueError):
            sample(range(10,40))
        with self.assertRaises(ValueError):
            sample(alarms=[100])
        with self.assertRaises(ValueError):
            sc.service([.004]*100,[.004]*99,.004,[],RULES,None)
        with self.assertRaises(ValueError):
            sc.service([.004]*100,[float('nan')]*100,.004,[],RULES,None)

    def test_only_study_data_discovered(self):
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work)
            for name in ("matched",".venv","kit","__pycache__"):
                p=folder/"participant_b"/name
                p.mkdir(parents=True)
                (p/"study.json").write_text("{}")
            self.assertEqual(set(sc.discover(folder)),{"participant_b/matched"})


@unittest.skipUnless(PINS.is_file() and BLIND.is_dir() and importlib.util.find_spec("wntr"),"requires frozen local studies and WNTR")
class NativeEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report=sc.audit(BLIND,PINS)

    def test_study_accounting(self):
        c=self.report["coverage"]
        self.assertTrue(self.report["all_reconciled"])
        self.assertFalse(self.report["admitted"])
        self.assertIsNone(self.report["formal_rank"])
        self.assertEqual((c["studies"],c["cells"],c["distinct_pairs"],c["distinct_participant_pairs"]),(5,15,10,12))
        self.assertEqual((c["consequential_pairs"],c["shared_pairs"],len(c["shared_consequential_pairs"])),(4,2,1))
        self.assertEqual(self.report["studies"]["participant_a/paired"]["cells"],
                         self.report["studies"]["participant_a/repeated"]["cells"])

    def test_original_shared_and_control_records(self):
        a=self.report["studies"]["participant_a/paired"]["cells"]
        b=self.report["studies"]["participant_b/matched"]["cells"]
        self.assertEqual(a[0]["pair_id"],b[0]["pair_id"])
        self.assertEqual(a[0]["original_ineligibility"],["OCCUPANCY"])
        self.assertEqual(a[0]["service"]["post_recovery"]["active_s"],810)
        self.assertEqual(a[0]["service"]["post_recovery"]["active_after_confirmation_s"],790)
        self.assertTrue(a[0]["service"]["alarm_right_censored"])
        self.assertIsNone(a[1]["service"]["active_fraction"])
        self.assertEqual(a[2]["service"]["recovery_state"],"right_censored")
        self.assertIsNone(a[2]["service"]["post_recovery"])
        self.assertEqual(b[0]["service"]["wholly_silent_bins"],98)
        self.assertEqual(b[0]["service"]["partly_active_bins"],1)
        self.assertAlmostEqual(b[0]["service"]["wholly_silent_excess_L"],75.72804003)
        self.assertAlmostEqual(b[0]["service"]["active_fraction"],362/1350)
        self.assertEqual(b[2]["service"]["active_s"],20)
        self.assertEqual(b[2]["service"]["warning"]["lead_s"],1336)
        self.assertEqual([r["original_timely"] for r in b],[1,1,1])
        self.assertTrue(all(not c["original_ineligibility"] for c in b))


if __name__=="__main__":
    unittest.main()
