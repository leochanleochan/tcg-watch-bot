"""Signal delivery for the Linux server. Keys are never copied from Windows."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
PRIVATE = ROOT / '.private'
GROUP = 'Pokemon TCG Watch Room'


def prepare():
    PRIVATE.mkdir(mode=0o700, exist_ok=True)
    PRIVATE.chmod(0o700)


def command(*args):
    return [str(ROOT/'runtime/java/bin/java'), '--enable-native-access=ALL-UNNAMED',
            '-cp', str(ROOT/'runtime/signal-cli-0.14.11/lib/*'), 'org.asamk.signal.Main',
            '--data-dir', str(PRIVATE/'signal-account'), *args]


def run(*args, message=None, timeout=60):
    prepare()
    result = subprocess.run(command(*args), input=message, encoding='utf-8',
                            capture_output=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f'Signal command failed, exit {result.returncode}; delivery unconfirmed')
    return result.stdout


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2)+'\n', encoding='utf-8')
    path.chmod(0o600)


def link():
    import qrcode
    prepare()
    status = PRIVATE/'link-status.json'
    write_json(status, {'state':'starting'})
    with (PRIVATE/'link-errors.log').open('w') as errors:
        proc = subprocess.Popen(command('link', '-n', 'TCG Watch Server'),
                                stdout=subprocess.PIPE, stderr=errors, text=True)
        try:
            for line in proc.stdout:
                if line.strip().startswith('sgnl://linkdevice?'):
                    qrcode.make(line.strip()).save(PRIVATE/'signal-link.png')
                    (PRIVATE/'signal-link.png').chmod(0o600)
                    write_json(status, {'state':'waiting_for_scan'})
                    break
            output,_=proc.communicate(timeout=180)
            write_json(status, {'state':'linked' if proc.returncode==0 else 'failed','exitCode':proc.returncode})
            if proc.returncode:
                # Keep diagnostics private; never print pairing material or account identifiers.
                (PRIVATE/'link-result.log').write_text(output or '',encoding='utf-8')
        finally:
            if proc.poll() is None:
                proc.kill(); proc.wait()
                write_json(status, {'state':'expired'})


def resolve():
    try:
        run('receive', '--timeout', '5', '--ignore-attachments', timeout=45)
    except subprocess.TimeoutExpired:
        pass
    groups = json.loads(run('--output','json','listGroups'))
    matches = [g for g in groups if g.get('name')==GROUP and g.get('isMember',True)]
    if len(matches)!=1:
        raise RuntimeError(f'Expected exactly one joined destination group; found {len(matches)}')
    write_json(PRIVATE/'delivery.json', {'groupName':GROUP,'groupId':matches[0]['id'],
                                       'testAccepted':False})
    print('Verified destination: '+GROUP)


def ready():
    try:
        config=json.loads((PRIVATE/'delivery.json').read_text())
        return config.get('groupName')==GROUP and config.get('testAccepted') is True
    except (OSError, ValueError):
        return False


def deliver(message, test=False):
    prepare()
    config=json.loads((PRIVATE/'delivery.json').read_text())
    if config.get('groupName')!=GROUP or (not test and not ready()):
        raise RuntimeError('Signal group setup and test are required')
    if not message.rstrip().endswith('Sent by ChatGPT'):
        message=message.rstrip()+'\n\nSent by ChatGPT'
    run('send','--group-id',config['groupId'],'--notify-self','--message-from-stdin',message=message)
    if test:
        config.update(testAccepted=True, testAcceptedAt=datetime.now(timezone.utc).isoformat())
        write_json(PRIVATE/'delivery.json',config)
    return True


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['version','link','resolve','test','send','status'])
    args=parser.parse_args()
    try:
        if args.action=='version':print(run('--version').strip())
        elif args.action=='link':link()
        elif args.action=='resolve':resolve()
        elif args.action=='status':print(json.dumps({'signalReady':ready()}))
        elif args.action=='test':
            deliver('SERVER SETUP TEST: Pokemon TCG Watch Room alerts can now be sent from the Linux server. This is not a new drawing or waiting-room alert.',test=True)
            print('Signal accepted the server test; phone display unconfirmed.')
        else:
            message=sys.stdin.read()
            if not message.strip():raise ValueError('Message required on stdin')
            deliver(message)
            print('Signal accepted the message; phone display unconfirmed.')
    except Exception as e:
        print(type(e).__name__+': '+str(e),file=sys.stderr)
        sys.exit(1)
