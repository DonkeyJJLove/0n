"""Synthetic scheduler and process snapshots; never touch a registered task."""
from copy import deepcopy
from pathlib import Path
import shlex
import unittest
from unittest.mock import patch

from lion_studio import windows_task_control as task


class WindowsTaskControlTests(unittest.TestCase):
    def setUp(self):
        self.root=Path('/fixture/project');self.work=self.root/'workspace'
        self.exe=Path('/fixture/base/pythonw.exe');self.script=Path('/fixture/profile/studio_owner.py')
        self.cfg={'task_path':'\\Fixture Studio','registration_sha256':'1'*64,'interpreter':str(self.exe),
                  'interpreter_sha256':'2'*64,'supervisor_sha256':'3'*64,'port':18765}
        self.request={'binding_sha':'4'*64,'script':str(self.script)}
        child=self.root/'.venv/Scripts/python.exe';shell=self.root/'run_studio.py'
        command=[str(child),'-B','-u',str(shell),'--no-browser']
        owner=[str(self.exe),'-B',str(self.script),'--target',str(self.root)]
        self.state={'task':self.cfg['task_path'],'xml':'1'*64,'enabled':True,'file_proof':['4'*64,'2'*64,'3'*64],
                    'restart':0,'triggers':[9],'logon':3,'level':0,'multiple':2,'session':1,'principal':'fixture-user','sid':'fixture-user',
                    'actions':[{'kind':0,'exe':str(self.exe),'cwd':str(self.root),'args':shlex.join(owner[1:])}],
                    'record':{'schema':'lion.studio-process-owner/v2','state':'RUNNING','command':command,'owner_pid':20,
                              'child_pid':30,'owner_generation':'win-filetime:2','child_generation':'win-filetime:3'},
                    'owner_birth':'win-filetime:2','child_birth':'win-filetime:3','state':4,'instances':[],
                    'scheduler_pid':10,'scheduler_birth':'win-filetime:1','ports':[{'address':'127.0.0.1','pid':40}],
                    'chain':[]}
        for pid,parent,birth,exe,args in [(40,30,4,'/fixture/base/python.exe',['/fixture/base/python.exe', *command[1:]]),
                                           (30,20,3,child,command),(20,10,2,self.exe,owner)]:
            self.state['chain'].append({'pid':pid,'parent':parent,'birth':f'win-filetime:{birth}','exe':str(exe),
                                        'command':shlex.join(args),'session':1,'owner':'fixture-user'})

    def view(self, state=None, http=True):
        return task._classify(self.cfg,self.request,{'snapshot':state or self.state},self.root,self.work,
                              parse=shlex.split,serve=lambda *args:http)

    def test_running_requires_current_scheduler_parent_even_when_com_hides_instance(self):
        current=self.view();self.assertTrue(current['can_open']);self.assertFalse(current['can_stop']);self.assertEqual(current['pid'],40)
        cases=[('registration',lambda s:s.update(xml='other')),('owner exe digest',lambda s:s['file_proof'].__setitem__(2,'other')),
               ('principal',lambda s:s.update(principal='another')),('session',lambda s:s['chain'][0].update(session=2)),
               ('manual parent',lambda s:s['chain'][-1].update(parent=90)),('reused service pid',lambda s:s.update(scheduler_birth='win-filetime:99')),
               ('owner generation',lambda s:s.update(owner_birth='win-filetime:5')),('child generation',lambda s:s.update(child_birth='win-filetime:8')),
               ('parent pid reused during observation',lambda s:s['chain'][-1].update(birth='win-filetime:1')),
               ('different target',lambda s:s['chain'][-1].update(command=s['chain'][-1]['command']+' --other')),
               ('python lookalike',lambda s:s['chain'][0].update(exe='node.exe')),('different root',lambda s:s['chain'][1].update(command='python elsewhere.py')),
               ('parallel tasks',lambda s:s.update(multiple=0)),('multiple instances',lambda s:s.update(instances=[{},{}])),
               ('foreign listener',lambda s:s['ports'][0].update(pid=70)),('exposed listener',lambda s:s['ports'][0].update(address='0.0.0.0'))]
        for label,change in cases:
            with self.subTest(label=label):
                changed=deepcopy(self.state);change(changed);view=self.view(changed)
                self.assertFalse(view['can_stop'] or view['can_start'] or view['can_open'])
        self.assertFalse(self.view(http=False)['can_stop'])

    def test_manual_instance_is_never_stopped_and_busy_port_is_not_started(self):
        self.state.update(state=3,owner_birth='',child_birth='',chain=[])
        result=self.view();self.assertEqual(result['state'],'STOPPED');self.assertFalse(result['can_stop'] or result['can_start'])
        self.state['ports']=[];self.assertTrue(self.view()['can_start'])
        self.state['owner_birth']='win-filetime:2';self.assertEqual(self.view()['state'],'UNVERIFIED')

    def test_changed_generation_denies_and_stop_waits_for_old_children_and_port(self):
        direct={'state':'RUNNING','pid':40,'generation':'a'*64,'can_stop':True}
        expected=task._bind_direct(self.view(),direct);different={**expected,'generation':'old'}
        self.assertTrue(expected['can_stop'])
        self.assertFalse(task._bind_direct(self.view(),{**direct,'pid':50})['can_stop'])
        with patch.object(task,'_inspect',return_value=(expected,{'action':'inspect'},'snapshot')),patch.object(task,'_native') as native,patch.object(task,'_scope') as scope:
            with self.assertRaisesRegex(ValueError,'TARGET_CHANGED'):
                task.operate_task(self.root,self.work,18765,'stop',different)
            scope.assert_not_called()
            scope.return_value.read.return_value={'generation':direct['generation']}
            with patch.object(task,'inspect_task',side_effect=[expected,{'state':'STOPPED','can_start':False},{'state':'STOPPED','can_start':True}]) as check,patch.object(task,'_old_processes_gone',return_value=True) as gone,patch.object(task.time,'sleep'):
                task.operate_task(self.root,self.work,18765,'stop',expected)
            self.assertEqual(check.call_count,3);gone.assert_called_once_with(expected['processes'])
            scope.return_value.request_cooperative_close.assert_called_once_with(40,direct['generation'])
            native.assert_not_called()

    def test_permission_denied_never_starts_a_direct_fallback(self):
        self.state.update(state=3,owner_birth='',child_birth='',ports=[],chain=[]);expected=self.view()
        with patch.object(task,'_inspect',return_value=(expected,{},'stamp')),patch.object(task,'_native',side_effect=OSError('SCHEDULED_PERMISSION_DENIED')) as native:
            with self.assertRaisesRegex(OSError,'SCHEDULED_PERMISSION_DENIED'):
                task.operate_task(self.root,self.work,18765,'start',expected)
            native.assert_called_once_with({'action':'start','stamp':'stamp'})
