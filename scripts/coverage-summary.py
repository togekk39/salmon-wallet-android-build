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

# A suite may terminate without a V8 stack, before Jest invokes any test.
# Only report fixed terms and filename matches in the public source and lock.
packages = set(re.findall(r"^  '?(?:/)?([@a-z0-9._/-]+)@[0-9]", (root/"pnpm-lock.yaml").read_text(), re.M))
for i,section in enumerate(clean.split("Test suite failed to run")[1:5]):
    detail = section.split("\nFAIL ")[0].split("\nPASS ")[0].split("\n "+chr(0x25cf))[0][:3000]
    prefix = "\n".join(detail.strip().splitlines()[:3])
    print("Jest error number", i+1, "characters",len(prefix), "lines",len(detail.splitlines()))
    for file in sorted(set(re.findall(r"[\w@./()-]+\.[mc]?[jt]sx?",detail)))[:24]:
        if any(folder in file for folder in ("node_modules","/dist/")):
            continue
        rel = file.lstrip("./")
        for candidate in (rel, "apps/mobile/"+rel):
            if candidate in tracked:
                print("Jest module path",candidate)
    modules=[name for name in sorted(packages) if len(name)>=4 and
             ("node_modules/"+name+"/" in detail or "'"+name+"'" in prefix)]
    print("Jest imported modules", *modules[:12])
    labels = ("not","failed","broken","stopped","required","error","invalid","network","module",
              "must","missing","no","node","process","worker","threshold","found","exception",
              "type","line","abort","crypto","secure","url","key","api","backend","production",
              "config","could","undefined","unavailable","memory","unknown","import","jest","is",
              "cache","file","worker","directory","permission","native","storage","web","text",
              "time","null","use","cannot","did","promise","only","test","environment","limit",
              "load","parse","expo","react","TypeScript","javascript","object","require","using",
              "invariant","unsupported","resolve","exceeded","directory","unexpected","entropy",
              "development","init","install","internal","allowed","function","stack","message",
              "runtime","found","global","access","default","maximum","aborted","terminated",
              "lib","mock","exports","address","program","name","value","failed","connect",
              "fetch","custom","range","method","transform","code","please","available",
              "detected","start","loaded","public","supported","generated","used","open",
              "platform","file","timeout","version","enabled","property","implementation",
              "length","integration","dependency","dependencies","initialized","staging",
              "path","expected","packages","installed","library","validation","test","valid",
              "bundle","build","server","mode","app","setting","define","backend","exposed",
              "possible","mismatch","timeout","security","providers","hash","decode","attempt",
              "limit","getRandomValues","unknown","violation","rejected","ENOSPC","ENOENT")
    print("Jest header labels", *(term for term in dict.fromkeys(labels) if re.search(
          r"(?<![a-zA-Z])"+term+r"(?![a-zA-Z])",prefix,re.I)))
