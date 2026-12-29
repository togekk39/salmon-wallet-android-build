#!/usr/bin/env bash
# Run from the installed workspace. The shared entry points also import
# extensionless lodash-es modules and named exports from CommonJS packages.
set -euo pipefail
NODE_PATH="$PWD/node_modules" node_modules/.bin/esbuild "$1" --bundle --platform=node --format=esm \
  --banner:js='import { createRequire as _testCreateRequire } from "node:module"; const require = _testCreateRequire(import.meta.url)' \
  --outfile="$2" --log-level=error
