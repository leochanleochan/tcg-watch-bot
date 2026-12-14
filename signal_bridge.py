"""Local Signal setup and group-only alert delivery. Account keys stay in LocalAppData."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

ROOT = Path(os.environ['LOCALAPPDATA']) / 'CostcoPokemonWatch'
GROUP_NAME = 'Pokemon TCG Watch Room'


def command(*args):
    java = ROOT / 'jdk-25.0.5.1+2-jre' / 'bin' / 'java.exe'
    libs = ROOT / 'signal-cli-0.14.11' / 'lib' / '*'
    return [str(java), '--enable-native-access=ALL-UNNAMED', '-cp', str(libs),
            'org.asamk.signal.Main', '--data-dir', str(ROOT / 'account'), *args]


def run(*args, message=None, timeout=60):
    result = subprocess.run(command(*args), input=message, text=True, encoding='utf-8',
                            capture_output=True, timeout=timeout,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        # Do not expose account identifiers, message contents, or keys from client output.
        raise RuntimeError(f'Signal client failed (exit {result.returncode}); delivery is unconfirmed.')
    return result.stdout


def status(**values):
    (ROOT / 'link-status.json').write_text(json.dumps(values), encoding='utf-8')


def link():
    sys.path.insert(0, str(ROOT / 'python-libs'))
    import qrcode
    status(state='starting')
    with (ROOT / 'link-errors.log').open('w', encoding='utf-8') as errors:
        proc = subprocess.Popen(command('link', '-n', 'Costco Pokemon Alerts'), stdout=subprocess.PIPE,
                                stderr=errors, text=True, encoding='utf-8',
                                creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            for line in proc.stdout:
                if line.strip().startswith('sgnl://linkdevice?'):
                    qr = ROOT / 'signal-link.png'
                    qrcode.make(line.strip()).save(str(qr))
                    status(state='waiting_for_scan', qr=str(qr))
                    break
            proc.communicate(timeout=180)
            status(state='linked' if proc.returncode == 0 else 'failed', exitCode=proc.returncode)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
                status(state='expired')


def resolve_group():
    # Process group sync without displaying messages or downloading attachments.
    try:
        run('receive', '--timeout', '5', '--ignore-attachments', timeout=45)
    except subprocess.TimeoutExpired:
        # A first sync can keep receiving for longer than the idle timeout.
        # Resolve only an exact, unique group from the data already synced.
        pass
    groups = json.loads(run('--output', 'json', 'listGroups'))
    matches = [g for g in groups if g.get('name') == GROUP_NAME and g.get('isMember', True)]
    if len(matches) != 1:
        raise RuntimeError(f'Expected one joined group named {GROUP_NAME}; found {len(matches)}. No message sent.')
    config = {'groupName': GROUP_NAME, 'groupId': matches[0]['id'], 'testSent': False}
    (ROOT / 'delivery.json').write_text(json.dumps(config), encoding='utf-8')
    print(f'Confirmed group: {GROUP_NAME}')


def deliver(message, test=False):
    config_path = ROOT / 'delivery.json'
    if not config_path.exists():
        raise RuntimeError('Resolve and verify the Signal group first.')
    config = json.loads(config_path.read_text(encoding='utf-8'))
    if config.get('groupName') != GROUP_NAME:
        raise RuntimeError('Unexpected destination; no message sent.')
    if not test and not config.get('testSent'):
        raise RuntimeError('Send and confirm the setup test before enabling queue alerts.')
    if not message.rstrip().endswith('Sent by ChatGPT'):
        message = message.rstrip() + '\n\nSent by ChatGPT'
    run('send', '--group-id', config['groupId'], '--notify-self', '--message-from-stdin', message=message)
    if test:
        config['testSent'] = True
        config['testSentAt'] = datetime.now(timezone.utc).isoformat()
        config_path.write_text(json.dumps(config), encoding='utf-8')
    print('Signal server accepted the message; recipient display is not yet confirmed.')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['version', 'link', 'resolve-group', 'test', 'send'])
    args = parser.parse_args()
    if args.action == 'version':
        print(run('--version').strip())
    elif args.action == 'link':
        link()
    elif args.action == 'resolve-group':
        resolve_group()
    elif args.action == 'test':
        deliver(f'{GROUP_NAME}: Signal alert test. This is a setup test, not a new waiting-room announcement.', test=True)
    else:
        message = sys.stdin.read()
        if not message.strip():
            raise RuntimeError('An alert message is required on standard input.')
        deliver(message)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
