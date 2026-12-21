"""Load the existing integration scenarios via Vitest's TypeScript loader instead of esbuild."""
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[2]
upstream = root / "work/upstream"
# Keep test harness code outside the shared package and its coverage scope.
dest = upstream / "acceptance"
if sys.argv[1:] == ['--types']:
    dest.mkdir()
    source = (root / "tests/chain/esplora.ts").read_text()
    start = source.index("export let evidence: {")
    stop = source.index("\n};\n", start) + 4
    (dest / 'esplora.d.ts').write_text(source[start:stop].replace('export let', 'export declare let'))
    raise SystemExit(0)
if not (dest / 'esplora.d.ts').is_file():
    raise ValueError('Run the Esplora declaration step before measuring')
for name in ("direct/classic", "direct/local", "chain/market", "chain/skr", "chain/derivation",
             "chain/privacy", "chain/esplora"):
    source = (root / f"tests/{name}.ts").read_text()
    file = name.split("/")[-1]
    body = source.replace("../../work/upstream/packages/shared/src/", "../packages/shared/src/")
    body = body.replace("'apps/mobile/assets/images/icon.png'", "'../../apps/mobile/assets/images/icon.png'")
    body = body.replace("process.argv[2]", "process.env.MEASURE_DIR!")
    body = body.replace("process.argv.slice(2)", "[process.env.MEASURE_DIR!, process.env.BTC_TEST_CORE!]")
    # Reject test exceptions in the calling Vitest test. Standalone programs
    # instead print a redacted message and set the process exit code.
    if file in ("skr", "derivation"):
        entry = "main" if file == "skr" else "check"
        body, tail = body.rsplit("\n" + entry + "().catch(", 1)
        if "process.exitCode = 1" not in tail or "assert" in tail:
            raise ValueError("Review standalone error handler")
        body += f"\nawait {entry}();\n"
    if file == "local":
        if not body.endswith("process.exit(0);\n"):
            raise ValueError("Review standalone shutdown")
        body = body.removesuffix("process.exit(0);\n")
    if "process.exit" in body or "process.argv" in body or body.count("assert") != source.count("assert"):
        raise ValueError("Unexpected integration script change")
    (dest / (file + ".ts")).write_text(body)
    if file in ("classic", "esplora"):
        continue  # imported by local.ts and bitcoin.test.ts respectively
    path = upstream / f"packages/shared/src/direct/{file}.acceptance.test.ts"
    with path.open("x") as target:
        target.write(f"""import {{ it }} from 'vitest';
import {{ join }} from 'node:path';
import {{ mkdir, copyFile }} from 'node:fs/promises';

it('real {file} integration', async () => {{
  const folder = join(process.env.MEASURE_ROOT!, '{file}');
  await mkdir(folder);
  for (const name of ['server.crt', 'server.key']) {{
    await copyFile(join(process.env.MEASURE_ROOT!, name), join(folder, name));
  }}
  process.env.MEASURE_DIR = folder;
  await import('../../../../acceptance/{file}');
}}, 420000);
""")
