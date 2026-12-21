"""No wallet/address/credentials. Read only cluster identity and public API policy evidence."""
import json
import re
import time
import urllib.request
from html.parser import HTMLParser


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hide = False
        self.output = []

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.hide = True

    def handle_endtag(self, tag):
        if tag in ('script', 'style'):
            self.hide = False

    def handle_data(self, data):
        if not self.hide:
            self.output.append(data)


def read(url, body=None):
    headers = {'Accept': 'application/json' if body else '*/*'}
    if body:
        headers['Content-Type'] = 'application/json'
    with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=headers), timeout=12) as r:
        return r.read(3000000).decode('utf-8')


errors = []
for provider in ('api.mainnet-beta.solana.com', 'api.devnet.solana.com', 'api.testnet.solana.com',
                 'blockstream.info/api', 'blockstream.info/testnet/api', 'mempool.space/api', 'mempool.space/testnet/api'):
    url = 'https://' + provider
    try:
        start = time.monotonic()
        if provider.endswith('solana.com'):
            value = json.loads(read(url, b'{"jsonrpc":"2.0","id":1,"method":"getGenesisHash"}'))['result']
        else:
            value = read(url+'/block-height/0').strip()
        if not re.fullmatch('[A-Za-z0-9]{32,64}', value):
            raise ValueError()
        print('READ', provider, value, round((time.monotonic()-start)*1000), 'ms')
    except Exception as exc:
        errors.append(provider)
        print('UNAVAILABLE', provider, type(exc).__name__, getattr(exc,'code',''))
for url in ('https://dev.jup.ag/docs/api-setup', 'https://dev.jup.ag/docs/api-rate-limit',
            'https://dev.jup.ag/docs/legal/sdk-api-license-agreement', 'https://docs.coingecko.com/reference/authentication',
            'https://docs.coingecko.com/reference/common-errors-rate-limit', 'https://www.coingecko.com/en/api/pricing', 'https://support.coingecko.com/hc/en-us/articles/4538809413433-What-is-your-API-s-commercial-use-license'):
    try:
        parser = Text()
        parser.feed(read(url))
        data = re.sub(r'\s+', ' ', ' '.join(parser.output))
        print('DOCUMENT', url, len(data))
        for match in list(re.finditer(r'(.{0,45}(?:requests? per|per minute|api key|attribution|redistribut|license|commercial|keyless).{0,110})', data, re.I))[:12]:
            print('  evidence', re.sub('[^a-zA-Z0-9 .,/()-]', '', match[0]))
    except Exception as exc:
        print('DOC UNAVAILABLE',url,type(exc).__name__,getattr(exc,'code',''))
if errors:
    raise SystemExit('Unavailable providers: '+', '.join(errors))
