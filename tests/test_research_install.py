"""Check one source, deployment differences and local-change protection."""
import argparse
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

TOOL = Path(__file__).resolve().parents[1] / "tools" / "sync_research.py"
spec = importlib.util.spec_from_file_location("sync_research", TOOL)
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)


class InstallTests(unittest.TestCase):
    def setUp(self):
        place = tempfile.TemporaryDirectory()
        self.addCleanup(place.cleanup)
        self.tmp = Path(place.name).resolve()
        self.u = self.tmp / "u" / sync.NAME
        self.p = self.tmp / "p" / sync.NAME
        self.opt = argparse.Namespace(user=[self.u], project=[self.p], apply=None)

    def perform(self, seal, expected_code):
        self.opt.apply = seal
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(sync.sync(self.opt), expected_code)
        return json.loads(out.getvalue())

    def install(self):
        spec = self.perform(None, 1)
        self.assertFalse(self.u.exists())
        self.perform(spec["seal"], 0)
        self.assertFalse(self.perform(None, 0)["pending"])

    def test_single_source(self):
        self.install()
        a, b, c = map(sync.read_tree, (sync.SOURCE, self.u, self.p))
        self.assertEqual(a,b)
        self.assertEqual([k for k in a if a[k]!=c[k]], [sync.INTERFACE])
        self.assertIn(b"allow_implicit_invocation: false", c[sync.INTERFACE])

    def test_local_edit_after_preview(self):
        self.install()
        (self.p / "SKILL.md").write_bytes((self.p / "SKILL.md").read_bytes() + b"local")
        changes = self.perform(None,1)
        self.assertEqual(len(changes["pending"]), 1)
        (self.u / "assets/decision.md").write_bytes(b"newer")
        with self.assertRaisesRegex(ValueError,"destination changed"):
            self.perform(changes["seal"],0)
        self.assertTrue((self.p/"SKILL.md").read_bytes().endswith(b"local"))

    def test_unknown_files_and_overlapping_targets(self):
        self.install()
        self.opt.project = [self.u]
        with self.assertRaises(ValueError):
            self.perform(None,1)
        self.opt.project = [self.p]
        (self.p/"field-data").write_text("retain")
        with self.assertRaises(ValueError):
            self.perform(None,1)
        self.assertEqual((self.p/"field-data").read_text(), "retain")

    def test_on_error_prior_installation_is_preserved(self):
        self.install()
        for d in (self.u,self.p):
            (d/"assets/decision.md").write_bytes(b"earlier")
        preview = self.perform(None, 1)
        original = sync.write_file
        def fail(path, old, new):
            if self.p in path.parents:
                raise OSError("simulation")
            original(path, old, new)
        with patch.object(sync, "write_file", fail):
            with self.assertRaisesRegex(OSError, "simulation"):
                self.perform(preview["seal"], 0)
        for d in (self.u,self.p):
            self.assertEqual((d/"assets/decision.md").read_bytes(), b"earlier")
