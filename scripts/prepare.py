"""Fail on production-profile or toolchain drift, then apply only reviewed build changes."""
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from direct_lock import verify as verify_source
from releases import VERSION, MAX_CODE, require, checked_sha

ROOT = Path(__file__).resolve().parents[1]
POLICY = json.loads((ROOT / "config/upstream.json").read_text())
TOOLS = json.loads((ROOT / "config/toolchain.json").read_text())


def prepare(sha, version, code):
    require(VERSION.fullmatch(version) and 1 <= code <= MAX_CODE, "Invalid release version")
    require(subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() == checked_sha(os.getenv("FORK_SOURCE") or sha),
            "Wrong source commit")
    verify_source(Path.cwd())
    mobile = Path("apps/mobile")
    eas = json.loads((mobile / "eas.json").read_text())["build"]
    require(eas["production-apk"] == {"extends": "production", "android": {"buildType": "apk"}}
            and eas["production"]["channel"] == "production" and eas["production"]["extends"] == "base"
            and eas["production"]["env"] == {"NODE_ENV": "production", "EXPO_NO_DOCTOR": "1",
                "EXPO_DOCTOR_SKIP_DEPENDENCY_VERSION_CHECK": "1", "EXPO_PUBLIC_POWERUPS": "on"}
            and eas["base"] == {k: TOOLS[k] for k in ("node", "pnpm")}, "Review EAS profile change")
    modules = Path("node_modules")
    for pkg in ("react-native", "expo"):
        require(json.loads((modules / pkg / "package.json").read_text())["version"] == TOOLS[pkg],
                f"Review new {pkg} version")
    catalog = tomllib.loads((modules / "react-native/gradle/libs.versions.toml").read_text())["versions"]
    for key in ("minSdk", "targetSdk", "compileSdk", "ndkVersion", "buildTools", "agp"):
        require(catalog[key] == TOOLS[key], f"Review Android setting {key}")
    require(f'?: "{TOOLS["cmake"]}"' in (modules / "react-native/ReactAndroid/build.gradle.kts").read_text(),
            "Review CMake version")
    api = Path("packages/shared/src/api/config.ts").read_text()
    public = POLICY["public_config"]
    require(public["EXPO_PUBLIC_SALMON_ENV"] == "production" and public["NODE_ENV"] == "production"
            and public["EXPO_PUBLIC_POWERUPS"] == "on"
            and public["EXPO_PUBLIC_ANALYTICS_URL"] == public["EXPO_PUBLIC_API_URL"], "Invalid production profile")
    if os.getenv("FORK_SOURCE"):
        require("{ local: '', staging: '', production: '' }" in api and "const STATIC_API_URLS = API_URLS;" in api
                and "https://" not in api, "Review changed direct API policy")
    else:
        for key in ("EXPO_PUBLIC_API_URL", "EXPO_PUBLIC_STATIC_API_URL"):
            url = public[key]
            require(url.startswith("https://") and f"production: '{url}'" in api
                    and not re.search(r"localhost|staging|testnet|devnet|127\.0\.", url, re.I),
                    f"Unconfirmed endpoint: {key}")
    require(not (mobile / "android").exists(), "Use a fresh CNG checkout")
    if os.getenv("FORK_SOURCE"):
        preview = json.loads((ROOT / "config/mwa-test.json").read_text())
        package = preview["applicationId"]
        require(os.environ["CHANNEL"] == "mwa-test" and os.environ["MWA_AUTOMATIC"] == "true"
                and code >= 11 and not os.environ.get("FORK_ORIGINAL")
                and (sha, version, str(code)) == tuple(os.environ[k] for k in ("PIN", "VERSION", "CODE"))
                and package == POLICY["applicationId"] + ".mwatest", "Wrong fork inputs")
        config = mobile / "app.json"
        document = json.loads(config.read_text())
        require(document["expo"]["name"] == preview["label"], "Unexpected wallet name")
        document["expo"]["android"]["versionCode"] = code
        config.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n")
        services = Path("packages/shared/src/api/services")
        require(not (services / "store-release.ts").exists()
                and "store-release" not in (services / "index.ts").read_text()
                and "useStoreUpdateGate" not in (mobile / "app/_layout.tsx").read_text(),
                "Reintroduced store update service")
        public = {k: v for k, v in public.items() if k not in {
            "EXPO_PUBLIC_API_URL", "EXPO_PUBLIC_STATIC_API_URL", "EXPO_PUBLIC_ANALYTICS_URL"}}
    else:
        patch = (ROOT / "patches/01-community.patch").read_text()
        patch = patch.replace('     "version": "1.5.0",', f'     "version": "{version}",')
        patch = patch.replace('+      "versionCode": 1,', f'+      "versionCode": {code},')
        subprocess.run(["git", "apply", "--whitespace=error", "-"], input=patch, text=True, check=True)
        package = POLICY["applicationId"]
        if os.environ.get("CHANNEL") == "mwa-test":
            preview = json.loads((ROOT / "config/mwa-test.json").read_text())
            require(preview["repository"] == POLICY["repository"]
                    and preview["applicationId"] == package + ".mwatest", "Wrong MWA test identity")
            if os.environ.get("MWA_AUTOMATIC") == "true":
                policy = json.loads((ROOT / "config/mwa-signer.json").read_text())
                require(policy["applicationId"] == preview["applicationId"]
                        and code >= policy["lastSignedCode"]
                        and (sha, version, str(code)) == tuple(os.environ[key] for key in ("PIN", "VERSION", "CODE")),
                        "Wrong MWA tracking inputs")
                # Never alter the frozen pre-selector c3/c4 preview or the c5 baseline.
                if code >= 6:
                    subprocess.run(["git", "apply", "--whitespace=error",
                                    ROOT / "patches/mwa/04-seed-length.patch"], check=True)
                if code >= 7:
                    subprocess.run(["git", "apply", "--whitespace=error",
                                    ROOT / "patches/mwa/05-direct-rpc.patch"], check=True)
                    subprocess.run(["git", "apply", "--whitespace=error",
                                    ROOT / "patches/mwa/07-direct-recovery.patch"], check=True)
                    if code >= 9:
                        subprocess.run(["git", "apply", "--whitespace=error",
                                        ROOT / "patches/mwa/08-android-access.patch"], check=True)
                    if code >= 10:
                        subprocess.run(["git", "apply", "--whitespace=error",
                                        ROOT / "patches/mwa/09-return-grace.patch"], check=True)
                    # Expo bundles shared barrel exports even if the app never calls the hook.
                    # Reject a reintroduced store client before prebuild. The APK scan below
                    # independently rejects its endpoint in the compiled application.
                    services = Path("packages/shared/src/api/services")
                    require(not (services / "store-release.ts").exists()
                            and "store-release" not in (services / "index.ts").read_text()
                            and "useStoreUpdateGate" not in (mobile / "app/_layout.tsx").read_text(),
                            "The direct wallet must not load the store update service")
                    public = {k: v for k, v in public.items() if k not in {
                        "EXPO_PUBLIC_API_URL", "EXPO_PUBLIC_STATIC_API_URL", "EXPO_PUBLIC_ANALYTICS_URL"}}
            else:
                require(preview["sha"] == sha and preview["version"] == version
                        and preview["versionCode"] == code and preview["upgradeVersionCode"] == code + 1 <= MAX_CODE,
                        "Wrong manual MWA test pin")
            override = (ROOT / "tests/mwa/identity.patch").read_text().replace(
                '       "versionCode": 1,', f'       "versionCode": {code},')
            subprocess.run(["git", "apply", "--whitespace=error", "-"], input=override, text=True, check=True)
            package = preview["applicationId"]
            require(json.loads((mobile / "app.json").read_text())["expo"]["name"] == preview["label"],
                    "Incorrect MWA test label")
    app = json.loads((mobile / "app.json").read_text())["expo"]
    require(app["version"] == version and app["android"]["versionCode"] == code
            and app["android"]["package"] == package
            and app["updates"] == {"enabled": False} and "eas" not in app["extra"]
            and "owner" not in app, "Community patch did not apply as expected")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("EXPO_", "VITE_", "EAS_"))}
    env.update(public, EXPO_NO_DOTENV="1", EXPO_NO_TELEMETRY="1", CI="true")
    subprocess.run(["pnpm", "exec", "expo", "prebuild", "--platform", "android", "--no-install",
                    "--template", "../../node_modules/expo/template.tgz"], cwd=mobile, env=env, check=True)
    subprocess.run(["git", "apply", "--directory=apps/mobile/android", "--whitespace=error",
                    ROOT / "patches/02-unsigned.patch"], check=True)
    if os.environ.get("CHANNEL") == "mwa-test":
        if os.environ.get("MWA_AUTOMATIC") == "true" and code >= 10:
            activity = mobile / "android/app/src/main/java" / package.replace(".", "/") / "MainActivity.kt"
            source = activity.read_text()
            require(all(fragment in source for fragment in (
                "watchScreen()", "ACTION_SCREEN_OFF", "salmonAndroidLock",
                "elapsedRealtime() + 15_000L", "elapsedRealtime() >= returnDeadline"
            )), "Expected the Android lock guard in the generated launcher")
        subprocess.run(["git", "apply", "--directory=apps/mobile/android", "--whitespace=error",
                        ROOT / "patches/mwa/03-r8.patch"], check=True)
    subprocess.run([ROOT / "scripts/assemble.sh", version, str(code)], env=env, check=True)


if __name__ == "__main__":
    prepare(sys.argv[1], sys.argv[2], int(sys.argv[3]))
