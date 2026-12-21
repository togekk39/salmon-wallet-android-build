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


# Reject a successful response from the wrong chain as well as transport errors.
GENESIS = {
    'solana-mainnet-beta': '5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d',
    'solana-devnet': 'EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG',
    'solana-testnet': '4uhcVJyU9pJkvQyS88uRDiswHXSCkY3zQawwpjk2NsNY',
    'mainnet': '000000000019d6689c085ae165831e934ff763ae46a2a6c172b3f1b60a8ce26f',
    'testnet': '000000000933ea01ad0ee984209779baaec3ced90fa3f408719526f8d77f4943',
}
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
        key = ('solana-' + provider.split('.')[1] if provider.endswith('solana.com')
               else 'testnet' if '/testnet/' in provider else 'mainnet')
        expected = GENESIS[key]
        if value != expected:
            raise ValueError()
        print('READ', provider, value, round((time.monotonic()-start)*1000), 'ms')
    except Exception as exc:
        errors.append(provider)
        print('UNAVAILABLE', provider, type(exc).__name__, getattr(exc,'code',''))
for url in ('https://docs.coingecko.com/llms.txt', 'https://docs.coingecko.com/llms-full.txt',
            'https://support.coingecko.com/api/v2/help_center/en-us/articles/4538809413433.json',
            'https://support.coingecko.com/api/v2/help_center/articles/search.json?query=attribution', 'https://docs.solanamobile.com/llms.txt',
            'https://dev.jup.ag/docs/api-setup', 'https://dev.jup.ag/docs/api-rate-limit',
            'https://dev.jup.ag/docs/legal/sdk-api-license-agreement', 'https://docs.coingecko.com/reference/authentication',
            'https://docs.coingecko.com/reference/common-errors-rate-limit', 'https://brand.coingecko.com/resources/attribution-guide',
            'https://www.coingecko.com/en/api_terms', 'https://www.coingecko.com/en/api/pricing', 'https://support.coingecko.com/hc/en-us/articles/4538809413433-What-is-your-API-s-commercial-use-license'):
    try:
        parser = Text()
        content = read(url)
        if 'help_center/' in url:
            result = json.loads(content)
            articles = [result['article']] if 'article' in result else result['results']
            content = ' '.join(item.get('body','') for item in articles if item.get('result_type','article')=='article')
        parser.feed(content)
        data = re.sub(r'\s+', ' ', ' '.join(parser.output))
        print('DOCUMENT', url, len(data))
        if 'coingecko.com/' in url:
            for match in list(re.finditer(r'(.{0,65}(?:attribution|redistribut|license|commercial use|api_terms|powered by coingecko|terms of use).{0,215})', data, re.I))[:15]:
                print('  attribution', re.sub('[^a-zA-Z0-9 .,/()-]', '', match[0]))
        if 'license-agreement' in url:
            for match in list(re.finditer(r'(?i)\b(?:Licensee (?:shall|may|must)|subject to|provided that|commercial use)[^.;]{12,240}', data))[:12]:
                print('  license', re.sub('[^a-zA-Z0-9 .,/()-]', '', match[0]))
        for match in list(re.finditer(r'(.{0,45}(?:requests? per|per minute|api key|attribution|redistribut|license|commercial|keyless).{0,110})', data, re.I))[:12]:
            print('  evidence', re.sub('[^a-zA-Z0-9 .,/()-]', '', match[0]))
    except Exception as exc:
        print('DOC UNAVAILABLE',url,type(exc).__name__,getattr(exc,'code',''))
if errors:
    raise SystemExit('Unavailable providers: '+', '.join(errors))
