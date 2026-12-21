"""Reduce local test output to validated suite names and numeric coverage."""
from pathlib import Path
import re
import subprocess
import sys

root = Path.cwd()
mobile = root / "apps/mobile"
tracked = frozenset(subprocess.check_output(["git", "ls-files", "apps/mobile"], text=True).splitlines())
raw = Path(sys.argv[1]).read_text(errors="replace")
clean = re.sub(r"\x1b\[[0-9;]*m", "", raw)
for name in re.findall(r"^FAIL\s+([A-Za-z0-9/_.()@-]{1,180}\.test\.tsx?)\b",clean,re.M):
    suite = (mobile / name).relative_to(root).as_posix()
    if suite in tracked:
        print("Failed tracked Jest suite",suite)
for label in ("Test Suites","Tests","Snapshots"):
    match = re.search(r"^" + label + r":\s+([0-9 ,a-z]+) total\b",clean,re.M)
    if match:
        counts = re.findall(r"(\d+) (failed|passed|skipped|todo|total)",match.group(1)+" total")
        print(label, " ".join(n+" "+key for n,key in counts))
for row in re.findall(r"^All files\s+\|([ 0-9.|]+)",clean,re.M)[:1]:
    values=re.findall(r"\d+(?:\.\d+)?",row)
    if len(values)==4:
        print("Coverage % statements, branches, functions, lines", *values)
for error,pattern in (
    ("assertion",r"expect\(received\)"),
    ("module loading",r"Cannot find module"),
    ("test timeout",r"Exceeded timeout|Timed out"),
    ("Jest coverage floor",r"Jest:.*coverage threshold"),
    ("worker interruption",r"A jest worker process|worker was terminated"),
    ("memory exhaustion",r"JavaScript heap out of memory"),
    ("coverage instrumentation",r"Failed to collect coverage"),
):
    if re.search(pattern,clean):
        print("Observed",error)

# Failed module evaluation can occur before any test is run. Never print arbitrary
# exception strings, object values, code snippets, paths or dependency output.
tracked_frames = set()
for row in re.finditer(r"^\s+at .*?(?:\(|\s)([A-Za-z0-9@_./()-]{3,200}\.(?:jsx?|tsx?)):(\d{1,7}):\d+\)?\s*$", clean, re.M):
    name = row[1]
    candidate = (mobile / name).resolve()
    if candidate.is_relative_to(root) and candidate.relative_to(root).as_posix() in tracked:
        frame = (candidate.relative_to(root).as_posix(),row[2])
        if frame not in tracked_frames and len(tracked_frames)<16:
            tracked_frames.add(frame)
            print("Jest application frame", *frame)
for marker in ("SyntaxError","ReferenceError","TypeError","RangeError","URIError","AggregateError",
               "not defined","is not a function","Cannot read properties","not a constructor",
               "invalid hook call","unexpected token","Cannot use import statement","unexpected identifier",
               "not available","not installed","failed to run","Cannot access","Could not locate",
               "No tests found","not supported","Missing","TurboModuleRegistry","expo-modules-core",
               "Cannot find package","not found in","Native module","SecurityError","out-of-scope",
               "must be in","must be defined","Cannot resolve","TextEncoder","webcrypto",
               "crypto.getRandomValues","import.meta","install a polyfill","TextDecoder","localStorage"):
    count=clean.lower().count(marker.lower())
    if count:
        print("Jest diagnostic",marker,count)
