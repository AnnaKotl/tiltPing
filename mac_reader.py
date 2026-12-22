"""Install or update the hourly, local-only Telegram folder reader on macOS."""

import argparse
import json
import os
import plistlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP = Path.home() / 'Library/Application Support/tiltPing'
LABEL = 'app.tiltping.reader'
PLIST = Path.home() / 'Library/LaunchAgents' / (LABEL + '.plist')
PYTHON = APP / '.venv/bin/python'
DOMAIN = f'gui/{os.getuid()}'
STATE = APP / 'state'


def write(path, data):
    tmp = path.with_suffix(path.suffix + '.new')
    tmp.write_bytes(data)
    tmp.chmod(0o600)
    tmp.replace(path)


def job(synced=None):
    if synced is None:
        synced = (STATE / 'sync.json').exists()
    schedule = [{'Minute': 18}, {'Minute': 48}] if synced else {'Minute': 17}
    return dict(Label=LABEL, ProgramArguments=[str(PYTHON), '-B', str(APP / 'folder_reader.py')],
                WorkingDirectory=str(APP), RunAtLoad=True, StartCalendarInterval=schedule,
                StandardOutPath=str(STATE / 'reader.log'), StandardErrorPath=str(STATE / 'reader.log'),
                ProcessType='Background', Umask=0o077)


def login_env():
    env = os.environ.copy()
    for line in (ROOT / '.env').read_text().splitlines():
        key, _, value = line.partition('=')
        if key.strip().upper() in ('API_ID', 'API_HASH') and value.strip():
            env[key.strip().upper()] = value.strip()
    return env


def prepare():
    APP.mkdir(parents=True, exist_ok=True, mode=0o700)
    STATE.mkdir(exist_ok=True, mode=0o700)
    if not PYTHON.is_file():
        subprocess.run([sys.executable, '-m', 'venv', str(APP / '.venv')], check=True)
    deps = [line for line in (ROOT / 'requirements.txt').read_text().splitlines()
            if line.startswith(('beautifulsoup4==', 'Telethon=='))]
    subprocess.run([str(PYTHON), '-m', 'pip', 'install', '--disable-pip-version-check', *deps], check=True)
    for file in ('monitor.py', 'sites.py', 'batch.py', 'searches.py', 'history.py', 'menu.py', 'owner_sync.py', 'folder_reader.py'):
        write(APP / file, (ROOT / file).read_bytes())
    env = [line for line in (ROOT / '.env').read_text().splitlines()
           if line.startswith(('BOT_TOKEN=', 'CHAT_ID='))]
    write(APP / '.env', ('\n'.join(env) + '\nREAD_GROUPS=0\nREAD_SITES=0\n').encode())
    cfg = json.loads((ROOT / 'watch.json').read_text())
    write(APP / 'watch.json', json.dumps(dict(groups=[], searches=cfg['searches']),
                                          ensure_ascii=False, indent=2).encode())
    print('Local reader prepared. Website settings unchanged.', flush=True)


def loaded(label=LABEL):
    return subprocess.run(['launchctl', 'print', DOMAIN + '/' + label],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def menu_job():
    label = 'app.tiltping.menu'
    log = str(STATE / 'menu.log')
    return dict(Label=label, ProgramArguments=[str(PYTHON), '-B', str(APP / 'menu.py')],
                WorkingDirectory=str(APP), RunAtLoad=True, KeepAlive=True, ThrottleInterval=30,
                StandardOutPath=log, StandardErrorPath=log, ProcessType='Background', Umask=0o077)


def menu_service(enable):
    cfg = menu_job()
    target = DOMAIN + '/' + cfg['Label']
    plist = PLIST.with_name(cfg['Label'] + '.plist')
    if plist.exists() and plistlib.loads(plist.read_bytes()) != cfg:
        raise SystemExit('Unexpected existing menu agent.')
    if enable and (STATE / 'sync.json').exists():
        raise SystemExit('Disable the hosted webhook and reader sync before starting long polling.')
    if enable and not all(p.is_file() for p in (APP / 'menu.py', STATE / 'folder.json', APP / '.env')):
        raise SystemExit('Prepare and connect a folder first.')
    running = loaded(cfg['Label'])
    if enable:
        write(plist, plistlib.dumps(cfg))
        if running:
            subprocess.run(['launchctl', 'kickstart', '-k', target], check=True)
        else:
            subprocess.run(['launchctl', 'bootstrap', DOMAIN, str(plist)], check=True)
    else:
        if running:
            subprocess.run(['launchctl', 'bootout', target], check=True)
        plist.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['prepare', 'connect', 'pause', 'resume', 'status', 'menu-on', 'menu-off'])
    parser.add_argument('folder', nargs='?')
    args = parser.parse_args()
    if args.action in ('menu-on', 'menu-off'):
        menu_service(args.action == 'menu-on')
        return
    if args.action == 'prepare':
        prepare()
        return
    stop = STATE / 'STOP'
    if args.action == 'pause':
        stop.touch()
        print('Paused. In-flight requests may finish.')
        return
    if args.action == 'status':
        print('Authorized config:', (STATE / 'folder.json').is_file(), 'Loaded:', loaded(),
              'Paused:', stop.exists(), 'Menu:', loaded(menu_job()['Label']))
        return
    if args.action == 'connect':
        if not args.folder:
            parser.error('Specify the exact Telegram folder title.')
        if stop.exists():
            raise SystemExit('Paused. Resume before connecting.')
        if not PYTHON.is_file():
            prepare()
        subprocess.run([str(PYTHON), '-B', str(APP / 'folder_reader.py'), '--setup', args.folder],
                       check=True, env=login_env())
    if not (STATE / 'folder.json').is_file():
        raise SystemExit('Connect your folder first.')
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    if PLIST.exists() and plistlib.loads(PLIST.read_bytes()) != job():
        raise SystemExit('Unexpected existing LaunchAgent. Check its settings.')
    stop.unlink(missing_ok=True)
    if loaded():
        subprocess.run(['launchctl', 'kickstart', DOMAIN + '/' + LABEL], check=True)
    else:
        write(PLIST, plistlib.dumps(job()))
        subprocess.run(['launchctl', 'bootstrap', DOMAIN, str(PLIST)], check=True)
    print('Reader schedule:', job()['StartCalendarInterval'], 'Check state/reader.log.')


if __name__ == '__main__':
    os.umask(0o077)
    try:
        main()
    except (subprocess.CalledProcessError, KeyboardInterrupt):
        raise SystemExit('Setup stopped. Check the message above.') from None
