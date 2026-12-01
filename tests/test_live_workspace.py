import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from lion_studio import live_manifest
from lion_studio.catalog_store import CatalogStore
from lion_studio.live_workspace import LiveWorkspace
from lion_studio.self_workspace import SelfWorkspace
from lion_studio.store import Store, ConflictError
from lion_studio.workspace_db import connect_workspace


class LiveWorkspaceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "sources"
        self.data = Path(tmp.name) / "data"
        self.root.mkdir()
        (self.root / "run_studio.py").write_bytes(b"value = 1\r\n")
        self.owner = SelfWorkspace(Store(self.data), self.root)
        self.pid = self.owner.ensure()["available_self_project"]
        self.live = LiveWorkspace(self.owner)
        self.addCleanup(self.live.close)

    def settle(self, *, force=True, live=None):
        live = live or self.live
        result = live.status(self.pid, force)
        thread = live.sessions[result["scope"]].future
        thread.result(timeout=12)
        return live.peek(self.pid)

    def test_operator_design_cache_is_limited_to_its_saved_revision(self):
        from lion_studio import live_overlay
        original = self.owner.store.get(self.pid)
        target = next(n for n in original["artifacts"] if n["name"] == "run_studio.py")
        target["position"] = [5, 6, 7]
        self.owner.store.save(original, original["revision"])
        with patch.object(live_overlay, "_portable_design", wraps=live_overlay._portable_design) as compute:
            self.settle()
            (self.root / "other.py").write_text("value = 2")
            second = self.settle()
            self.assertEqual(compute.call_count, 1)
            view = self.live.view(self.pid, second["generation"])["project"]
            target = next(n for n in view["artifacts"] if n["name"] == "run_studio.py")
            self.assertEqual(target["position"], [5, 6, 7])
            current = self.owner.store.get(self.pid)
            next(n for n in current["artifacts"] if n["name"] == "run_studio.py")["position"] = [0, 1, 2]
            self.owner.store.save(current, current["revision"])
            third = self.settle()
            self.assertEqual(compute.call_count, 2)
            updated = self.live.view(self.pid, third["generation"])["project"]
            target = next(n for n in updated["artifacts"] if n["name"] == "run_studio.py")
            self.assertEqual(target["position"], [0, 1, 2])

    def test_pins_changes_restart_noop_and_modified_read(self):
        a = self.settle()
        self.assertEqual(a["status"], "READY", a)
        one = a["generation"]
        (self.root / "added.py").write_bytes(b"value = 2\n")
        b = self.settle()
        self.assertEqual(b["status"], "READY", b)
        self.assertEqual(b["generation"], one+1)
        self.assertIn("added.py", [e["path"] for e in b["changes"]])
        self.assertEqual(self.live.view(self.pid,one+1)["project"]["project_id"], self.pid)
        self.assertFalse(any(f["path"]=="added.py" for f in self.live.files(self.pid,one)["items"]))
        self.assertEqual(self.live.read(self.pid,one+1,"added.py")["text"], "value = 2\n")
        for _ in range(3):
            self.assertEqual(self.settle()["generation"],one+1)
        with connect_workspace(self.data) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM live_generations").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM catalog_revisions WHERE id LIKE 'live-catalog:%'").fetchone()[0], 2)
        (self.root / "added.py").write_text("value = 3\n")
        with self.assertRaises(ConflictError):
            self.live.read(self.pid,one+1,"added.py")
        other = LiveWorkspace(self.owner); self.addCleanup(other.close)
        self.assertEqual(self.settle(live=other)["generation"],one+2)

    def test_ntfs_creation_time_can_differ_across_stat_apis(self):
        path = (5, 37, 4759, 900, 800, 33206)
        handle = (5, 37, 4759, 900, 900, 33206)
        self.assertTrue(live_manifest._matches_handle(path, handle, True))
        self.assertFalse(live_manifest._matches_handle(path, handle, False))
        for index in (0,1,2,3,5):
            changed = list(handle)
            changed[index] += 1
            self.assertFalse(live_manifest._matches_handle(path,tuple(changed),True))

    def test_background_observer_updates_without_a_tab(self):
        one = self.settle()["generation"]
        (self.root/"b.py").write_text("value = 1")
        deadline = time.monotonic()+7
        while time.monotonic() < deadline:
            status = self.live.peek(self.pid)
            if status["generation"] == one+1:
                break
            time.sleep(.025)
        self.assertEqual(status["generation"],one+1,status)

    def test_two_roots_and_pinned_project_do_not_share_ownership(self):
        from lion_studio.source_inventory import index_directory
        from lion_studio.architecture import project_view
        other = self.root.parent/"other"; other.mkdir()
        (other/"run_studio.py").write_text("other = True")
        cat = index_directory(str(other))
        self.live.catalogs.save(cat,None)
        self.live.register_catalog(cat["catalog_id"],other)
        view = project_view(self.live.catalogs.get(cat["catalog_id"]))
        pid = self.owner.store.create(view)["project_id"]
        observed = self.live.status(pid)
        self.live.sessions[observed["scope"]].future.result(timeout=12)
        obs2 = self.live.peek(pid)
        self.assertEqual(obs2["status"],"READY",obs2)
        obs1 = self.settle()
        self.assertNotEqual(obs2["scope"],obs1["scope"])
        self.assertEqual(self.live.read(pid,1,"run_studio.py")["text"],"other = True")
        self.assertEqual(self.live.read(self.pid,1,"run_studio.py")["text"],"value = 1\r\n")

    def test_aborted_preparation_is_reused_and_old_scene_survives(self):
        a=self.settle()
        (self.root/"another.py").write_text("value = 1")
        with patch.object(self.live,"_render",side_effect=RuntimeError("test interrupt before pointer")):
            failed=self.settle()
        self.assertEqual(failed["status"],"UNAVAILABLE")
        self.assertEqual(failed["generation"],a["generation"])
        self.assertNotIn("another.py",[n["path"] for n in self.live.files(self.pid,a["generation"])["items"]])
        self.assertEqual(self.settle()["generation"],a["generation"]+1)
        with connect_workspace(self.data) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM catalog_revisions WHERE id LIKE 'live-catalog:%'").fetchone()[0],2)

    def test_explicit_self_refresh_dedup(self):
        c = CatalogStore(self.data,seed=False)
        start = self.owner.store.get(self.pid)["metadata"]["self_spawn"]
        with connect_workspace(self.data) as db:
            events=db.execute("SELECT COUNT(*) FROM reading_events").fetchone()[0]
        for _ in range(3):
            self.assertEqual(self.owner.refresh()["reading_events"],0)
        self.assertEqual(len(c.history(start["catalog_id"])),1)
        with connect_workspace(self.data) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM reading_events").fetchone()[0],events)

    def test_mutation_between_passes_is_not_confirmed(self):
        first = self.settle()
        a=self.root/"a.py"; b=self.root/"b.py"
        a.write_text("beforeA"); b.write_text("beforeB")
        scan = live_manifest.scan
        index = 0
        def race(*args, **kwargs):
            nonlocal index
            index += 1
            r = scan(*args, **kwargs)
            a.write_text(str(index)+"A"); b.write_text(str(index)+"B")
            return r
        with patch("lion_studio.live_workspace.inventory.scan", side_effect=race):
            unstable = self.settle()
        self.assertEqual(unstable["status"],"PARTIAL",unstable)
        self.assertEqual(unstable["generation"],first["generation"])
        self.assertEqual(self.settle()["status"],"READY")

    def test_persistent_read_denial_still_advances_other_paths(self):
        blocked=self.root/"blocked.py"; blocked.write_text("unreadable")
        real_read=live_manifest.read_bytes
        def deny(root,rel,expected=None):
            if rel=="blocked.py":
                raise PermissionError("fixture")
            return real_read(root,rel,expected)
        with patch("lion_studio.live_manifest.read_bytes",side_effect=deny):
            a=self.settle()
            self.assertEqual(a["status"],"PARTIAL",a)
            self.assertEqual(a["generation"],1)
            self.assertIsNone(a["last_complete_generation"])
            with self.assertRaises(ConflictError):
                self.live.read(self.pid,1,"blocked.py")
            self.root.joinpath("run_studio.py").write_text("value = 2")
            session = self.live.sessions[a["scope"]]
            last_full = session.full
            # A deterministic notification isolates the scan from platform-specific
            # notification timing; other tests exercise the real OS watcher.
            with patch.object(session.watch,"poll",side_effect=[(True,False),(False,False),(False,False)]):
                session.watch.paths = {"run_studio.py"}
                b=self.settle(force=False)
            self.assertEqual(b["status"],"PARTIAL",b)
            self.assertEqual(b["metrics"]["strategy"],"CHANGED_PATHS")
            self.assertEqual(b["metrics"]["changed_path_count"],2)
            self.assertEqual(b["coverage"]["diagnostics"],["FILE_READ_FAILED:blocked.py"])
            self.assertEqual(session.full,last_full)
            still_blocked=next(x for x in self.live.files(self.pid,2)["items"] if x["path"]=="blocked.py")
            self.assertIsNone(still_blocked["sha256"])
            self.assertEqual(still_blocked["reason"],"FILE_READ_FAILED")
            self.assertEqual(b["generation"],2)
            self.assertEqual(self.live.read(self.pid,2,"run_studio.py")["text"],"value = 2")
            self.assertEqual(self.settle()["generation"],2)
        c=self.settle()
        self.assertEqual(c["status"],"READY",c)
        self.assertEqual(c["last_complete_generation"],3)
        view = self.live.view(self.pid,1)
        self.assertEqual(view["observation"]["generation"],1)
        self.assertEqual(view["observation"]["status"],"PARTIAL")
        self.assertEqual(view["observation"]["fidelity"],a["fidelity"])
        self.assertEqual(self.live.view(self.pid,1)["observation"],view["observation"])
        self.assertEqual(self.live.view(self.pid,3)["observation"]["status"],"READY")

    def test_partial_and_symlink_are_not_deletions(self):
        path = self.root/"a.py"; path.write_text("value = 1\n")
        a=self.settle()
        link=self.root/"external-link"
        outside=self.root.parent/"private"; outside.mkdir(); (outside/"secret.py").write_text("private\n")
        try:link.symlink_to(outside,target_is_directory=True)
        except OSError:self.skipTest("symlink unavailable")
        b=self.settle()
        self.assertEqual(b["status"],"READY")
        row = next(r for r in self.live.files(self.pid,b["generation"])["items"] if r["path"]=="external-link")
        self.assertEqual(row["reason"],"LINK_OR_REPARSE_POINT")
        with self.assertRaises(ConflictError):
            self.live.read(self.pid,b["generation"],"external-link/secret.py")
        self.live.max_files=1
        c=self.settle()
        self.assertEqual(c["status"],"PARTIAL",c)
        self.assertEqual(c["last_complete_generation"],b["generation"])
        self.assertGreaterEqual(c["generation"],b["generation"])
        self.assertEqual(self.live.read(self.pid,b["generation"],"a.py")["text"],"value = 1\n")

    def test_unregistered_project_cannot_select_root_from_import(self):
        fake = self.owner.store.get(self.pid)
        fake['metadata']['self_spawn']['source_root'] = str(self.root.parent)
        other = self.owner.store.create(fake)['project_id']
        self.assertEqual(self.live.status(other)['state'],'UNSUPPORTED')

    def test_two_publishers_stale_overlay_and_retry(self):
        orig=self.settle()
        self.root.joinpath('new.txt').write_text('changed')
        second=LiveWorkspace(self.owner); self.addCleanup(second.close)
        self.live.status(self.pid,True);second.status(self.pid,True)
        for live in (self.live,second):
            next(iter(live.sessions.values())).future.result(timeout=12)
        self.assertEqual(self.settle()['generation'],orig['generation']+1)
        check=self.owner.store.get(self.pid)
        check['name']='Własna nazwa'
        self.owner.store.save(check,check['revision'])
        again=self.settle()
        view=self.live.view(self.pid,again['generation'])
        self.assertEqual(view['project']['name'],'Własna nazwa')
        self.assertEqual(view['project']['revision'],check['revision']+1)
