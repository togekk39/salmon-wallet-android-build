"""Public read only. No wallet, transaction submission, keys, signing or execution."""
import base64
import json
import re
import urllib.parse
import urllib.request
import subprocess

def read(url):
    with urllib.request.urlopen(url, timeout=20) as r:
        return r.read(3000000)

docs = read('https://dev.jup.ag/llms.txt').decode()
for line in docs.splitlines():
    if re.search(r'(?i)build swap|swap.*build|license agreement|rate limit|api key',line):
        print('REFERENCE',line[:195])

# Disposable public test address generated entirely on the runner. Discard
# the secret part immediately, before constructing any HTTP request.
pem = subprocess.check_output(['openssl','genpkey','-algorithm','ED25519'])
raw = subprocess.check_output(['openssl','pkey','-pubout','-outform','DER'],input=pem)[-32:]
del pem
alphabet='123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
n=int.from_bytes(raw,'big')
taker=''
while n:
    n,i=divmod(n,58)
    taker=alphabet[i]+taker
taker='1'*(len(raw)-len(raw.lstrip(b'\0')))+taker
for reverse in (False,True):
    mints = ['So11111111111111111111111111111111111111112','EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v']
    if reverse:
        mints.reverse()
    query=urllib.parse.urlencode(dict(inputMint=mints[0],outputMint=mints[1],amount=1000000 if reverse else 10000000,
          slippageBps=50,taker=taker,wrapAndUnwrapSol='false',onlyDirectRoutes='true',maxAccounts=28,dexes='Whirlpool'))
    try:
        resp=json.loads(read('https://api.jup.ag/swap/v2/build?'+query))
        print('SHAPE',','.join(sorted(resp.keys()))[:540])
        for k in ['inAmount','outAmount','otherAmountThreshold','slippageBps','platformFee','swapMode']:
            print('BOUND',k,str(resp.get(k))[:60])
        for k in ('setupInstructions','otherInstructions','computeBudgetInstructions','cleanupInstruction','tipInstruction'):
            print('INSTRUCTIONS',k,len(resp.get(k) or []))
        ix=resp['swapInstruction']
        print('ROUTER',ix['programId'],base64.b64decode(ix['data']).hex()[:190])
        print('ACCOUNTS',len(ix['accounts']), [(i, a['isWritable'],a['isSigner']) for i,a in enumerate(ix['accounts']) if a['pubkey']==taker])
        for i,meta in enumerate(ix['accounts']):
            tag='USER' if meta['pubkey']==taker else meta['pubkey']
            print('META',i,tag,meta['isWritable'],meta['isSigner'])
        print('ROUTE',[(e['swapInfo']['label'],e.get('bps'),e.get('percent')) for e in resp['routePlan']])
    except Exception as e:
        print('UNAVAILABLE',type(e).__name__,getattr(e,'code',''))
