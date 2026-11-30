"""Cross-file cold-start dependency closure; no model or process launch."""
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from lion_studio.runtime_bootstrap import verify_start,RuntimeProfileError


class LocalModelImportManifestTests(unittest.TestCase):
    def test_every_managed_import_pin_matches_the_released_source(self):
        root=Path(__file__).resolve().parents[1]
        config=json.loads((root/'configs/local-model-service.moon-r16_9_46.json').read_bytes())
        rows=config['services'][0]['start']['source_manifest']
        self.assertIn('src/lion_studio/runtime_bootstrap.py',[row['path'] for row in rows])
        for row in rows:
            path=row['path']
            self.assertNotEqual(path.replace('\\','/').casefold(),'tests/fixtures/automatic_context_r16_7_5.html')
            with self.subTest(path=path):self.assertEqual(sha256((root/path).read_bytes()).hexdigest(),row['sha256'])

    def test_existing_start_owner_refuses_a_changed_import_before_launch(self):
        # Use the existing owner's real import-pin guard, never a replacement
        # guard mirroring its implementation or a model-generated executable.
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);script=root/'launch.py';interpreter=root/'python'
            dependency=root/'dependency.py'
            script.write_bytes(b'# No program execution in this test\n')
            interpreter.write_bytes(b'Pinned placeholder; never executed')
            dependency.write_bytes(b'value = 1\n')
            start={'kind':'external_python','allowed_root':str(root),'script':str(script),
                'script_sha256':sha256(script.read_bytes()).hexdigest(),
                'interpreter':str(interpreter),'interpreter_sha256':sha256(interpreter.read_bytes()).hexdigest(),
                'source_manifest':[{'path':'launch.py','sha256':sha256(script.read_bytes()).hexdigest()},
                    {'path':'dependency.py','sha256':sha256(dependency.read_bytes()).hexdigest()}]}
            self.assertEqual(verify_start(start)['status'],'VERIFIED')
            dependency.write_bytes(b'value = 2\n')
            with self.assertRaisesRegex(RuntimeProfileError,'RUNTIME_IMPORT_MANIFEST_CHANGED'):
                verify_start(start)


if __name__=='__main__':unittest.main()
