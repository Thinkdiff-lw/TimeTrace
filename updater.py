"""Only the native settings bridge can trigger installation."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import paths
from release_version import VERSION

REPO = 'Thinkdiff-lw/TimeTrace'
LATEST = f'https://api.github.com/repos/{REPO}/releases/latest'
MAX_SIZE = 300 * 1024**2


class Redirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urlsplit(newurl)
        if url.scheme != 'https' or url.netloc not in ('release-assets.githubusercontent.com',
                                                        'objects.githubusercontent.com'):
            raise ValueError('Unexpected redirect')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url):
    return build_opener(Redirects()).open(Request(url, headers={
        'User-Agent': 'TimeTrace-Updater', 'Accept-Encoding': 'identity'}), timeout=20)


def latest():
    with fetch(LATEST) as response:
        release = json.loads(response.read(1024*1024))
    tag = release['tag_name']
    if not re.fullmatch(r'v\d{1,5}\.\d{1,5}\.\d{1,5}', tag, re.ASCII):
        raise ValueError('Unexpected version')
    version = tag[1:]
    if release['draft'] or release['prerelease'] or tuple(map(int, version.split('.'))) <= tuple(map(int, VERSION.split('.'))):
        return None
    name = f'TimeTrace-Setup-{version}.exe'
    url = f'https://github.com/{REPO}/releases/download/{tag}/{name}'
    asset, = [a for a in release['assets'] if a['name'] == name]
    if (asset['browser_download_url'] != url or asset['state'] != 'uploaded'
            or not 0 < asset['size'] <= MAX_SIZE
            or not re.fullmatch('sha256:[a-f0-9]{64}', asset.get('digest') or '')):
        raise ValueError('Unverified installer')
    return dict(version=version, size=asset['size'], notes=(release.get('body') or '')[:3000],
                digest=asset['digest'][7:], url=url, name=name)


def download(info, folder):
    target = folder / info['name']
    digest = hashlib.sha256()
    with fetch(info['url']) as response, target.open('xb') as out:
        while chunk := response.read(256*1024):
            if out.tell()+len(chunk) > info['size']:
                raise ValueError('Oversized download')
            digest.update(chunk)
            out.write(chunk)
        if out.tell() != info['size'] or digest.hexdigest() != info['digest']:
            raise ValueError('Invalid installer')
    return target


class Updater:
    def __init__(self):
        self.lock = threading.Lock()
        self.offer = None
        self.started = False

    def run(self, action, value, owner):
        if not self.lock.acquire(False):
            return {'status':'busy'}
        try:
            if self.started:
                return {'status':'installing'}
            file = Path(paths.data_dir()) / 'updates.json'
            state = json.loads(file.read_text('utf8')) if file.exists() else {}
            def save():
                temp = file.with_suffix('.tmp')
                temp.write_text(json.dumps(state), encoding='utf8')
                temp.replace(file)
            if action == 'preferences':
                return {'auto':state.get('auto') is True}
            if action == 'auto' and type(value) is bool:
                state['auto'] = value
                save()
                return {'auto':value}
            if action in ('check','daily'):
                now = time.time()
                if action == 'daily' and (not state.get('auto') or 0 <= now-state.get('last',0) < 86400):
                    return {'status':'idle'}
                state['last'] = now
                save()
                self.offer = latest()
                if not self.offer:
                    return {'status':'current'}
                if action == 'daily' and state.get('skip') == self.offer['version']:
                    return {'status':'idle'}
                return {'status':'available', **self.offer}
            if not self.offer or value != self.offer['digest']:
                return {'status':'expired'}
            if action == 'skip':
                state['skip'] = self.offer['version']
                save()
                self.offer = None
                return {'status':'skipped'}
            if action == 'install':
                return self.install(owner)
            return {'status':'expired'}
        except Exception:
            return {'status':'failed'}
        finally:
            self.lock.release()

    def install(self, owner):
        if not getattr(sys,'frozen',False) or Path(sys.executable).name != 'TimeTrace-Desktop.exe':
            return {'status':'desktop'}
        import dashboard
        import work
        def timing():
            return work.call(dashboard.DB_PATH, dict(op='pulse'))['timer']
        if timing():
            return {'status':'timer'}
        folder = Path(tempfile.mkdtemp(prefix='TimeTrace-update-'))
        installer = download(self.offer, folder)
        if timing():
            return {'status':'timer'}
        if owner.stop_event.is_set():
            return {'status':'expired'}
        env = os.environ.copy()
        env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
        process = subprocess.Popen([str(installer), '--update', str(os.getpid())],
                                   cwd=folder, env=env)
        for _ in range(150):
            if process.poll() is not None:
                return {'status':'failed'}
            if (folder/'ready').is_file():
                self.started = True
                threading.Timer(0.5, owner.update_exit).start()
                return {'status':'installing'}
            time.sleep(.1)
        return {'status':'failed'}


updater = Updater()
