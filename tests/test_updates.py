import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import updater


class Updates(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.service = updater.Updater()
        self.data = b'installer'
        self.digest = hashlib.sha256(self.data).hexdigest()
        name = 'TimeTrace-Setup-9.0.0.exe'
        self.asset = dict(name=name, state='uploaded', size=len(self.data), digest='sha256:'+self.digest,
                          browser_download_url=f'https://github.com/{updater.REPO}/releases/download/v9.0.0/{name}')
        self.release = dict(tag_name='v9.0.0', draft=False, prerelease=False, assets=[self.asset])
        self.enterContext(patch.object(updater.paths, 'data_dir', return_value=str(self.folder)))
        self.fetch = self.enterContext(patch.object(updater, 'fetch', side_effect=lambda url:
            io.BytesIO(json.dumps(self.release).encode() if url == updater.LATEST else self.data)))

    def call(self, action, value=None):
        return self.service.run(action, value, None)

    def test_daily(self):
        self.assertFalse(self.call('preferences')['auto'])
        self.assertEqual(self.call('daily')['status'], 'idle')
        self.fetch.assert_not_called()
        self.call('auto', True)
        self.assertEqual(self.call('daily')['status'], 'available')
        self.assertEqual(self.call('daily')['status'], 'idle')
        self.assertEqual(self.fetch.call_count, 1)
        self.call('skip',self.digest)
        with patch('updater.time.time',return_value=9999999999):
            self.assertEqual(self.call('daily')['status'],'idle')
        self.assertEqual(self.call('check')['status'],'available')
        self.assertEqual(self.call('install','wrong')['status'],'expired')

    def test_current_or_preview(self):
        for key in ['draft','prerelease']:
            self.release[key] = True
            self.assertIsNone(updater.latest())
            self.release[key] = False
        for tag in ['v1.0.0','v'+updater.VERSION]:
            self.release['tag_name'] = tag
            self.assertIsNone(updater.latest())

    def test_invalid_metadata(self):
        for key,value in [('digest',None),('size',0),('browser_download_url','https://example.com/a.exe')]:
            with patch.dict(self.asset,{key:value}):
                self.assertEqual(self.call('check')['status'],'failed')

    def test_download(self):
        info = updater.latest()
        self.assertEqual(updater.download(info,self.folder).read_bytes(),self.data)
        for payload in [b'wronghash',b'',b'too many bytes']:
            self.data = payload
            with self.assertRaises(ValueError):
                updater.download(info,Path(tempfile.mkdtemp()))

    def test_redirect(self):
        for url in ['http://objects.githubusercontent.com/a','https://evil.invalid/b']:
            with self.assertRaises(ValueError):
                updater.Redirects().redirect_request(None,None,302,'',{},url)
