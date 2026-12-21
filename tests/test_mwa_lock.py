import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "audit_mwa_lock", Path(__file__).resolve().parents[1] / "scripts/audit-mwa-lock.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def report(entries=(), severity="moderate"):
    rows = {}
    for ghsa, name, version in entries:
        item = rows.setdefault((ghsa, name), dict(github_advisory_id=ghsa, severity=severity,
                              module_name=name, findings=[], title="untrusted\n::error::registry"))
        item["findings"].append(dict(version=version, paths=["untrusted"]))
    counts = dict.fromkeys(m.SEVERITIES, 0)
    counts[severity] = len(entries)
    return dict(actions=[], muted=[], advisories=dict(enumerate(rows.values())),
                metadata=dict(totalDependencies=40, vulnerabilities=counts))


class MwaAudit(unittest.TestCase):
    def test_clean_and_reviewed_moderates(self):
        text, allowed = m.summarize(json.dumps(report()), 0, False)
        self.assertTrue(allowed)
        self.assertIn("PASS", text)
        for prod, reviewed, total in [(False, m.ALL, 9), (True, m.PROD, 5)]:
            text, allowed = m.summarize(json.dumps(report(reviewed)), 1, prod)
            self.assertTrue(allowed)
            self.assertIn(f"moderate {total}", text)
            self.assertIn("WARN", text)
            self.assertNotIn("untrusted", text)
            self.assertNotIn("::", text)

    def test_new_moderates_reclassified_advisories_and_scope_changes_block(self):
        css = ("GHSA-4x64-245j-54h4", "css-what", "6.2.2")
        for rows, severity in [
            ([css], "high"), ([css], "critical"), ([css, css], "moderate"),
            ([("GHSA-cccc-cccc-cccc", "css-what", "6.2.2")], "moderate"),
            ([(css[0], "css-what", "6.2.3")], "moderate"),
            ([(css[0], "css-what", "8.0.0")], "moderate"),
        ]:
            text, passed = m.summarize(json.dumps(report(rows, severity)), 1, True)
            self.assertFalse(passed)
            self.assertIn("BLOCK", text)

    def test_invalid_or_incomplete_responses_fail_closed(self):
        mismatch = report()
        mismatch["metadata"]["vulnerabilities"]["high"] = 1
        bad = report([("GHSA-4x64-245j-54h4\n::warning::fake", "css-what", "6.2.2")])
        for raw, status in [(json.dumps(doc), 1) for doc in (bad, {"error": "offline"}, report())] + [
            (json.dumps(mismatch), 0), (json.dumps(report(m.ALL)), 0), (json.dumps(report()), 2),
            (json.dumps(report() | {"muted": ["ignored"]}), 0), ("not JSON", 1),
        ]:
            with self.assertRaises(ValueError):
                m.summarize(raw, status, False)

    def test_audits_do_not_inherit_workspace_or_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            upstream = root / "work/upstream"
            upstream.mkdir(parents=True)
            lock = upstream / "pnpm-lock.yaml"
            lock.write_text("lockfileVersion: '9.0'\n")
            for name in (".npmrc", ".pnpmfile.cjs", "package.json", "pnpm-workspace.yaml"):
                (upstream / name).write_text("untrusted")
            pnpm = root / "work/pnpm/bin/pnpm.cjs"
            pnpm.parent.mkdir(parents=True)
            pnpm.write_text("placeholder")
            node = root / "node"
            node.touch()
            dirs = []

            def run(cmd, *, cwd, env, **opts):
                prod = bool(dirs)
                dirs.append(cwd)
                self.assertEqual(cmd, [str(node), str(pnpm), "audit", "--json"] + (["--prod"] if prod else []))
                self.assertFalse(cwd.is_relative_to(root))
                self.assertEqual(set(p.name for p in cwd.iterdir()), {"pnpm-lock.yaml", "package.json"})
                self.assertEqual((cwd / lock.name).read_bytes(), lock.read_bytes())
                self.assertFalse((cwd / lock.name).samefile(lock))
                self.assertNotIn("scripts", json.loads((cwd / "package.json").read_text()))
                self.assertEqual(env["HOME"], str(cwd))
                self.assertEqual(env["npm_config_ignore_scripts"], "true")
                self.assertEqual(env["npm_config_ignore_pnpmfile"], "true")
                self.assertFalse({"GH_TOKEN", "NODE_OPTIONS", "GITHUB_STEP_SUMMARY", "NPM_TOKEN"} & env.keys())
                self.assertEqual(opts["stderr"], subprocess.DEVNULL)
                self.assertGreater(opts["timeout"], 0)
                return subprocess.CompletedProcess(cmd, 1, json.dumps(report(m.PROD if prod else m.ALL)))

            summary = root / "summary"
            env = dict(GH_TOKEN="placeholder", NODE_OPTIONS="untrusted", NPM_TOKEN="placeholder",
                       GITHUB_STEP_SUMMARY=str(summary))
            with patch.object(m, "ROOT", root), patch.object(m.shutil, "which", return_value=str(node)), \
                    patch.dict(os.environ, env, clear=True), patch.object(m.subprocess, "run", side_effect=run), \
                    contextlib.redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(m.main(), 0)
            self.assertEqual(len(set(dirs)), 2)
            self.assertFalse(any(path.exists() for path in dirs))
            self.assertEqual(stdout.getvalue(), summary.read_text())
            self.assertNotIn("untrusted", stdout.getvalue())
            self.assertIn("GHSA-4x64-245j-54h4", stdout.getvalue())
            self.assertIn("moderate 5", stdout.getvalue())
            self.assertIn("moderate 9", stdout.getvalue())

    def test_linked_lockfile_is_rejected_before_running_node(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(m, "ROOT", Path(tmp).resolve()), \
                patch.object(m.subprocess, "run") as run:
            lock = m.ROOT / "work/upstream/pnpm-lock.yaml"
            lock.parent.mkdir(parents=True)
            target = m.ROOT / "other"
            target.write_text("placeholder")
            lock.symlink_to(target)
            with self.assertRaises(ValueError):
                m.audit(False)
            run.assert_not_called()

    def test_timeout_or_registry_error_never_echoed(self):
        with patch.object(m, "audit", side_effect=[subprocess.TimeoutExpired("untrusted", 180),
                                                   OSError("::error::untrusted")]), \
                patch.dict(os.environ, {}, clear=True), contextlib.redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(m.main(), 1)
        self.assertEqual(stdout.getvalue().count("BLOCK"), 2)
        self.assertNotIn("untrusted", stdout.getvalue())
