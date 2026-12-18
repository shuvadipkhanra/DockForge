"""Packaging-only tests; no scientific calls. Run from extracted source."""
import os, sys, tempfile, subprocess, unittest, socket, time, json, signal, hashlib, urllib.request, shutil
from pathlib import Path

APP = Path(__file__).resolve().parents[2]
DIST = APP / 'distribution'
URL = 'http://127.0.0.1:8505/'
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

class PackagingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='GS18A path with spaces ')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        # Exercise the packaged launcher from an isolated copy, never the inventory root.
        self.app = self.root / 'application copy'
        shutil.copytree(APP, self.app)
        self.dist = self.app / 'distribution'
        self.home = self.root / 'home'; self.home.mkdir()
        self.data = self.home / 'desktop data'
        self.ws = self.home / 'separate workspace'
        self.bin = self.root / 'fake bin'; self.bin.mkdir()
        self.marker = self.root / 'browser-opened'
        self.poison = self.root / 'foreign python'; self.poison.mkdir()
        self.foreign = self.root / 'unexpected-import'
        (self.poison / 'sitecustomize.py').write_text(f'from pathlib import Path\nPath({str(self.foreign)!r}).touch()\n')
        (self.bin/'python').write_text('#!/bin/sh\nexit 97\n'); (self.bin/'python').chmod(0o700)
        (self.bin/'xdg-open').write_text('#!/bin/sh\nprintf "%s\\n" "$1" > "$GS18_TEST_BROWSER_MARKER"\n'); (self.bin/'xdg-open').chmod(0o700)
        self.env = dict(os.environ, HOME=str(self.home), XDG_DATA_HOME=str(self.data), CONDA_DEFAULT_ENV='gnina-studio', CONDA_PREFIX=sys.prefix,
            PATH=str(self.bin)+os.pathsep+os.environ['PATH'], PYTHONPATH=str(self.poison), PYTHONHOME=str(self.poison), PYTHONUSERBASE=str(self.poison), GS18_TEST_BROWSER_MARKER=str(self.marker))
        self.env.pop('GNINA_STUDIO_ENGINE_ENABLED',None)
        self.desktop = self.data/'applications'/'gnina-studio-review.desktop'
    def install(self, *args):
        return subprocess.run(['bash',str(self.dist/'install-desktop.sh'),*map(str,args)],env=self.env,capture_output=True,text=True,timeout=10)
    def launch(self, workspace):
        return subprocess.Popen(['bash',str(self.dist/'launch-review.sh'),sys.prefix,str(workspace)],env=self.env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    def stop(self,p):
        if p.poll() is None:
            p.send_signal(signal.SIGTERM)
        out,_=p.communicate(timeout=20)
        return out
    def request(self,path,method='GET',data=None):
        req=urllib.request.Request(URL+path,method=method,data=None if data is None else json.dumps(data).encode(),headers={'Content-Type':'application/json','X-Studio-Request':'review-project'})
        with OPENER.open(req,timeout=2) as r: return r.read()
    def ready(self,p):
        for _ in range(180):
            if p.poll() is not None: self.fail('Launcher exited: '+p.communicate()[0])
            if self.marker.exists():
                h=json.loads(self.request('api/v1/health')); self.assertEqual(h,dict(status='healthy',application='GNINA Studio',version='1.2.1.dev0',mode='review',engine_execution=False)); return
            time.sleep(.1)
        self.fail('Browser opener not called')
    def test_desktop_entry_spaces_and_no_overwrite(self):
        self.ws.mkdir(); sentinel=self.ws/'keep.txt'; sentinel.write_bytes(b'existing inert data')
        r=self.install(self.ws); self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        text=self.desktop.read_text(); self.assertIn('Exec=/bin/bash "'+str(self.dist/'launch-review.sh')+'" "'+sys.prefix+'" "'+str(self.ws)+'"',text)
        self.assertIn('Name=GNINA Studio 1.2.1.dev0 (Review)',text); self.assertIn('Icon='+str(self.app/'frontend/favicon.svg'),text); self.assertIn('Terminal=true',text)
        self.assertEqual(sentinel.read_bytes(),b'existing inert data'); self.assertNotEqual(self.install(self.ws).returncode,0); self.assertEqual(self.desktop.read_text(),text)
    def test_default_workspace_separate(self):
        r=self.install(); self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        self.assertTrue((self.data/'gnina-studio'/'workspace').is_dir()); self.assertNotIn(str(self.app/'workspace'),self.desktop.read_text())
    def test_refuse_inside_source_and_link(self):
        self.assertNotEqual(self.install(self.app/'unsafe workspace').returncode,0); self.assertFalse((self.app/'unsafe workspace').exists())
        self.ws.mkdir(); alias=self.home/'alias'; alias.symlink_to(self.ws,target_is_directory=True)
        self.assertNotEqual(self.install(alias).returncode,0); self.assertFalse(self.desktop.exists())
    def test_occupied_port_rejected(self):
        self.ws.mkdir()
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1); s.bind(('127.0.0.1',8505)); s.listen()
            p=self.launch(self.ws); out,_=p.communicate(timeout=10); self.assertNotEqual(p.returncode,0); self.assertIn('Port 8505',out); self.assertFalse(self.marker.exists())
    def test_live_launch_restart_and_preserve(self):
        self.ws.mkdir(); p=self.launch(self.ws)
        try:
            self.ready(p); self.assertEqual(self.marker.read_text().strip(),URL); self.assertFalse(self.foreign.exists())
            asset=self.request('vendor/molstar/molstar.js'); self.assertEqual(hashlib.sha256(asset).digest(),hashlib.sha256((self.app/'vendor/molstar/molstar.js').read_bytes()).digest())
            route='api/v1/projects/1f5c36c1-7e2d-4b4d-8bd9-d22695dc3198'; sample={'id':route.split('/')[-1],'name':'Inert notes','files':[{'id':'a','name':'notes.txt','role':'artifact','data':'sample\n','size':7}]}
            self.request(route,'PUT',sample); original=self.request(route)
            second=self.launch(self.ws); out,_=second.communicate(timeout=10); self.assertNotEqual(second.returncode,0); self.assertIn('already running',out)
        finally: out=self.stop(p)
        self.assertEqual(p.returncode,0,out); db=self.ws/'projects.sqlite3'; digest=hashlib.sha256(db.read_bytes()).digest(); self.marker.unlink()
        p=self.launch(self.ws)
        try: self.ready(p); self.assertEqual(self.request(route),original)
        finally: out=self.stop(p)
        self.assertEqual(p.returncode,0,out); self.assertEqual(hashlib.sha256(db.read_bytes()).digest(),digest); self.assertFalse(self.foreign.exists()); self.assertFalse((self.app/'workspace').exists())

if __name__=='__main__': unittest.main(verbosity=2)
