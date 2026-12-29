import base64
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from openwiim_lab import maintenance as m
from openwiim_lab.app import create_app


def git(root,*args):
    return subprocess.check_output(['git','-C',str(root),*args],stderr=subprocess.DEVNULL,text=True).strip()


class MaintenanceTests(unittest.TestCase):
    def test_literal_search_tail_and_bounds(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'service.log'
            p.write_text('ERR [42]\nelse\nerr [42]\nERR [42] '+('x'*3000)+'\n')
            r=m.log_tail(p,'[42]',2)
            self.assertEqual(r['matches'],3)
            self.assertEqual(len(r['lines']),2)
            self.assertTrue(r['truncated'])
            self.assertTrue(r['lines'][-1].endswith('[line truncated]'))
            with self.assertRaises(ValueError):m.log_tail(p,'x',1001)
            q=p.with_name('symlink');q.symlink_to(p)
            with self.assertRaises(FileNotFoundError):m.log_tail(q)
            cfg=m.uvicorn_log_config(p)
            self.assertEqual(cfg['handlers']['local']['backupCount'],3)
            self.assertEqual(p.stat().st_mode & 0o777,0o600)

    def test_local_fast_forward_dependency_and_dirty_guards(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            git(root,'init','-b','main');git(root,'config','user.email','test@example.invalid');git(root,'config','user.name','Local test')
            git(root,'remote','add','origin',m.ORIGIN)
            (root/'app.py').write_text('one\n');git(root,'add','app.py');git(root,'commit','-m','base');base=git(root,'rev-parse','HEAD')
            (root/'app.py').write_text('two\n');git(root,'commit','-am','next');next=git(root,'rev-parse','HEAD')
            (root/'requirements.txt').write_text('changed\n');git(root,'add','requirements.txt');git(root,'commit','-m','deps');deps=git(root,'rev-parse','HEAD')
            git(root,'reset','--hard',base)
            with patch('openwiim_lab.maintenance.os.geteuid',return_value=1000):u=m.Updater(root,True)
            with patch.object(u,'fetch',return_value=deps):
                self.assertEqual(u.check()['state'],'manual_dependencies')
                with self.assertRaises(ValueError):u.apply(deps)
            with patch.object(u,'fetch',return_value=next):
                self.assertEqual(u.check()['state'],'available')
                with self.assertRaises(ValueError):u.apply('f'*40)
                (root/'app.py').write_text('dirty\n')
                with self.assertRaises(ValueError):u.check()
                git(root,'checkout','--','app.py')
                self.assertEqual(u.apply(next)['state'],'restart_pending')
                self.assertEqual(u.head(),next)
            git(root,'remote','set-url','origin','https://example.invalid/another')
            with self.assertRaises(ValueError):u.check()

    def test_master_fixed_branch_fast_forward(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            git(root,'init','-b','experiment/master-v2')
            git(root,'config','user.email','test@example.invalid')
            git(root,'config','user.name','Local test')
            git(root,'remote','add','origin',m.ORIGIN)
            (root/'master.py').write_text('one')
            git(root,'add','master.py');git(root,'commit','-m','base')
            base=git(root,'rev-parse','HEAD')
            (root/'master.py').write_text('two')
            git(root,'commit','-am','next');candidate=git(root,'rev-parse','HEAD')
            git(root,'reset','--hard',base)
            with patch('openwiim_lab.maintenance.os.geteuid',return_value=1000):
                master=m.Updater(root,True,branch='experiment/master-v2')
                lab=m.Updater(root,True)
            self.assertEqual(master.preflight(),base)
            with self.assertRaises(ValueError):lab.preflight()
            with self.assertRaises(ValueError):m.Updater(root,True,branch='arbitrary')
            with patch.object(master,'fetch',return_value=candidate):
                self.assertEqual(master.check()['state'],'available')
                with self.assertRaises(ValueError):master.apply('f'*40)
                self.assertEqual(master.apply(candidate)['state'],'updated')
                self.assertEqual(master.head(),candidate)
            with patch.object(master,'git',side_effect=['',candidate]) as call:
                self.assertEqual(master.fetch(),candidate)
                self.assertIn('refs/heads/experiment/master-v2',call.call_args_list[0].args)

    def test_authenticated_log_endpoints_and_update_gating(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{'OPENWIIM_PASSWORD':'test-pw','OPENWIIM_SELF_UPDATE':'1'}),patch('openwiim_lab.maintenance.os.geteuid',return_value=1000):
            root=Path(d);(root/'service.log').write_text('hello\nERROR log\n')
            rid='a'*32;run=root/'audio-tests'/rid;run.mkdir(parents=True)
            (run/'state.json').write_text('{"status":"completed"}')
            (run/'sender.log').write_text('sender test\n')
            header={'Authorization':'Basic '+base64.b64encode(b'lab:test-pw').decode()}
            with TestClient(create_app(root/'lab.sqlite3')) as client:
                self.assertEqual(client.get('/api/system/log').status_code,401)
                self.assertEqual(client.get('/api/system/log?q=error',headers=header).json()['lines'],['ERROR log'])
                self.assertEqual(client.get('/api/system/log?limit=1001',headers=header).status_code,400)
                self.assertEqual(client.get(f'/api/audio-tests/runs/{rid}/logs/sender.log',headers=header).json()['lines'],['sender test'])
                self.assertEqual(client.get(f'/api/audio-tests/runs/{rid}/logs/state.json',headers=header).status_code,404)
                self.assertEqual(client.post('/api/system/update',json={'revision':'a'*40,'confirm':False},headers=header).status_code,403)
                self.assertEqual(client.post('/api/system/check',headers={**header,'Origin':'https://example.com'},json={}).status_code,403)
                with patch.object(m.Updater,'check',return_value={'state':'available','candidate':'a'*40,'can_update':True}):
                    self.assertTrue(client.post('/api/system/check',headers=header,json={}).json()['can_update'])
                self.assertEqual(client.post('/api/system/master/check',json={}).status_code,401)
                self.assertEqual(client.post('/api/system/master/update',json={'revision':'a'*40,'confirm':False},headers=header).status_code,403)
                self.assertEqual(client.get('/api/system/status',headers=header).json()['master']['target_branch'],'experiment/master-v2')
                with patch.object(m.Updater,'apply',autospec=True,
                                  side_effect=lambda u,r: {'state':'updated','head':r,'branch':u.branch}),patch.object(m,'request_restart') as restart:
                    r=client.post('/api/system/master/update',json={'revision':'a'*40,'confirm':True},headers=header)
                    self.assertEqual(r.json()['branch'],'experiment/master-v2')
                    self.assertEqual(r.json()['state'],'updated')
                    restart.assert_not_called()
                    self.assertEqual(client.post('/api/system/master/update',json={'revision':'a'*40,'confirm':True},headers=header).status_code,200)
                with patch.object(m.Updater,'apply',return_value={'state':'restart_pending','head':'a'*40,'instance':'test'}),patch.object(m,'request_restart'):
                    r=client.post('/api/system/update',json={'revision':'a'*40,'confirm':True},headers=header)
                    self.assertEqual(r.status_code,200)
                    self.assertEqual(client.post('/api/system/check',json={},headers=header).status_code,409)
