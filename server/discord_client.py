"""Discord channel webhook delivery, with secrets stored only in .private/."""
import argparse
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlparse, urlunparse
from urllib.request import Request, urlopen
from urllib.error import HTTPError

ROOT=Path(__file__).resolve().parent
CONFIG=ROOT/'.private/discord.json'


def validate_url(url):
    parsed=urlparse(url.strip())
    if (parsed.scheme!='https' or parsed.netloc!='discord.com' or parsed.fragment or
            not re.fullmatch(r'/api(?:/v\d+)?/webhooks/\d+/[A-Za-z0-9._-]+',parsed.path)):
        raise ValueError('Expected a Discord HTTPS channel webhook URL; nothing was saved.')
    return urlunparse(('https','discord.com',parsed.path,'','',''))


def save(config):
    CONFIG.parent.mkdir(mode=0o700,exist_ok=True)
    CONFIG.parent.chmod(0o700)
    CONFIG.write_text(json.dumps(config),encoding='utf-8')
    CONFIG.chmod(0o600)


def ready():
    try:
        config=json.loads(CONFIG.read_text())
        validate_url(config['url'])
        return config.get('testAccepted') is True
    except (OSError,ValueError,KeyError):return False


def payload(message):
    if len(message)>2000:raise ValueError('Discord alert exceeds the 2000-character message limit')
    return {'content':message,'username':'TCG Watch Bot','allowed_mentions':{'parse':[]}}


def deliver(message, test=False):
    config=json.loads(CONFIG.read_text())
    url=validate_url(config['url'])
    if not test and not ready():raise RuntimeError('Discord setup test required')
    request=Request(url+'?wait=true',data=json.dumps(payload(message)).encode('utf-8'),
                    headers={'Content-Type':'application/json','User-Agent':'TCGWatch/1.0'},method='POST')
    try:
        with urlopen(request,timeout=20) as response:receipt=json.load(response)
    except HTTPError as error:
        raise RuntimeError(f'Discord rejected the message (HTTP {error.code}); delivery unconfirmed') from None
    except Exception as error:
        raise RuntimeError(f'Discord request failed ({type(error).__name__}); delivery unconfirmed') from None
    if not isinstance(receipt,dict) or not receipt.get('id'):
        raise RuntimeError('Discord did not return a message receipt; delivery unconfirmed')
    if test:
        config['testAccepted']=True
        save(config)
    return True


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('action',choices=['configure','test','send','status'])
    args=parser.parse_args()
    try:
        if args.action=='configure':
            save({'url':validate_url(sys.stdin.read()),'testAccepted':False})
            print('Discord webhook saved privately. Test delivery is still required.')
        elif args.action=='status':print(json.dumps({'discordReady':ready()}))
        elif args.action=='test':
            deliver('SERVER SETUP TEST: TCG drawing and waiting-room alerts can now post to this Discord channel. This is not a live product alert.',test=True)
            print('Discord returned a message receipt for the server setup test.')
        else:
            deliver(sys.stdin.read())
            print('Discord returned a message receipt.')
    except Exception as error:
        print(type(error).__name__+': '+str(error),file=sys.stderr);sys.exit(1)
