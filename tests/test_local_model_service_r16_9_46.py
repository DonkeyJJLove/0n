"""Typed service extension, exact GPU choice and owner lifecycle boundaries."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lion_studio.local_model_service import extend_watch_only_local_model, EXTENSION
from lion_studio.owned_local_model import read_policy, select_device, command, run, SCHEMA
from lion_studio.runtime_bootstrap import current_identity, RuntimeOwnerMismatch


def own_test_file(path):
    """SYSTEM's default file owner may be Administrators. Bind only our fixture."""
    if os.name != 'nt':return
    import ctypes
    from ctypes import wintypes as w
    advapi=ctypes.WinDLL('advapi32',use_last_error=True)
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    advapi.ConvertStringSidToSidW.argtypes=[w.LPCWSTR,ctypes.POINTER(ctypes.c_void_p)]
    advapi.ConvertStringSidToSidW.restype=w.BOOL
    advapi.SetNamedSecurityInfoW.argtypes=[w.LPWSTR,ctypes.c_int,w.DWORD,*([ctypes.c_void_p]*4)]
    advapi.SetNamedSecurityInfoW.restype=w.DWORD
    kernel.LocalFree.argtypes=[ctypes.c_void_p]
    sid=ctypes.c_void_p()
    if not advapi.ConvertStringSidToSidW(current_identity()['id'],ctypes.byref(sid)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        error=advapi.SetNamedSecurityInfoW(str(path),1,1,sid,None,None,None)
        if error:raise ctypes.WinError(error)
    finally:kernel.LocalFree(sid)


class LocalModelServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/'source';self.root.mkdir()
        self.workspace=Path(self.tmp.name)/'workspace';self.workspace.mkdir()
        self.identity=current_identity()
        self.binary=self.root/('llama-server.exe' if os.name=='nt' else 'llama-server')
        self.binary.write_text('controlled non-executable placeholder',encoding='utf-8')
        self.model=self.root/'weights.gguf';self.model.write_bytes(b'controlled weights')
        self.configuration=self.root/'model.json'
        self.policy={'schema':SCHEMA,'owner_identity':self.identity,'host_name':socket.gethostname(),
            'server_path':str(self.binary),'server_sha256':hashlib.sha256(self.binary.read_bytes()).hexdigest(),
            'model_path':str(self.model),'model_sha256':hashlib.sha256(self.model.read_bytes()).hexdigest(),
            'device_name':'NVIDIA GeForce RTX 5090','port':18772,'context_tokens':8192}
        self.configuration.write_text(json.dumps(self.policy),encoding='utf-8')
        own_test_file(self.configuration)

    def test_dynamic_ordinal_uses_exact_name_without_cpu_or_other_gpu_fallback(self):
        listing='Available devices:\n  Vulkan0: AMD Radeon(TM) Graphics (40000 MiB)\n  Vulkan1: NVIDIA GeForce RTX 5090 (32000 MiB)\n'
        self.assertEqual(select_device(listing,self.policy['device_name']),'Vulkan1')
        self.assertEqual(select_device(listing.replace('Vulkan1: NVIDIA','Vulkan4: NVIDIA'),self.policy['device_name']),'Vulkan4')
        for altered in ('Vulkan0: AMD Radeon (40000 MiB)',listing+listing,listing.replace('RTX 5090','RTX 5080')):
            with self.assertRaises(ValueError):select_device(altered,self.policy['device_name'])

    def test_command_is_fixed_loopback_and_keeps_context_and_reasoning_profile(self):
        args=command(self.policy,'Vulkan1')
        self.assertEqual(args[args.index('--host')+1],'127.0.0.1')
        self.assertEqual(args[args.index('--port')+1],'18772')
        self.assertEqual(args[args.index('-c')+1],'8192')
        self.assertEqual(args[args.index('--device')+1],'Vulkan1')
        self.assertEqual(args[args.index('--reasoning-budget')+1],'-1')
        with self.assertRaises(ValueError):command(self.policy,'all;other-command')

    def test_owner_and_schema_are_checked_before_log_or_process_effect(self):
        self.assertEqual(read_policy(self.configuration,self.root,self.workspace)['model_sha256'],self.policy['model_sha256'])
        with patch.dict(os.environ,{},clear=True), self.assertRaisesRegex(ValueError,'LIFETIME_REQUIRED'):
            run(self.configuration,self.root,self.workspace)
        self.assertFalse((self.workspace/'runtime').exists())
        altered={**self.policy,'owner_identity':{'kind':self.identity['kind'],'id':'other-owner'}}
        self.configuration.write_text(json.dumps(altered),encoding='utf-8')
        with self.assertRaises(RuntimeOwnerMismatch):read_policy(self.configuration,self.root,self.workspace)
        for changed in ({'shell':'anything'},{'port':True},{'context_tokens':0},{'model_sha256':'bad'}):
            self.configuration.write_text(json.dumps({**self.policy,**changed}),encoding='utf-8')
            with self.assertRaises(ValueError):read_policy(self.configuration,self.root,self.workspace)

    def extension(self):
        script=self.root/'launcher.py';script.write_text('pass\n',encoding='utf-8')
        sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
        profile={'schema':'lion.studio-runtime-services/v1','profile_id':'local-test',
            'owner_identity':self.identity,'host_name':socket.gethostname(),'enabled':True,
            'autostart':{'enabled':False,'service_ids':[]},'services':[{
                'id':'local_model','name':'Controlled model service','health_url':'http://127.0.0.1:18772/health',
                'dependencies':[],'startup_timeout':90,'start':{'kind':'external_python',
                    'allowed_root':str(self.root),'script':str(script),'script_sha256':sha(script),
                    'interpreter':sys.executable,'interpreter_sha256':sha(Path(sys.executable).resolve()),
                    'cwd':str(self.root),'arguments':[],
                    'source_manifest':[{'path':'launcher.py','sha256':sha(script)}]}}]}
        path=self.root/EXTENSION;path.parent.mkdir(parents=True);path.write_text(json.dumps(profile),encoding='utf-8')
        own_test_file(path)
        return path,profile

    def test_extension_is_read_only_and_preserves_host_profile_and_other_services(self):
        path,extension=self.extension()
        base={'runtime_enabled':True,'profile_id':'host','autostart':{'enabled':True,'service_ids':['gateway']},
            'services':[{'id':'local_model','health_url':'http://127.0.0.1:18772/health','dependencies':[]},
                        {'id':'gateway','health_url':'http://127.0.0.1:8780/health','dependencies':[]}]}
        old=deepcopy(base);before=path.read_bytes()
        result=extend_watch_only_local_model(base,self.workspace,self.root)
        self.assertEqual(base,old);self.assertEqual(path.read_bytes(),before)
        self.assertEqual(result['services'][1],base['services'][1])
        self.assertEqual(result['autostart'],base['autostart'])
        self.assertEqual(result['services'][0]['start']['kind'],'external_python')
        self.assertEqual(list(self.workspace.iterdir()),[])

    def test_custom_starter_disabled_profile_and_different_health_are_not_overwritten(self):
        _,extension=self.extension()
        service={'id':'local_model','health_url':'http://127.0.0.1:18772/health','dependencies':[]}
        for base in ({'runtime_enabled':False,'services':[deepcopy(service)]},
                     {'runtime_enabled':True,'services':[{**service,'start':{'custom':'existing'}}]}):
            self.assertIs(extend_watch_only_local_model(base,self.workspace,self.root),base)
        wrong={'runtime_enabled':True,'services':[{**service,'health_url':'http://127.0.0.1:18773/health'}]}
        with self.assertRaisesRegex(ValueError,'EXTENSION_SCOPE'):
            extend_watch_only_local_model(wrong,self.workspace,self.root)


if __name__=='__main__':unittest.main()
