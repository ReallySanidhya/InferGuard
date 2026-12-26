import unittest
from graphlib import CycleError
from unittest.mock import patch
import kube_lab
import kube_step


class PlanTests(unittest.TestCase):
    def test_order(self):
        tasks = kube_lab.tasks(kube_lab.GRAPH)
        names = [t["name"] for t in tasks]
        self.assertEqual(set(names[:2]), {"baseline", "readiness"})
        self.assertEqual(names[2:], ["promote", "verify"])
        self.assertEqual(set(tasks[2]["dependencies"]), set(names[:2]))

    def test_cycle(self):
        with self.assertRaises(CycleError):
            kube_lab.tasks({"check": ["route"], "route": ["check"]})

    def test_unknown_dependency(self):
        with self.assertRaises(ValueError):
            kube_lab.tasks({"route": ["missing"]})

    def test_templates(self):
        for rev in ["broken", "candidate"]:
            spec = kube_lab.manifest(rev)["spec"]
            names = {t["name"] for t in spec["templates"]}
            self.assertIn(spec["onExit"], names)
            self.assertTrue(set(kube_lab.GRAPH) < names)
            for t in spec["templates"]:
                if "container" in t:
                    compile(t["container"]["args"][0], "task", "exec")
        compile(kube_lab.ENTRY, "worker", "exec")

    def test_permissions(self):
        role = next(r for r in kube_lab.resources() if r["kind"] == "Role")
        self.assertEqual(role["rules"][0]["resourceNames"], ["ig-live"])
        self.assertEqual(set(role["rules"][0]["verbs"]), {"get", "patch"})

    @patch("kube_step.service")
    def test_preserve_external_change(self, service):
        service.return_value = {"spec": {"selector": {"revision": "other"}}}
        with self.assertRaises(RuntimeError):
            kube_step.switch("broken", "stable")
        service.assert_called_once_with()

    @patch("kube_step.service")
    def test_rollback_is_idempotent(self, service):
        service.return_value = {"spec": {"selector": {"revision": "stable"}}}
        kube_step.switch("broken", "stable")
        service.assert_called_once_with()

    @patch("kube_step.service")
    def test_conditional_switch(self, service):
        service.return_value = {"spec": {"selector": {"revision": "stable"}},
                                "metadata": {"resourceVersion": "108"}}
        kube_step.switch("stable", "candidate")
        ops = service.call_args.args[0]
        self.assertEqual([op["op"] for op in ops], ["test", "test", "replace"])
        self.assertEqual(ops[0]["value"], "108")

    @patch("kube_step.fetch", side_effect=["broken", "-1"])
    def test_bad_result_fails(self, fetch):
        with self.assertRaisesRegex(RuntimeError, "incorrect result"):
            kube_step.verify("broken")
