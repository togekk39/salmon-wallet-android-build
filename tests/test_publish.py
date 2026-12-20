"""GitHub publishing contract. Synthetic bytes stand in for the separately verified APK."""

import hashlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("publisher", SCRIPTS / "publish-release.py")
publisher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publisher)

REPO = "demo/community"
SHA = "a" * 40
RECIPE = "b" * 40


def digest(data):
    return hashlib.sha256(data).hexdigest()


class GitHub:
    """Only the REST operations permitted for this workflow."""

    def __init__(self):
        self.head = RECIPE
        self.releases = {}
        self.assets = {}
        self.tags = {}
        self.readbacks = []
        self.fault = None

    def open(self, req, timeout):
        url = urlsplit(req.full_url)
        prefix = f"/repos/{REPO}/"
        assert url.scheme == "https" and url.path.startswith(prefix.rstrip("/"))
        assert req.get_header("Authorization") == "Bearer placeholder"
        path = url.path.removeprefix(prefix)
        method = req.get_method()
        if url.netloc == "uploads.github.com":
            assert method == "POST" and path.endswith("/assets")
            release = self.releases[int(path.split("/")[1])]
            assert release["draft"]
            name = parse_qs(url.query)["name"][0]
            identity = len(self.assets) + 1
            asset = {"name": name, "id": identity, "state": "uploaded",
                     "digest": "sha256:" + digest(req.data)}
            self.assets[identity] = req.data
            release["assets"].append(asset)
            if self.fault == "upload" and name == "NOTICE":
                raise TimeoutError
            return io.BytesIO(json.dumps(asset).encode())

        assert url.netloc == "api.github.com"
        if method == "GET" and path.startswith("releases/assets/"):
            identity = int(path.split("/")[-1])
            self.readbacks.append(identity)
            if self.fault == "head":
                self.head = "c" * 40
            return io.BytesIO(b"changed" if self.fault == "readback" else self.assets[identity])
        if method == "GET" and url.path == prefix.rstrip("/"):
            data = {"default_branch": "main"}
        elif method == "GET" and path == "git/ref/heads/main":
            data = {"object": {"sha": self.head}}
        elif method == "GET" and path.startswith("git/matching-refs/tags/"):
            data = [{"ref": "refs/tags/" + tag, "object": {"sha": sha, "type": "commit"}}
                    for tag, sha in self.tags.items() if tag.startswith(path.split("/")[-1])]
        elif method == "GET" and path == "releases":
            data = list(self.releases.values())
        elif method == "GET" and path.startswith("releases/"):
            data = self.releases[int(path.split("/")[1])]
            if path.endswith("/assets"):
                data = data["assets"]
            elif self.fault == "edited":
                data["body"] = "changed"
            elif self.fault == "extra":
                data["assets"].append({"name": "extra.apk"})
        elif method == "POST" and path == "releases":
            data = json.loads(req.data)
            assert data["draft"] and data["target_commitish"] == self.head
            identity = len(self.releases) + 1
            data.update(id=identity, assets=[])
            self.releases[identity] = data
        elif method == "PATCH" and path.startswith("releases/"):
            data = self.releases[int(path.split("/")[1])]
            update = json.loads(req.data)
            assert data["draft"] and not update["draft"] and not update["prerelease"]
            assert update["make_latest"] == "true" and update["tag_name"] not in self.tags
            assert all(a["id"] in self.readbacks for a in data["assets"])
            if self.fault == "promotion":
                raise TimeoutError
            data.update(update, published_at="2026-01-01T00:00:00Z")
            self.tags[data["tag_name"]] = data["target_commitish"]
            if self.fault == "lost":
                raise TimeoutError
        else:
            raise AssertionError(f"Unexpected API mutation {method} {path}")
        return io.BytesIO(json.dumps(data).encode())


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.api = GitHub()
        self.enterContext(patch.object(publisher, "build_opener", return_value=self.api))
        self.enterContext(patch("urllib.request.build_opener", return_value=self.api))
        self.enterContext(patch.dict(os.environ, {
            "GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": REPO, "GITHUB_SHA": RECIPE,
            "GITHUB_REF": "refs/heads/main", "GITHUB_EVENT_NAME": "schedule", "GITHUB_RUN_ID": "27",
            "GITHUB_RUN_ATTEMPT": "1", "GH_TOKEN": "placeholder",
        }))
        self.config = {
            "repository": publisher.UPSTREAM, "applicationId": "io.example.community",
            "public_config": {"NODE_ENV": "production"},
            "certificateSha256": "d" * 64, "stable": {
                "sha": SHA, "ref": "refs/tags/mobile-v1.2.3", "version": "1.2.3", "evidence": "fixture",
            },
        }
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.build()

    def build(self, code=1, **changes):
        apk = b"synthetic release bytes"
        comparison = f"commit/{SHA}" if code == 1 else f"compare/{SHA}...{SHA}"
        info = {
            **self.config, **self.config["stable"], "channel": "stable", "files": [],
            "compare_url": f"https://github.com/{publisher.UPSTREAM}/{comparison}",
            "version_code": code, "recipe_sha": self.api.head, "apk_sha256": digest(apk),
            "run_url": f"https://github.com/{REPO}/actions/runs/27",
            "tests": {"upstream": "passed", "emulator": "passed", "signed_apk": "passed"},
            "tools": {"fixture": True}, "abi": ["arm64-v8a"], "patches": ["fixture"],
            **changes,
        }
        assets = {
            "build-info.json": json.dumps(info).encode(), "LICENSE": b"license", "NOTICE": b"notice",
            f"salmon-wallet-community-android-1.2.3-{SHA[:12]}.apk": apk, "sbom.cdx.json": b"{}",
        }
        for name, content in assets.items():
            (self.directory / name).write_bytes(content)
        (self.directory / "SHA256SUMS.txt").write_text(
            "".join(f"{digest(content)}  {name}\n" for name, content in assets.items()))

    def publish(self):
        return publisher.publish(self.directory, self.config)

    def test_token_does_not_follow_storage_redirects(self):
        handler = publisher.AssetRedirect()
        with patch.object(self.api, "open", return_value=io.BytesIO(b"asset")) as fetch:
            publisher.request(REPO, "releases/assets/123")
        request = fetch.call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer placeholder")
        forwarded = handler.redirect_request(request, None, 302, "", {},
                                             "https://release-assets.githubusercontent.com/asset")
        self.assertIsNone(forwarded.get_header("Authorization"))
        with self.assertRaises(ValueError):
            handler.redirect_request(request, None, 302, "", {}, "https://example.org/asset")

    def test_promote_once(self):
        tag = self.publish()
        self.assertEqual(tag, f"android-v1.2.3-{SHA[:12]}-r{RECIPE[:12]}-c1")
        self.assertEqual(self.api.tags, {tag: RECIPE})
        self.assertIn("非官方", self.api.releases[1]["body"])
        self.assertEqual(len(self.api.readbacks), 6)
        self.assertEqual(self.publish(), tag)
        self.assertEqual(len(self.api.releases), 1)
        self.api.tags[tag] = "f" * 40
        with self.assertRaisesRegex(ValueError, "moved"):
            self.publish()

    def test_uncertain_promotion_response_is_idempotent(self):
        self.api.fault = "lost"
        with self.assertRaises(RuntimeError):
            self.publish()
        self.assertIn(self.publish(), self.api.tags)
        self.assertEqual(len(self.api.releases), 1)

    def test_previous_release_survives_upload_failure_and_retry(self):
        first = self.publish()
        original = json.dumps(self.api.releases[1])
        self.api.head = os.environ["GITHUB_SHA"] = "f" * 40
        self.build(code=1)
        with self.assertRaisesRegex(ValueError, "history changed"):
            self.publish()
        self.build(code=2)
        self.api.fault = "upload"
        with self.assertRaises(RuntimeError):
            self.publish()
        self.assertTrue(self.api.releases[2]["draft"])
        self.assertEqual(self.api.tags, {first: RECIPE})
        self.api.fault = None
        os.environ["GITHUB_RUN_ATTEMPT"] = "2"
        self.assertTrue(self.publish().endswith("-c2"))
        self.assertEqual(json.dumps(self.api.releases[1]), original)
        self.assertEqual(len(self.api.tags), 2)

    def test_abort_before_promotion(self):
        for fault in ("readback", "head", "edited", "extra", "promotion"):
            with self.subTest(fault=fault):
                self.api.__init__()
                self.api.fault = fault
                with self.assertRaises((ValueError, RuntimeError)):
                    self.publish()
                self.assertFalse(self.api.tags)
                self.assertTrue(self.api.releases[1]["draft"])

    def test_fail_closed_before_draft(self):
        for change in ({"channel": "development"}, {"recipe_sha": "c" * 40},
                       {"certificateSha256": "0" * 64}, {"run_url": "foreign"},
                       {"apk_sha256": "1" * 64}, {"compare_url": "injected"},
                       {"public_config": {"NODE_ENV": "staging"}}, {"abi": ["x86"]},
                       {"tests": {"upstream": "passed", "emulator": "failed", "signed_apk": "passed"}}):
            with self.subTest(change=change):
                self.build(**change)
                with self.assertRaises(ValueError):
                    self.publish()
        self.build()
        for env in ({"GITHUB_EVENT_NAME": "pull_request"}, {"GITHUB_REPOSITORY": publisher.UPSTREAM},
                    {"GH_TOKEN": ""}, {"GITHUB_REF": "refs/heads/untrusted"}):
            with patch.dict(os.environ, env), self.assertRaises(ValueError):
                self.publish()
        with patch.dict(self.config, stable=None):
            with self.assertRaises(ValueError):
                self.publish()
        (self.directory / "NOTICE").write_text("changed")
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.publish()
        self.assertFalse(self.api.releases)
