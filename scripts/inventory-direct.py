"""Tracked code and configuration references. Never copy literal URLs, env values or payloads."""
import re
import subprocess
import sys
from pathlib import Path

PATTERNS = {
    'salmon': r'api\.salmonwallet\.io|salmonwallet\.io|execute-api\.|cloudfront\.net|u\.expo\.dev',
    'catalog': r'(?:getNetworks|getNetwork|fetchAndMergeNetworkConfigs|getEnabledNetworkIds|isBackendNetworkEnabled|useAvailableNetworks|useDataAttribution|[Pp]owerupAvailability)\(',
    'client': r'\bapiClient\b|staticApiClient|/v1/|getApiUrl|getStaticApiUrl|getAnalyticsUrl',
    'transport': r'\bfetch\b|\baxios\b|XMLHttpRequest|WebSocket|https?://|\.openURL\(|\.openBrowserAsync\(|URLSession|OkHttp|setMerchantFetch',
    'chain': r'createSolanaRpc|JsonRpcProvider|\.getRpc\(|\.getRpcSubscriptions\(|solanaRpcFor|\.sendTransaction\(|broadcastTransaction|[Rr]elayUrls',
    'env': r'EXPO_PUBLIC_|VITE_|^NODE_ENV|process\.env',
    'updates/background': r'(?i:expo-updates|checkForUpdate|mandatoryUpdate|storeUpdateGate|backgroundfetch|TaskManager|WorkManager|JobService|BackgroundTask|Firebase|NotificationService)',
    'metrics': r'(?i:analytics|trackEvent\(|telemetry|sentry|deviceId|installationId|amplitude|posthog|mixpanel|crashlytics)',
    'media': r'(\buri:|\.prefetch\(|expo-image|Image\.getSize|<WebView)',
}
base = Path(sys.argv[1])
files = subprocess.check_output(['git', 'ls-files', '-z'], cwd=base).decode().split('\0')
print('# Source references at', subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=base, text=True).strip())
print('\nStatic references include comments, documentation strings, and external links. A match is not proof of network traffic.\n')
print('| Source | Groups and line numbers |\n|---|---|')
for f in files:
    if not f.startswith(('apps/mobile/', 'packages/shared/', 'packages/assets/', 'packages/ui/', 'apps/extension/')):
        continue
    if re.search(r'(/(__tests__|test-utils|__mocks__|fixtures|\.maestro|\.playwright)/|\.(test|spec|stories)\.)', f):
        continue
    if Path(f).suffix not in {'.ts','.tsx','.js','.jsx','.cjs','.mjs','.xml','.kt','.java','.json','.swift','.gradle'} and '/.env' not in f:
        continue
    lines = (base/f).read_text().splitlines()
    groups = []
    for k,pattern in PATTERNS.items():
        hits = [str(i) for i,line in enumerate(lines,1) if re.search(pattern,line)]
        if hits:
            groups.append(k+' '+','.join(hits))
    if groups:
        print('| `'+f+'` | '+' · '.join(groups)+' |')
