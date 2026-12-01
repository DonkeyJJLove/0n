import os
from pathlib import Path
import subprocess
import threading
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from lion_studio.live_git import observe_git, source_membership
from lion_studio.live_watch import ProjectWatch, _RecoveringStream, _WindowsOwner


class LiveInputs(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_external_replacement_and_excluded_workspace(self):
        (self.root / 'workspace').mkdir()
        (self.root / 'src').mkdir()
        watch = ProjectWatch(self.root)
        self.addCleanup(watch.close)
        if not watch.available:
            self.skipTest('No native notification facility')
        (self.root / 'workspace' / 'log.txt').write_text('private')
        tmp = self.root / 'src' / 'pending'
        tmp.write_text('v1')
        tmp.replace(tmp.with_name('actual'))
        deadline = time.monotonic() + 4
        paths = set()
        while 'src/actual' not in paths and time.monotonic() < deadline:
            watch.poll()
            paths.update(watch.paths)
            time.sleep(.015)
        self.assertIn('src/actual', paths)
        self.assertFalse(any(p.startswith('workspace') for p in paths))

    def test_native_io_is_never_issued_on_http_threads(self):
        calls = []
        class ObserveThread:
            def __init__(self, _): calls.append(("open", threading.get_ident()))
            def read(self):
                calls.append(("read", threading.get_ident()))
                return {"leaf"}, False
            def close(self): calls.append(("close",threading.get_ident()))
        watcher = []
        def request(action):
            thread = threading.Thread(target=action)
            thread.start()
            thread.join(3)
            self.assertFalse(thread.is_alive())
        request(lambda: watcher.append(_WindowsOwner(self.root, ObserveThread)))
        self.addCleanup(watcher[0].close)
        results = []
        for _ in range(3):
            request(lambda: results.append(watcher[0].read()))
        request(watcher[0].close)
        self.assertEqual(results, [({"leaf"}, False)]*3)
        self.assertEqual([c[0] for c in calls], ["open","read","read","read","close"])
        self.assertEqual(len({c[1] for c in calls}), 1)
        self.assertFalse(watcher[0].thread.is_alive())

    @unittest.skipUnless(os.name == "nt", "requires native ReadDirectoryChangesW")
    def test_windows_rename_after_creator_and_reader_threads_exit(self):
        watchers = []
        def request(fn):
            thread = threading.Thread(target=fn)
            thread.start()
            thread.join(3)
            self.assertFalse(thread.is_alive())
        request(lambda: watchers.append(ProjectWatch(self.root)))
        watch = watchers[0]
        self.addCleanup(watch.close)
        self.assertTrue(watch.available, watch.diagnostics)
        for i in range(3):
            tmp = self.root / ("pending" + str(i))
            name = "confirmed" + str(i)
            tmp.write_bytes(b"fixture")
            tmp.replace(self.root / name)
            deadline = time.monotonic() + 3
            seen = set()
            while name not in seen and time.monotonic() < deadline:
                request(watch.poll)
                seen.update(watch.paths)
                time.sleep(.01)
            self.assertIn(name, seen, watch.diagnostics)
            self.assertEqual(watch.diagnostics["failures"],0)
        request(watch.close)
        self.assertFalse(watch.available)

    def test_transient_winerror_reconnects_with_backoff_and_reports_gap(self):
        class Stream:
            def __init__(self, error=False): self.error = error
            def read(self):
                if self.error:
                    exc=OSError("test cancellation")
                    exc.winerror=995
                    raise exc
                return {"file"}, False
            def close(self): pass
        clock = [1.0]
        outcomes = [Stream(True), OSError("test access denied"), Stream()]
        def open_stream(_):
            outcome = outcomes.pop(0)
            if isinstance(outcome, OSError): raise outcome
            return outcome
        with patch("lion_studio.live_watch.time.monotonic",side_effect=lambda:clock[0]):
            stream = _RecoveringStream(self.root, open_stream)
            self.assertEqual(stream.read(),(set(),True))
            self.assertEqual(stream.diagnostics["last_error"]["winerror"],995)
            self.assertFalse(stream.available)
            self.assertEqual(stream.read(),(set(),False))
            clock[0] += .5
            self.assertEqual(stream.read(),(set(),False))
            self.assertEqual(stream.diagnostics["last_error"]["phase"],"open")
            self.assertEqual(stream.diagnostics["retry_after_s"],1)
            clock[0] += 1
            self.assertEqual(stream.read(),({"file"},True))
            self.assertTrue(stream.available)
            self.assertEqual(stream.diagnostics["reconnects"],1)
            self.assertEqual(stream.read(),({"file"},False))
            stream.close()
            self.assertEqual(stream.read(),(set(),False))

    def test_slow_driver_does_not_block_caller_or_release_pending_buffer(self):
        holding = threading.Event()
        entered = threading.Event()
        released = threading.Event()
        class SlowStream:
            def __init__(self, _): pass
            def read(self):
                entered.set()
                holding.wait(3)
                return set(),False
            def close(self): released.set()
        watcher = _WindowsOwner(self.root, SlowStream)
        self.addCleanup(holding.set)
        watcher.WAIT = .04
        try:
            self.assertEqual(watcher.read(),(set(),True))
            self.assertTrue(entered.is_set())
            self.assertTrue(watcher.diagnostics["owner_timeout"])
            self.assertEqual(watcher.read(),(set(),False))
            start = time.monotonic()
            watcher.close()
            self.assertLess(time.monotonic()-start,.5)
            self.assertFalse(released.is_set())
        finally:
            holding.set()
            watcher.close()
        self.assertTrue(released.is_set())
        self.assertFalse(watcher.thread.is_alive())

    def test_index_only_and_worktree_changes(self):
        def git(*args):
            return subprocess.check_output(['git', '-c', 'user.name=Test', '-c', 'user.email=t@example.invalid',
                                            '-C', str(self.root), *args], stderr=subprocess.DEVNULL).decode().strip()
        self.assertEqual(observe_git(self.root)['status'], 'NO_CHECKOUT')
        git('init', '-q')
        target = self.root / 'tracked.txt'
        target.write_bytes(b'one')
        git('add', 'tracked.txt')
        git('commit', '-qm', 'one')
        target.write_bytes(b'two')
        git('add', 'tracked.txt')
        target.write_bytes(b'one')
        index = git('rev-parse', ':tracked.txt')
        result = observe_git(self.root)
        self.assertEqual(result['head'], git('rev-parse', 'HEAD'))
        self.assertEqual((result['relation'], result['staged'], result['working']), ('NO_UPSTREAM', 1, 1))
        self.assertEqual(git('rev-parse', ':tracked.txt'), index)

    def test_scope_keeps_tracked_ignored_and_new_unicode_paths(self):
        subprocess.run(['git', 'init', '-q', str(self.root)], check=True)
        for name in ('tracked.tmp', 'private.tmp', 'Nowy ślad.md'):
            (self.root / name).write_bytes(b'data')
        subprocess.run(['git', '-C', str(self.root), 'add', 'tracked.tmp'], check=True)
        (self.root / '.gitignore').write_text('*.tmp\n')
        (self.root / 'empty').mkdir()
        members, reason = source_membership(self.root)
        self.assertIsNone(reason)
        self.assertTrue({'', 'empty', 'tracked.tmp', 'Nowy ślad.md'} <= members)
        self.assertNotIn('private.tmp', members)

    def test_filter_is_not_invoked_by_observation(self):
        subprocess.run(['git', 'init', '-q', str(self.root)], check=True)
        subprocess.run(['git','-C',str(self.root),'config','filter.custom.clean','irrelevant'],check=True)
        value = observe_git(self.root)
        self.assertIn(value['status'], {'PARTIAL','UNAVAILABLE'})
