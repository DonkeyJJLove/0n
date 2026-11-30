import tempfile
import unittest
from pathlib import Path
from lion_studio.supervision_preferences import FILENAME, read_auto_saas, write_auto_saas


class PreferencesTests(unittest.TestCase):
    def test_explicit_opt_in_survives_reopen_and_can_be_revoked(self):
        with tempfile.TemporaryDirectory() as work:
            self.assertFalse(read_auto_saas(work))
            with self.assertRaises(ValueError):
                write_auto_saas(work, 1)
            write_auto_saas(work, True)
            self.assertTrue(read_auto_saas(work))
            write_auto_saas(work, False)
            self.assertFalse(read_auto_saas(work))
            (Path(work) / FILENAME).write_text('{"auto_saas":true}')
            self.assertFalse(read_auto_saas(work))
