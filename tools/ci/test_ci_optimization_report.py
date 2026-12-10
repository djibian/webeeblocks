#!/usr/bin/env python3
"""Adversarial tests for the strictly non-decision CI metrics analyzer."""

import importlib.util
import re
from datetime import datetime, timezone
from pathlib import Path
from unittest import TestCase, main
from unittest.mock import patch

SCRIPT = Path(__file__).with_name("ci_optimization_report.py")
spec = importlib.util.spec_from_file_location("ci_optimization_report", SCRIPT)
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def job(name, *, conclusion="success", started="2026-10-23T10:00:00Z",
        finished="2026-10-23T10:05:00Z", status="completed"):
    return {"name": name, "status": status, "conclusion": conclusion,
            "started_at": started, "completed_at": finished}


def run(*, result="success", ident=42):
    return {"id": ident, "head_sha": "f" * 40, "event": "pull_request",
            "status": "completed", "conclusion": result, "run_attempt": 1,
            "html_url": f"https://github.com/example/repo/actions/runs/{ident}",
            "run_started_at": "2026-10-23T09:55:00Z", "updated_at": "2026-10-23T10:20:00Z"}


def full_jobs(*, legacy=False, shared_a4=False, archive=False):
    # Build the fixture independently from the canonical workflow inventory,
    # including the two matrix expansions and reusable native campaign names.
    workflows = SCRIPT.parents[2] / ".github" / "workflows"
    def ids(name):
        text = (workflows / name).read_text(encoding="utf-8").split("\njobs:\n", 1)[1]
        return re.findall(r"^  ([A-Za-z0-9_-]+):\s*$", text, re.MULTILINE)

    runtime = ids("ci-runtime.yml")
    webots = ids("ci-webots.yml")
    # Earlier exact topologies have no archive-scope job. Project only this
    # explicitly known difference; do not filter arbitrary unknown job names.
    if not archive:
        webots.remove("pioneer-archive-scope")
    names = {"CI Gate", "Select suites",
             *(f"Runtime suite / {name}" for name in runtime
               if name not in ("runtime-v2-progression", "grand-prix-progression-late-native",
                               "progression-mini-gp-native")),
             ("Runtime suite / progression-mini-gp-native" if legacy else
              "Runtime suite / progression-mini-gp-native / " +
              ids("ci-progression-a7-native.yml")[0]),
             *(f"Webots suite / {name}" for name in webots),
             *(f"Runtime suite / Grand Prix A{n} complete native campaign / Native R2025a A{n}"
               for n in (6, 7, 8))}
    core = "Runtime suite / runtime-v2-core"
    if shared_a4:
        names.remove(core)
        core += " / " + ids("ci-progression-a4-core.yml")[0]
        names.add(core)
    first = ["CI Gate", "Select suites", core,
             "Webots suite / webots-smoke"]
    shards = [f"Runtime suite / runtime-v2-progression (shard {n})" for n in range(7)]
    return [job(name) for name in first + sorted(names.difference(first)) + shards]


class DraftUObservationTests(TestCase):
    def fixture(self, conclusion="success"):
        r = run(result="cancelled" if conclusion == "cancelled" else "success")
        gate = job("CI Gate (Draft)", conclusion="failure" if conclusion == "cancelled" else "success")
        select = job("Select suites")
        for ident, j in enumerate((select, gate), 100):
            j.update(id=ident, run_id=r["id"], run_attempt=r["run_attempt"], head_sha=r["head_sha"])
        select["steps"] = [dict(name="Falsify simulation-only Grand Prix Draft prototype",
                                status="completed", conclusion=conclusion,
                                started_at="2026-10-23T10:00:20Z",
                                completed_at=("2026-10-23T10:00:20Z" if conclusion == "skipped"
                                              else "2026-10-23T10:04:20Z"))]
        return r, [select, gate]

    def test_completed_cancelled_failed_and_skipped_remain_distinct(self):
        for conclusion in ("success", "cancelled", "failure", "timed_out", "skipped"):
            with self.subTest(conclusion=conclusion):
                r, jobs = self.fixture(conclusion)
                record = audit.summarize_run(r, jobs)
                self.assertFalse(record["full_success"])
                self.assertEqual(record["draft_u"], dict(job_id=100, conclusion=conclusion,
                    seconds=0 if conclusion == "skipped" else 240.0, reason=None))

    def test_valid_skipped_intervals_are_zero(self):
        for start, end in (
            (None, None),
            ("2026-10-23T10:00:20Z", "2026-10-23T10:00:20Z"),
            ("2026-10-23T10:00:00Z", "2026-10-23T11:00:00+01:00"),
            ("2026-10-23T10:05:00Z", "2026-10-23T10:05:00Z"),
        ):
            with self.subTest(start=start, end=end):
                r, jobs = self.fixture("skipped")
                jobs[0]["steps"][0].update(started_at=start, completed_at=end)
                self.assertEqual(audit.observed_draft_u(r, jobs),
                    dict(job_id=100, conclusion="skipped", seconds=0, reason=None))

    def test_skipped_with_contradictory_interval_is_unknown(self):
        for start, end in (
            ("2026-10-23T10:00:20", "2026-10-23T10:00:20"),
            ("2026-10-23T09:00:00Z", "2026-10-23T09:00:00Z"),
            ("2026-10-23T10:06:00Z", "2026-10-23T10:06:00Z"),
            ("2026-10-23T10:00:20Z", "2026-10-23T10:01:20Z"),
            ("2026-10-23T10:00:20Z", "2026-10-23T10:00:20.000001Z"),
            ("2026-10-23T10:00:20Z", "2026-10-23T10:00:19Z"),
            (None, "2026-10-23T10:00:20Z"),
            ("2026-10-23T10:00:20Z", None),
            ("bad", "bad"),
            (123, 123),
        ):
            with self.subTest(start=start, end=end):
                r, jobs = self.fixture("skipped")
                jobs[0]["steps"][0].update(started_at=start, completed_at=end)
                result = audit.observed_draft_u(r, jobs)
                self.assertIsNone(result["seconds"])
                self.assertTrue(result["reason"])

    def test_dated_steps_share_job_bound_validation(self):
        for conclusion in ("success", "failure", "cancelled", "timed_out", "skipped"):
            for change in (
                dict(started_at=None), dict(completed_at=None),
                dict(started_at="bad"), dict(completed_at="bad"),
                dict(started_at=123), dict(completed_at=123),
                dict(started_at="2026-10-23T10:00:00"),
                dict(completed_at="2026-10-23T10:05:00"),
                dict(started_at="2026-10-23T10:00:21Z"),
                dict(completed_at="2026-10-23T10:00:19Z"),
            ):
                with self.subTest(conclusion=conclusion, change=change):
                    r, jobs = self.fixture(conclusion)
                    jobs[0].update(change)
                    result = audit.observed_draft_u(r, jobs)
                    self.assertIsNone(result["seconds"])
                    self.assertTrue(result["reason"])
            for key in ("started_at", "completed_at"):
                with self.subTest(conclusion=conclusion, missing=key):
                    r, jobs = self.fixture(conclusion)
                    jobs[0].pop(key)
                    result = audit.observed_draft_u(r, jobs)
                    self.assertIsNone(result["seconds"])
                    self.assertTrue(result["reason"])

    def test_ready_and_non_pr_not_classified_by_step_name(self):
        r, jobs = self.fixture()
        jobs[1]["name"] = "CI Gate"
        self.assertIsNone(audit.observed_draft_u(r, jobs))
        r, jobs = self.fixture()
        self.assertIsNone(audit.observed_draft_u(dict(r, event="schedule"), jobs))
        self.assertIsNone(audit.observed_draft_u(r, jobs[:1]))

    def test_ambiguous_or_unbound_metadata_has_no_measured_time(self):
        for fault in ("duplicate_select", "duplicate_gate", "ready_gate", "wrong_attempt",
                      "wrong_head", "wrong_run", "missing_job_id", "missing_step", "duplicate_step"):
            with self.subTest(fault=fault):
                r, jobs = self.fixture()
                if fault == "duplicate_select":
                    jobs.append(dict(jobs[0]))
                elif fault == "duplicate_gate":
                    jobs.append(dict(jobs[1]))
                elif fault == "ready_gate":
                    jobs.append(job("CI Gate"))
                elif fault == "wrong_attempt":
                    jobs[0]["run_attempt"] = 2
                elif fault == "wrong_head":
                    jobs[0]["head_sha"] = "a" * 40
                elif fault == "wrong_run":
                    jobs[1]["run_id"] = 43
                elif fault == "missing_job_id":
                    jobs[0].pop("id")
                elif fault == "missing_step":
                    jobs[0]["steps"] = []
                else:
                    jobs[0]["steps"] *= 2
                result = audit.observed_draft_u(r, jobs)
                self.assertIsNone(result["seconds"])
                self.assertTrue(result["reason"])

    def test_invalid_timing_and_unsettled_step_are_unknown(self):
        for change in (dict(started_at=None), dict(started_at=123),
                       dict(started_at="bad"), dict(started_at="2026-10-23T10:00:20"),
                       dict(completed_at="2026-10-23T10:00:00Z"),
                       dict(started_at="2026-10-23T09:59:59Z"),
                       dict(completed_at="2026-10-23T10:05:01Z"),
                       dict(status="in_progress"), dict(conclusion=None)):
            with self.subTest(change=change):
                r, jobs = self.fixture()
                jobs[0]["steps"][0].update(change)
                result = audit.observed_draft_u(r, jobs)
                self.assertIsNone(result["seconds"])
                self.assertTrue(result["reason"])

    def test_draft_observation_is_separate_from_ready_metrics_and_verdict(self):
        r, jobs = self.fixture("cancelled")
        record = audit.summarize_run(r, jobs)
        ready = [audit.summarize_run(run(ident=n), full_jobs()) for n in (101, 102)]
        now = datetime(2026, 10, 23, tzinfo=timezone.utc)
        before, _ = audit.build_report("example/repo", ready, {}, days=21, now=now)
        data, report = audit.build_report("example/repo", [record] + ready, {}, days=21, now=now)
        for key in ("qualification", "runner_median_minutes_estimate", "gate_median_minutes", "candidates"):
            self.assertEqual(data[key], before[key])
        self.assertEqual(data["runs"][0]["draft_u"], record["draft_u"])
        self.assertFalse(data["runs"][0]["cohort_comparable"])
        self.assertIn("Draft U step observations (non-decision)", report)
        self.assertIn("| cancelled | 240.0 |", report)
        self.assertIn("not completed campaigns or avoidable costs", report)


class MetricsTests(TestCase):
    def test_strict_complete_candidate(self):
        r = audit.summarize_run(run(), full_jobs())
        self.assertTrue(r["full_success"])
        self.assertTrue(r["seven_shards_proven"])
        self.assertEqual(len(full_jobs()), 54)
        self.assertEqual({j["name"] for j in full_jobs()}, audit.A7_SHARED_JOB_PROFILE)
        self.assertEqual({j["name"] for j in full_jobs(legacy=True)}, audit.FULL_JOB_PROFILE)
        self.assertTrue(r["known_complete_inventory"])
        self.assertEqual(r["runner_minutes_estimate"], 270)
        self.assertEqual(r["wall_minutes"], 25)
        self.assertEqual(r["gate_elapsed_minutes"], 10)
        self.assertTrue(r["timing_complete"])

    def test_a7_topologies_are_separate_and_require_exact_inventory(self):
        old = full_jobs(legacy=True)
        new = full_jobs()
        for label, jobs in (("old", old), ("shared", new)):
            for skip in (False, True):
                observed = [dict(j, conclusion="skipped") if skip and
                            j["name"] in audit.R1A_PR_SKIPS else j.copy() for j in jobs]
                self.assertTrue(audit.summarize_run(run(), observed)["full_success"])
                for index in range(len(observed)):
                    with self.subTest(topology=label, skip=skip, missing=index):
                        self.assertFalse(audit.summarize_run(
                            run(), observed[:index] + observed[index + 1:])["full_success"])
        records = [audit.summarize_run(run(ident=n), jobs)
                   for n, jobs in ((51, new), (52, new), (53, old))]
        data, _ = audit.build_report("example/repo", records, {}, days=21,
            now=datetime(2026, 12, 5, tzinfo=timezone.utc))
        self.assertEqual(data["qualification"]["evidence"]["run_ids"], [51, 52])
        self.assertEqual(data["eligible_before_cohort_filter"], 3)
        both = new + [j for j in old if j["name"] == "Runtime suite / progression-mini-gp-native"]
        self.assertFalse(audit.summarize_run(run(), both)["full_success"])


    def test_a4_topology_is_exact_and_separate(self):
        old = full_jobs()
        new = full_jobs(shared_a4=True)
        self.assertEqual(len(new), 54)
        self.assertEqual({j["name"] for j in new}, audit.A4_SHARED_JOB_PROFILE)
        for skipped in (False, True):
            observed = [dict(j, conclusion="skipped") if skipped and
                        j["name"] in audit.R1A_PR_SKIPS else j.copy() for j in new]
            self.assertTrue(audit.summarize_run(run(), observed)["full_success"])
            for index in range(len(observed)):
                self.assertFalse(audit.summarize_run(run(), observed[:index] + observed[index + 1:])["full_success"])
        records = [audit.summarize_run(run(ident=n), jobs)
                   for n, jobs in ((61, new), (62, new), (63, old))]
        data, _ = audit.build_report("example/repo", records, {}, days=21,
            now=datetime(2026, 12, 6, tzinfo=timezone.utc))
        self.assertEqual(data["qualification"]["evidence"]["run_ids"], [61, 62])
        mixed = new + [j for j in old if j["name"] == "Runtime suite / runtime-v2-core"]
        self.assertFalse(audit.summarize_run(run(), mixed)["full_success"])

    def test_r1b_archive_inventory_and_exact_skip_regimes(self):
        full = full_jobs(shared_a4=True, archive=True)
        self.assertEqual(len(full), 55)
        self.assertEqual({j["name"] for j in full}, audit.R1B_JOB_PROFILE)
        for event, skips in (
                ("pull_request", audit.R1B_PR_SKIPS),
                ("schedule", audit.R1B_NON_PR_SKIPS),
                ("workflow_dispatch", audit.R1B_NON_PR_SKIPS)):
            record = dict(run(), event=event)
            observed = [dict(j, conclusion="skipped") if j["name"] in skips
                        else j.copy() for j in full]
            self.assertTrue(audit.summarize_run(record, observed)["full_success"])
            self.assertFalse(audit.summarize_run(record, full)["full_success"])
            for index in range(len(observed)):
                self.assertFalse(audit.summarize_run(
                    record, observed[:index] + observed[index + 1:])["full_success"])
                changed = [dict(j, conclusion=("success" if j["conclusion"] == "skipped"
                                               else "skipped")) if i == index else j.copy()
                           for i, j in enumerate(observed)]
                # Only the independently scoped R4 jobs can change advisory
                # cohort; every other unexpected result is rejected.
                self.assertEqual(audit.summarize_run(record, changed)["full_success"],
                                 observed[index]["name"] in audit.R4_ARCHIVE_JOBS)
            self.assertFalse(audit.summarize_run(record, observed + [observed[0]])["full_success"])
            for job_name in (audit.R1B_SCOPE_JOB, "CI Gate"):
                for bad in ("failure", "cancelled"):
                    self.assertFalse(audit.summarize_run(record, [
                        dict(j, conclusion=bad) if j["name"] == job_name else j
                        for j in observed])["full_success"])
        prior = full_jobs(shared_a4=True)
        current = [dict(j, conclusion="skipped") if j["name"] in audit.R1B_PR_SKIPS
                   else j for j in full]
        records = [audit.summarize_run(run(ident=n), jobs)
                   for n, jobs in ((71, current), (72, current), (73, prior))]
        data, _ = audit.build_report("example/repo", records, {}, days=21,
            now=datetime(2026, 12, 8, tzinfo=timezone.utc))
        self.assertEqual(data["qualification"]["evidence"]["run_ids"], [71, 72])
        self.assertEqual(data["eligible_before_cohort_filter"], 3)

    def test_r4_archive_cohorts_are_exact(self):
        full = full_jobs(shared_a4=True, archive=True)
        jobs = (audit.R4_STRATEGY_JOB, audit.R4_WWI_JOB, audit.R4_PARAMETRIC_JOB, audit.R4_TIMED_UX_JOB)
        scopes = tuple(frozenset(job for i, job in enumerate(jobs) if mask & (1 << i))
                       for mask in range(1 << len(jobs)))
        for event, baseline in (
                ("pull_request", audit.R1B_PR_SKIPS),
                ("schedule", audit.R1B_NON_PR_SKIPS),
                ("workflow_dispatch", audit.R1B_NON_PR_SKIPS)):
            record = dict(run(), event=event)
            for scope in scopes:
                skips = baseline | scope
                observed = [dict(j, conclusion="skipped") if j["name"] in skips
                            else j.copy() for j in full]
                self.assertTrue(audit.summarize_run(record, observed)["full_success"])
                for index in range(len(observed)):
                    self.assertFalse(audit.summarize_run(
                        record, observed[:index] + observed[index + 1:])["full_success"])
                    changed = [dict(j, conclusion=("success" if j["conclusion"] == "skipped"
                                                   else "skipped")) if i == index else j.copy()
                               for i, j in enumerate(observed)]
                    self.assertEqual(audit.summarize_run(record, changed)["full_success"],
                                     observed[index]["name"] in audit.R4_ARCHIVE_JOBS)
                for name in audit.R4_ARCHIVE_JOBS | {audit.R1B_SCOPE_JOB, "CI Gate"}:
                    for bad in ("failure", "cancelled"):
                        self.assertFalse(audit.summarize_run(record, [
                            dict(j, conclusion=bad) if j["name"] == name else j
                            for j in observed])["full_success"])
        old = [dict(j, conclusion="skipped") if j["name"] in audit.R1B_PR_SKIPS
               else j.copy() for j in full]
        def cohort(scope):
            return [dict(j, conclusion="skipped") if j["name"] in scope
                    else j.copy() for j in old]
        records = [audit.summarize_run(run(ident=n), jobs)
                   for n, jobs in ((81, cohort(scopes[-1])), (82, cohort(scopes[-1])),
                                   (83, cohort(scopes[1])), (84, cohort(scopes[2])),
                                   (85, old))]
        data, _ = audit.build_report("example/repo", records, {}, days=21,
            now=datetime(2026, 12, 8, tzinfo=timezone.utc))
        self.assertEqual(data["qualification"]["evidence"]["run_ids"], [81, 82])
        self.assertEqual(data["eligible_before_cohort_filter"], 5)

    def test_inventory_includes_extracted_a7_body_once(self):
        counts = audit.inventory(SCRIPT.parents[2])
        self.assertEqual(set(counts), {"ci-runtime.yml", "ci-webots.yml",
                                       "ci-progression-a7-native.yml", "ci-progression-a4-core.yml"})
        self.assertEqual(counts["ci-progression-a7-native.yml"]["apt_get_update"], 1)
        self.assertEqual(counts["ci-progression-a7-native.yml"]["runtime_asset_preparation_refs"], 1)

    def test_false_green_selector_skips_runtime(self):
        jobs = [job("CI Gate"), job("Select suites"), job("Webots suite / webots-smoke"),
                job("Runtime suite", conclusion="skipped")]
        r = audit.summarize_run(run(), jobs)
        self.assertFalse(r["full_success"])
        self.assertFalse(r["seven_shards_proven"])

    def test_draft_gate_cannot_count_as_true_gate(self):
        jobs = [job("CI Gate (Draft)")] + full_jobs()[1:]
        self.assertFalse(audit.summarize_run(run(), jobs)["full_success"])

    def test_partial_proof_or_failed_shard_not_comparable(self):
        for jobs in [full_jobs()[:-1], [job("CI Gate")] + [job(j["name"], conclusion="failure")
                  if j["name"] == audit.SHARDS[3] else j for j in full_jobs()[1:]]]:
            r = audit.summarize_run(run(), jobs)
            self.assertFalse(r["seven_shards_proven"])
            self.assertFalse(r["full_success"])

    def test_failed_gate_not_comparable_with_successful_jobs(self):
        jobs = full_jobs()
        jobs[0] = job("CI Gate", conclusion="failure")
        self.assertFalse(audit.summarize_run(run(result="failure"), jobs)["full_success"])

    def test_old_unsharded_green_not_pooled(self):
        old = audit.summarize_run(run(), [job("CI Gate"), job("Runtime suite / runtime-v2-core"),
                                              job("Webots suite / webots-smoke")])
        self.assertFalse(old["full_success"])  # unknown historical inventory, still reported
        self.assertFalse(old["seven_shards_proven"])
        new = audit.summarize_run(run(ident=43), full_jobs())
        result, text = audit.build_report("example/repo", [old, new], {}, days=21,
                                          now=datetime(2026, 10, 23, tzinfo=timezone.utc))
        self.assertEqual(result["full_successful_sharded_runs"], 1)
        self.assertIn("Full evidence", text)

    def test_comparison_cohort_requires_same_event_and_exact_jobs(self):
        # Even with all seven shards and a true Gate, an unknown job
        # inventory cannot establish the complete measurement profile.
        base = audit.summarize_run(run(ident=51), full_jobs())
        extra = audit.summarize_run(run(ident=52), full_jobs() +
                                    [job("Webots suite / additional-native-case")])
        identical = audit.summarize_run(run(ident=53), full_jobs())
        scheduled = audit.summarize_run(dict(run(ident=54), event="schedule"), full_jobs())
        self.assertTrue(all(r["full_success"] and r["seven_shards_proven"]
                            for r in (base, identical, scheduled)))
        self.assertTrue(extra["seven_shards_proven"])
        self.assertFalse(extra["full_success"])
        self.assertFalse(extra["known_complete_inventory"])
        data, text = audit.build_report(
            "example/repo", [base, extra, identical, scheduled], {},
            days=21, now=datetime(2026, 10, 23, tzinfo=timezone.utc))
        self.assertEqual(data["eligible_before_cohort_filter"], 3)
        self.assertEqual(data["full_successful_sharded_runs"], 2)
        self.assertEqual(data["cohort_reference_run_id"], 51)
        self.assertEqual(data["cohort_event"], "pull_request")
        self.assertEqual(data["cohort_job_count"], len(full_jobs()))
        self.assertEqual(data["runner_median_minutes_estimate"], 270)
        self.assertEqual([r["cohort_comparable"] for r in data["runs"]],
                         [True, False, True, False])
        self.assertIn("same-workload sharded runs: 2 (of 3 eligible", text)

    def test_r1a_authorized_skip_profile_and_timing_cohort(self):
        names = [
            "Webots suite / encoders-historical",
            "Webots suite / gyro-gps-historical",
            "Webots suite / light-sensor-historical",
        ]
        retained = [
            "Runtime suite / runtime-v2-windows-release",
            "Webots suite / historical-blockly-ui",
            "Webots suite / sensor-probing-historical",
            "Webots suite / robot-window-roundtrip",
        ]
        baseline = full_jobs()
        reduced = [dict(j, conclusion="skipped", started_at=None, completed_at=None)
                   if j["name"] in names else j.copy() for j in baseline]
        old = audit.summarize_run(run(ident=50), baseline)
        new = audit.summarize_run(run(ident=51), reduced)
        next_run = audit.summarize_run(run(ident=52), reduced)
        self.assertTrue(old["full_success"])
        self.assertTrue(new["full_success"])
        self.assertFalse(new["all_jobs_success"])
        self.assertEqual(new["skipped_jobs"], sorted(names))
        self.assertEqual(new["job_set"], old["job_set"])
        self.assertEqual(old["runner_minutes_estimate"], 270)
        self.assertEqual(new["runner_minutes_estimate"], 255)
        self.assertTrue(new["timing_complete"])
        self.assertTrue(all(name not in new["jobs"] for name in names))
        data, report = audit.build_report("example/repo", [next_run, new, old], {},
            days=21, now=datetime(2026, 12, 5, tzinfo=timezone.utc))
        self.assertEqual(data["eligible_before_cohort_filter"], 3)
        self.assertEqual(data["full_successful_sharded_runs"], 2)
        self.assertEqual(data["qualification"]["evidence"]["run_ids"], [52, 51])
        self.assertEqual(data["cohort_skipped_jobs"], sorted(names))
        self.assertIn("skipped jobs:", report)

        def altered(original_name, **changes):
            return [dict(j, **changes) if j["name"] == original_name else j.copy()
                    for j in reduced]

        negatives = [
            ("partial skip", run(), altered(names[0], conclusion="success")),
            ("extra skip", run(), altered("Webots suite / webots-smoke", conclusion="skipped")),
            ("failed retained", run(), altered("Runtime suite / runtime-v2-core", conclusion="failure")),
            ("pending skip", run(), altered(names[0], status="queued")),
            ("missing skip", run(), [j for j in reduced if j["name"] != names[0]]),
            ("missing retained", run(), [j for j in reduced if j["name"] != retained[0]]),
            ("missing shard", run(), [j for j in reduced if j["name"] != audit.SHARDS[0]]),
            ("duplicate name", run(), reduced + [reduced[0]]),
            ("scheduled skip", dict(run(), event="schedule"), reduced),
            ("manual skip", dict(run(), event="workflow_dispatch"), reduced),
            ("draft gate", run(), altered("CI Gate", name="CI Gate (Draft)")),
            ("failed gate", run(), altered("CI Gate", conclusion="failure")),
            ("failed run", run(result="failure"), reduced),
        ]
        for label, record, jobs in negatives:
            with self.subTest(label=label):
                self.assertFalse(audit.summarize_run(record, jobs)["full_success"])

    def test_complete_inventory_rejects_every_single_missing_job_in_both_profiles(self):
        full = full_jobs()
        reduced = [dict(j, conclusion="skipped", started_at=None, completed_at=None)
                   if j["name"] in audit.R1A_PR_SKIPS else j.copy() for j in full]
        for label, jobs in (("all-success", full), ("R1a", reduced)):
            self.assertTrue(audit.summarize_run(run(), jobs)["full_success"])
            for index, missing in enumerate(jobs):
                with self.subTest(profile=label, missing=missing["name"]):
                    amputated = jobs[:index] + jobs[index + 1:]
                    result = audit.summarize_run(run(), amputated)
                    self.assertFalse(result["known_complete_inventory"])
                    self.assertFalse(result["full_success"])
                    # A count-only check is also insufficient.
                    substituted = amputated + [job("unknown / replacement")]
                    self.assertEqual(len(substituted), len(jobs))
                    self.assertFalse(audit.summarize_run(run(), substituted)["full_success"])
            duplicate = jobs + [jobs[0].copy()]
            self.assertFalse(audit.summarize_run(run(), duplicate)["full_success"])

    def test_identically_amputated_campaigns_cannot_qualify_timing(self):
        full = full_jobs()
        reduced = [dict(j, conclusion="skipped") if j["name"] in audit.R1A_PR_SKIPS
                   else j.copy() for j in full]
        cases = [
            ("old missing core", [j for j in full if j["name"] != "Runtime suite / runtime-v2-core"]),
            ("R1a missing core", [j for j in reduced if j["name"] != "Runtime suite / runtime-v2-core"]),
            ("R1a missing A8", [j for j in reduced if j["name"] !=
                "Runtime suite / Grand Prix A8 complete native campaign / Native R2025a A8"]),
            ("R1a skipped rows removed", [j for j in reduced if j["conclusion"] != "skipped"]),
        ]
        for label, jobs in cases:
            with self.subTest(label=label):
                records = [audit.summarize_run(run(ident=n), jobs) for n in (51, 52)]
                self.assertTrue(all(r["seven_shards_proven"] for r in records))
                self.assertTrue(all(r["timing_complete"] for r in records))
                data, _ = audit.build_report("example/repo", records, {}, days=21,
                    now=datetime(2026, 12, 5, tzinfo=timezone.utc))
                self.assertEqual(data["qualification"]["verdict"], "INSUFFICIENT_EVIDENCE")
                self.assertEqual(data["qualification"]["evidence"]["run_ids"], [])
                self.assertEqual(data["eligible_before_cohort_filter"], 0)

    def test_non_pr_full_inventory_retains_all_success_requirement(self):
        full = full_jobs()
        reduced = [dict(j, conclusion="skipped") if j["name"] in audit.R1A_PR_SKIPS
                   else j.copy() for j in full]
        for event in ("schedule", "workflow_dispatch"):
            with self.subTest(event=event):
                record = dict(run(), event=event)
                self.assertTrue(audit.summarize_run(record, full)["full_success"])
                self.assertFalse(audit.summarize_run(record, reduced)["full_success"])
        self.assertFalse(audit.summarize_run(dict(run(), event="push"), full)["full_success"])

    def test_cancelled_not_success_and_no_blind_retry_proposal(self):
        candidate = audit.summarize_run(run(result="cancelled"), full_jobs())
        self.assertFalse(candidate["full_success"])
        self.assertNotIn("rerun", str(audit.discover([candidate], {})).lower())

    def test_historical_only_proposal_no_deletion(self):
        variants = []
        for idx in range(3):
            jobs = full_jobs()
            variants.append(audit.summarize_run(run(ident=idx), jobs))
        p = audit.discover(variants, {"ci-webots.yml": {"explicit_docker_pull": 20}})
        self.assertTrue(any(x["kind"] == "historical_audit" for x in p))
        self.assertFalse(any(x["kind"] == "repeated_setup" for x in p))
        self.assertIn("no automatic deletion", str(p).lower())

    def test_static_inventory_never_creates_an_optimization_candidate(self):
        inventory = {"ci-webots.yml": {"explicit_docker_pull": 100}}
        self.assertEqual(audit.discover([], inventory), [])
        data, report = audit.build_report(
            "example/repo", [], inventory, days=21,
            now=datetime(2026, 10, 23, tzinfo=timezone.utc))
        self.assertEqual(data["candidates"], [])
        self.assertEqual(data["counts"], inventory)
        self.assertEqual(data["qualification"]["verdict"], "INSUFFICIENT_EVIDENCE")
        self.assertIn("CI setup inventory", report)
        self.assertNotIn("repeated_setup", report)

    def test_measured_named_setup_is_independently_visible(self):
        jobs = full_jobs()
        jobs[3]["steps"] = [
            {"name": "Pull official Webots R2025a image", "conclusion": "success",
             "started_at": "2026-10-23T10:00:00Z", "completed_at": "2026-10-23T10:00:30Z"},
            {"name": "Prepare pinned Blockly 13.2.1 browser assets", "conclusion": "success",
             "started_at": "2026-10-23T10:00:30Z", "completed_at": "2026-10-23T10:00:36Z"},
            {"name": "Pull official Webots R2025a image", "conclusion": "skipped"},
            {"name": "Run tests", "conclusion": "success",
             "started_at": "2026-10-23T10:00:36Z", "completed_at": "2026-10-23T10:05:00Z"},
        ]
        records = [audit.summarize_run(run(ident=100 + n), jobs) for n in range(3)]
        pull = records[0]["setup"]["webots_pull"]
        self.assertEqual(pull, {"steps": 1, "missing_timing": 0, "minutes": 0.5})
        self.assertEqual(records[0]["setup"]["blockly_assets"]["minutes"], 0.1)
        data, report = audit.build_report(
            "example/repo", records, {}, days=21,
            now=datetime(2026, 10, 23, tzinfo=timezone.utc))
        self.assertEqual(data["observed_setup_median_runner_minutes"],
                         {"webots_pull": 0.5, "blockly_assets": 0.1})
        self.assertIn("Pull steps", report)
        self.assertIn("not proof that caching", report)

    def test_missing_step_timing_fails_closed_instead_of_zero(self):
        jobs = full_jobs()
        jobs[3]["steps"] = [
            {"name": "Pull official Webots R2025a image", "conclusion": "success",
             "started_at": None, "completed_at": "2026-10-23T10:00:30Z"},
        ]
        records = [audit.summarize_run(run(ident=200 + n), jobs) for n in range(3)]
        item = records[0]["setup"]["webots_pull"]
        self.assertEqual(item["steps"], 1)
        self.assertEqual(item["missing_timing"], 1)
        self.assertIsNone(item["minutes"])
        data, _ = audit.build_report(
            "example/repo", records, {}, days=21,
            now=datetime(2026, 10, 23, tzinfo=timezone.utc))
        self.assertIsNone(data["observed_setup_median_runner_minutes"]["webots_pull"])
        self.assertIsNone(data["observed_setup_median_runner_minutes"]["blockly_assets"])

    def test_missing_time_never_yields_negative_or_forged_duration(self):
        self.assertIsNone(audit.minutes(None, "2026-10-23T10:01:00Z"))
        self.assertIsNone(audit.minutes("2026-10-23T10:05:00Z", "2026-10-23T10:01:00Z"))
        self.assertIsNone(audit.minutes("bad-timestamp", "2026-10-23T10:01:00Z"))

    def test_pagination_fails_closed(self):
        with patch.object(audit, "get_json", side_effect=[{"total_count": 101, "jobs": [{"name": "x"}]},
                                                         {"total_count": 101, "jobs": []}]):
            with self.assertRaisesRegex(ValueError, "Incomplete job pagination"):
                audit.fetch_jobs("https://api.github.com", "example/repo", 7, "fake")

    def test_bounded_run_query_and_exclude_non_decision_event(self):
        payload = {"workflow_runs": [dict(run(ident=1), event="push"), run(ident=2)]}
        with patch.object(audit, "get_json", return_value=payload) as request:
            got = audit.fetch_runs("https://api.github.com", "example/repo", "fake",
                                   days=7, limit=10, now=datetime(2026, 10, 23, tzinfo=timezone.utc))
            self.assertEqual([r["id"] for r in got], [2])
            self.assertIn("/actions/workflows/ci.yml/runs?", request.call_args.args[0])

    def test_no_success_discloses_insufficient_proof(self):
        data, text = audit.build_report("example/repo", [], {}, days=21,
                                        now=datetime(2026, 10, 23, tzinfo=timezone.utc))
        self.assertIsNone(data["wall_median_minutes"])
        self.assertIn("Not enough fully successful", text)
        self.assertEqual(data["qualification"]["verdict"], "INSUFFICIENT_EVIDENCE")


    def test_gate_finish_is_distinct_from_updated_at(self):
        r = run()
        r["updated_at"] = "2026-10-23T11:00:00Z"
        jobs = full_jobs()
        jobs[0]["completed_at"] = "2026-10-23T10:07:00Z"
        record = audit.summarize_run(r, jobs)
        self.assertEqual(record["gate_elapsed_minutes"], 12)
        self.assertEqual(record["wall_minutes"], 65)
        data, text = audit.build_report("example/repo",
            [record, audit.summarize_run(run(ident=43), full_jobs())], {},
            days=21, now=datetime(2026, 10, 23, tzinfo=timezone.utc))
        self.assertEqual(data["gate_median_minutes"], 11)
        self.assertIn("Legacy run-start to updated_at span", text)

    def test_long_job_and_static_pull_not_promoted(self):
        jobs = full_jobs()
        jobs[2]["completed_at"] = "2026-10-23T10:14:00Z"
        records = [audit.summarize_run(run(ident=n), jobs) for n in (101, 102, 103)]
        data, _ = audit.build_report("example/repo", records,
            {"ci-webots.yml": {"explicit_docker_pull": 12}},
            days=21, now=datetime(2026, 10, 23, tzinfo=timezone.utc))
        self.assertTrue(any(p["kind"] == "long_job_observation" for p in data["candidates"]))
        self.assertFalse(any(p["kind"] == "repeated_setup" for p in data["candidates"]))
        self.assertFalse(any(p["kind"] == "critical_path" for p in data["candidates"]))
        self.assertEqual(data["qualification"]["verdict"], "NO_ACTION")
        self.assertIsNone(data["qualification"]["candidate"])

    def test_one_or_incomparable_cohort_is_insufficient(self):
        first = audit.summarize_run(run(ident=101), full_jobs())
        other = audit.summarize_run(run(ident=102), full_jobs() +
                                    [job("Webots suite / different-job")])
        data, _ = audit.build_report("example/repo", [first, other], {},
            days=21, now=datetime(2026, 10, 23, tzinfo=timezone.utc))
        self.assertEqual(data["qualification"]["verdict"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(data["qualification"]["evidence"]["run_ids"], [101])

    def test_incoherent_timing_excludes_measurement(self):
        jobs = full_jobs()
        jobs[0]["completed_at"] = "2026-10-23T09:00:00Z"
        bad_gate = audit.summarize_run(run(ident=101), jobs)
        self.assertIsNone(bad_gate["gate_elapsed_minutes"])
        jobs = full_jobs()
        jobs[2]["completed_at"] = "2026-10-23T09:00:00Z"
        bad_job = audit.summarize_run(run(ident=102), jobs)
        self.assertIsNone(bad_job["runner_minutes_estimate"])
        data, _ = audit.build_report("example/repo", [bad_gate, bad_job], {},
            days=21, now=datetime(2026, 10, 23, tzinfo=timezone.utc))
        self.assertIsNone(data["gate_median_minutes"])
        self.assertEqual(data["qualification"]["verdict"], "INSUFFICIENT_EVIDENCE")

    def test_repeated_failure_only_proposes_investigation(self):
        successes = [audit.summarize_run(run(ident=n), full_jobs()) for n in (101, 102)]
        jobs = full_jobs()
        jobs[1] = job("Select suites", conclusion="failure")
        failures = [audit.summarize_run(run(ident=n, result="failure"), jobs)
                    for n in (103, 104)]
        data, text = audit.build_report("example/repo", successes + failures, {},
            days=21, now=datetime(2026, 10, 23, tzinfo=timezone.utc))
        self.assertEqual(data["qualification"]["verdict"], "EXPERIMENT_CANDIDATE")
        self.assertEqual(data["qualification"]["candidate"]["job"], "Select suites")
        self.assertIn("no speedup or cause established", text)


    def test_duplicate_failed_jobs_and_duplicate_run_do_not_imply_recurrence(self):
        successes = [audit.summarize_run(run(ident=n), full_jobs()) for n in (101, 102)]
        jobs = full_jobs()
        jobs[1] = job("Select suites", conclusion="failure")
        jobs.append(job("Select suites", conclusion="failure"))
        failed = audit.summarize_run(run(ident=103, result="failure"), jobs)
        data, report = audit.build_report(
            "example/repo", successes + [failed, failed], {},
            days=21, now=datetime(2026, 10, 23, tzinfo=timezone.utc))
        signal = [p for p in data["candidates"] if p["kind"] == "reliability"]
        self.assertEqual(signal, [])
        # The independent historical-audit observation may still appear;
        # only a one-run *reliability* investigation is forbidden.
        self.assertTrue(any(p["kind"] == "historical_audit" for p in data["candidates"]))
        self.assertEqual(data["qualification"]["verdict"], "NO_ACTION")
        self.assertIsNone(data["qualification"]["candidate"])
        self.assertNotIn("**reliability**", report)
        self.assertIn("Evidence verdict: **NO_ACTION**", report)

    def test_two_distinct_failed_runs_are_counted_once_each(self):
        successes = [audit.summarize_run(run(ident=n), full_jobs()) for n in (101, 102)]
        jobs = full_jobs()
        jobs[1] = job("Select suites", conclusion="failure")
        first = audit.summarize_run(
            run(ident=103, result="failure"),
            jobs + [job("Select suites", conclusion="failure")])
        second = audit.summarize_run(run(ident=104, result="failure"), jobs)
        data, report = audit.build_report(
            "example/repo", successes + [first, second], {},
            days=21, now=datetime(2026, 10, 23, tzinfo=timezone.utc))
        signal = [p for p in data["candidates"] if p["kind"] == "reliability"]
        self.assertEqual(len(signal), 1)
        self.assertEqual(signal[0]["failed_runs"], 2)
        self.assertEqual(data["qualification"]["verdict"], "EXPERIMENT_CANDIDATE")
        self.assertEqual(data["qualification"]["candidate"]["failed_runs"], 2)
        self.assertIn("Evidence verdict: **EXPERIMENT_CANDIDATE**", report)


if __name__ == "__main__":
    main()
