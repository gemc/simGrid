import io
import sys
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import Mock, patch

import osg_submit


class CapacityTests(unittest.TestCase):
    def check_queue(self, ads, args=(), error=None):
        query = Mock(return_value=ads, side_effect=error)
        bindings = SimpleNamespace(
            Schedd=lambda: SimpleNamespace(name="test-schedd", query=query),
            version=lambda: "test-version", __file__="test-bindings",
        )
        output = io.StringIO()
        with patch.dict(sys.modules, {"htcondor2": bindings, "db_io.database": None}), redirect_stdout(output):
            sys.modules.pop("condor_io.htcondor_utils", None)
            status = osg_submit.main(list(args))
        if "--test" in args:
            query.assert_not_called()
        else:
            query.assert_called_once()
            self.assertIn('Owner == "gemc"', query.call_args[1]["constraint"])
        return status, output.getvalue()

    def test_reported_queue(self):
        ads = ([{"ClusterId": 10, "JobStatus": 1}] * 93637
               + [{"ClusterId": 11, "JobStatus": 2}] * 3981
               + [{"ClusterId": 11, "JobStatus": 5}] * 3)
        status, log = self.check_queue(ads)
        self.assertEqual(status, 0)
        self.assertIn("Schedd: test-schedd", log)
        self.assertIn("HTCondor: test-version", log)
        self.assertIn("Returned ads: 97621 | Clusters: 2", log)
        self.assertIn("Raw statuses: 93637 idle, 3981 running, 3 held", log)
        self.assertIn("Skipped ads missing ClusterId: 0", log)
        self.assertIn("Raw idle + running: 97618", log)
        self.assertIn("93637 idle + 3981 running = 97618 jobs", log)
        self.assertIn("Job limit reached: 97618 >= 80000", log)
        self.assertNotIn("Step 2", log)

    def test_at_limit(self):
        status, log = self.check_queue([{"ClusterId": 1, "JobStatus": 1}], ["--max-submitted-jobs", "1"])
        self.assertEqual(status, 0)
        self.assertIn("Job limit reached: 1 >= 1", log)
        self.assertNotIn("Step 2", log)

    def test_below_limit(self):
        _, log = self.check_queue([{"ClusterId": 1, "JobStatus": 2}], ["--devel"])
        self.assertIn("Capacity check passed: 1 < 90000. Remaining capacity: 89999 jobs.", log)
        self.assertIn("Step 2", log)

    def test_missing_fields_and_unexpected_status_are_visible(self):
        _, log = self.check_queue([{"JobStatus": 1}, {"ClusterId": 2}, {"ClusterId": 3, "JobStatus": 99}])
        self.assertIn("Skipped ads missing ClusterId: 1", log)
        self.assertIn("1 missing JobStatus", log)
        self.assertIn("Unknown JobStatus counts: {99: 1}", log)
        self.assertIn("Raw idle + running: 1", log)
        self.assertIn("Grouped counts: 0 idle + 0 running = 0 jobs", log)

    def test_query_error_stops_submission(self):
        status, log = self.check_queue([], error=RuntimeError("query failed"))
        self.assertEqual(status, 1)
        self.assertIn("RuntimeError: query failed", log)
        self.assertNotIn("Step 2", log)

    def test_dry_run_skips_query(self):
        _, log = self.check_queue([], ["--test"])
        self.assertIn("skipping job capacity check", log)
