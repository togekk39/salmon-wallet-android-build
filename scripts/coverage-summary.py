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
