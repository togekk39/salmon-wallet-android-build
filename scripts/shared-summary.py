"""Print numerical results and source filenames only. Never publish raw wallet test output."""
from pathlib import Path
import re
import sys

raw = Path(sys.argv[1]).read_text(errors="replace")
clean = re.sub(r"\x1b\[[0-9;]*m", "", raw)
for suite in sorted(set(re.findall(r"^ FAIL +((?:src/)[A-Za-z0-9/_.-]+\.test\.tsx?)\b", clean, re.M))):
    print("Failed shared test file", suite)
for name, body in re.findall(r"^ *(Test Files|Tests) +([\d a-z|()]+)$", clean, re.M):
    if re.fullmatch(r"\d+ (?:failed|passed|skipped)(?: \| \d+ (?:failed|passed|skipped))* \(\d+\)", body):
        print(name, body)
for row in re.findall(r"^All files\s+\|([ 0-9.|]+)", clean, re.M)[:1]:
    values = re.findall(r"\d+(?:\.\d+)?", row)
    if len(values) == 4:
        print("Coverage % statements, branches, functions, lines", *values)
for reason, pattern in (
    ("coverage threshold missed", r"ERROR: Coverage for"),
    ("worker error", r"Unhandled Error|worker was terminated"),
    ("Vitest and V8 plugin version mismatch", r"Running mixed versions is not supported"),
    ("test timeout", r"Test timed out"),
):
    if re.search(pattern, clean):
        print("Observed", reason)
