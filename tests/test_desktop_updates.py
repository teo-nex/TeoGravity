import contextlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest import mock
import uuid

import desktop_updates as updates
import teogravity as tg


def history(home, session):
    root = home / ".gemini/antigravity"
    (root / "conversations").mkdir(parents=True)
    (root / "brain" / session).mkdir(parents=True)
    (root / "brain" / session / "plan.md").write_text("plan")
    (root / updates.HUB).write_bytes(b"\x0a\x26\x0a$" + session.encode())
    with contextlib.closing(sqlite3.connect(root / updates.INDEX)) as db:
        db.executescript("""
            CREATE TABLE search_schema_version (version integer);
            INSERT INTO search_schema_version VALUES (3);
            CREATE TABLE conversation_summaries (conversation_id text primary key,
                project_id text default 'outside-of-project', workspace_uris text default '');
            CREATE TABLE conversation_parents (conversation_id text primary key, parent_id text);
            CREATE VIRTUAL TABLE conversations_fts USING fts5(conversation_id UNINDEXED, title);
        """)
        with db:
            db.execute("INSERT INTO conversation_summaries (conversation_id) VALUES (?)", (session,))
            db.execute("INSERT INTO conversations_fts VALUES (?, 'test')", (session,))
    with contextlib.closing(sqlite3.connect(root / "conversations" / (session + ".db"))) as db:
        db.execute("CREATE TABLE steps (id int)")
    return root


class UpdateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.a, self.b = self.base / "old", self.base / "preview/desktop-home"
        self.ids = [str(uuid.uuid4()), str(uuid.uuid4())]
        self.old = history(self.a, self.ids[0])
        self.new = history(self.b, self.ids[1])
        self.out = self.base / "copy"

    def test_sources_use_versioned_next_and_pre_upgrade_receipt(self):
        config = dict(app=str(self.base / "TeoGravity.app"), profile=str(self.base / "profile"))
        with mock.patch.object(tg, "STATE", self.base), mock.patch.object(Path, "home", return_value=self.a), \
                mock.patch.object(tg, "load_config", return_value=config):
            receipt = self.base / "installation.json"
            tg.atomic_json(receipt, {"base_version": "2.35.2"})
            old, _, _, preview, state = updates.sources()
            self.assertEqual(old, Path(config["app"]))
            self.assertEqual(preview, tg.desktop_path({"app": str(self.a / "Applications/TeoGravity Next.app")}))
            self.assertEqual(state, tg.installation_paths(True)[0])
            tg.atomic_json(receipt, {"base_version": tg.manifest()["version"]})
            self.assertEqual(updates.sources()[0], tg.desktop_path(config))
            self.assertNotEqual(updates.sources()[0], preview)

    def test_merge_preserves_all_sessions_and_skips_external_links(self):
        (self.old / "brain/link").symlink_to(self.base)
        (self.a / ".gemini/other").write_text("excluded")
        backup = self.base / "backup"
        stamp = updates.backup(self.a, backup)
        self.assertTrue((backup / ".gemini/antigravity/brain/link").is_symlink())
        self.assertFalse((backup / ".gemini/other").exists())
        self.assertEqual(updates.migrate(backup, self.b, self.out), set(self.ids))
        self.assertEqual(stamp, updates.snapshot(self.a))
        root = self.out / ".gemini/antigravity"
        self.assertFalse((root / "brain/link").is_symlink())
        with contextlib.closing(sqlite3.connect(root / updates.INDEX)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM conversations_fts WHERE title MATCH 'test'").fetchone(), (2,))
        for sid in self.ids:
            self.assertTrue((root / "brain" / sid / "plan.md").is_file())

    def test_overlap_or_broken_index_fails_closed(self):
        with self.assertRaises(tg.Error):
            updates.migrate(self.a, self.a, self.out)
        (self.new / updates.HUB).write_bytes(b"\x0a\xff")
        with self.assertRaises(tg.Error):
            updates.migrate(self.a, self.b, self.out)

    def test_unflushed_wal_refused(self):
        (self.old / (updates.INDEX + "-wal")).write_bytes(b"pending")
        with self.assertRaises(tg.Error):
            updates.snapshot(self.a)

    def test_project_links_and_unassigned_chats_survive_merge(self):
        project = str(uuid.uuid4())
        with contextlib.closing(sqlite3.connect(self.old / updates.INDEX)) as db, db:
            db.execute("UPDATE conversation_summaries SET project_id=?, workspace_uris='file:///work'", (project,))
        with self.assertRaisesRegex(tg.Error, "описание проекта"):
            updates.project_links(self.a)
        folder = self.a / ".gemini/config/projects"
        folder.mkdir(parents=True)
        (folder / (project + ".json")).write_text(json.dumps({"id": project}))
        updates.migrate(self.a, self.b, self.out)
        self.assertEqual(updates.project_links(self.out), {
            self.ids[0]: (project, "file:///work"), self.ids[1]: ("outside-of-project", "")})

        merge = updates.merge_indexes
        def drop_links(root, other):
            merge(root, other)
            with contextlib.closing(sqlite3.connect(root / updates.INDEX)) as db, db:
                db.execute("UPDATE conversation_summaries SET project_id='outside-of-project'")
        with mock.patch.object(updates, "merge_indexes", drop_links), self.assertRaisesRegex(tg.Error, "привязки"):
            updates.migrate(self.a, self.b, self.base / "broken")

    def test_project_conflict_never_overwrites(self):
        for home, data in [(self.a, "a"), (self.b, "b")]:
            p = home / ".gemini/config/projects"
            p.mkdir(parents=True)
            (p / "same.json").write_text(data)
        with self.assertRaises(tg.Error):
            updates.migrate(self.a, self.b, self.out)
        self.assertEqual((self.out / ".gemini/config/projects/same.json").read_text(), "a")

    def test_lock_and_invalid_pointer(self):
        lock = self.base / "lock"
        with updates.locked(lock), self.assertRaises(tg.Error), updates.locked(lock):
            self.fail("double lock")
        with self.assertRaises(tg.Error):
            tg.release_path("../other")

    def test_stage_promote_and_rollback_preserve_both_homes(self):
        old = dict(base_version="new", patched_ls_sha256="a")  # Same-version import is valid before promotion.
        new = dict(base_version="new", patched_ls_sha256="b")
        config = dict(app=str(self.base / "Stable.app"), profile=str(self.base / "profile"))
        sources = (Path(config["app"]), self.base, self.a, self.base / "Next.app", self.b.parent)
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(Path, "home", return_value=self.a))
            stack.enter_context(mock.patch.object(tg, "STATE", self.base))
            for module, name, value in [
                (tg, "updates_root", self.base), (tg, "verify_cli", None), (tg, "load_config", config),
                (tg, "verify_desktop", old), (updates, "verify_next", new), (updates, "sources", sources),
                (updates, "clone_app", None), (updates, "check_reader", None),
            ]:
                stack.enter_context(mock.patch.object(module, name, return_value=value))
            updates.stage(tg.activation())
            pending = tg.activation()
            self.assertIsNone(pending["active"])
            run = tg.release_path(pending["pending"])
            for p in (self.old / "brain/change", run / "desktop-home/.gemini/antigravity/brain/change",
                      run / "stable/.gemini/antigravity/brain/change"):
                p.write_text("changed")
                with self.assertRaises(tg.Error):
                    updates.promote(pending)
                self.assertEqual(tg.activation(), pending)
                p.unlink()
            with mock.patch.object(os, "replace", side_effect=OSError("interrupted")), self.assertRaises(OSError):
                updates.promote(pending)
            self.assertEqual(tg.activation(), pending)
            updates.promote(pending)
            with self.assertRaisesRegex(tg.Error, "уже активна"):
                updates.stage(tg.activation())
            self.assertEqual(tg.desktop_paths(config)[3], run / "desktop-home")
            fresh = run / "desktop-home/.gemini/antigravity/brain/new"
            fresh.write_text("new work")
            updates.rollback(tg.activation())
            self.assertIsNone(tg.desktop_paths(config)[3])
            self.assertEqual(fresh.read_text(), "new work")
            self.assertEqual(updates.inspect_history(self.a), {self.ids[0]})
            self.assertEqual(updates.inspect_history(self.b), {self.ids[1]})

            tg.atomic_json(self.base / "channels.json", dict(active=pending["pending"], previous=[None], pending=None))
            changed = self.old / "brain/changed"
            changed.write_text("preserve")
            updates.rollback(tg.activation())
            recovered = tg.desktop_paths(config)[3]
            self.assertEqual(updates.inspect_history(recovered), {self.ids[0]})
            self.assertFalse((recovered / ".gemini/antigravity/brain/changed").exists())
            self.assertEqual(changed.read_text(), "preserve")
