"""v0.14.8 persistent HUD database (monitor P0, 2027-01-01).

Before this, the HUD built Rizshah() with no db_path, so the
shipped app ran on ":memory:" and memory/reminders/automations/
conversations/approved folders vanished on every restart.
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rizshah.ai.config import config_dir, database_path
from rizshah.app import Rizshah, open_store


class DatabasePathTest(unittest.TestCase):
    def test_database_path_beside_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ,
                                 {"RIZSHAH_CONFIG_DIR": tmp}):
                self.assertEqual(database_path(),
                                 Path(tmp) / "rizshah.db")
                self.assertEqual(database_path().parent,
                                 config_dir())


class PersistenceAcrossRestartTest(unittest.TestCase):
    def test_memory_reminder_folders_survive_new_instance(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "rizshah.db")
            env = {"RIZSHAH_CONFIG_DIR": tmp}
            with mock.patch.dict(os.environ, env):
                first = Rizshah(allowed_roots=[tmp], db_path=db)
                self.assertIsNone(first.db_note)
                first.store.save_memory(
                    "Basit ka FYP RAASTA hai", category="project")
                first.store.create_reminder(
                    "FYP supervisor ko email karna")
                first.store.set_approved_folders([tmp])
                first.store.close()

                second = Rizshah(db_path=db)
                try:
                    self.assertIsNone(second.db_note)
                    memories = second.store.search_memories(
                        "RAASTA")
                    self.assertEqual(len(memories), 1)
                    reminders = second.store.list_reminders()
                    self.assertEqual(len(reminders), 1)
                    self.assertIn("supervisor",
                                  reminders[0]["text"])
                    # Approved folders persisted and win over
                    # the home default on the new instance.
                    self.assertEqual(
                        [str(p) for p in second.allowed_roots],
                        [tmp])
                finally:
                    second.store.close()

    def test_default_stays_in_memory_for_tests_and_cli(self):
        store, note = open_store(None)
        try:
            self.assertIsNone(note)
            self.assertEqual(store.db_path, ":memory:")
        finally:
            store.close()
        store, note = open_store(":memory:")
        try:
            self.assertIsNone(note)
            self.assertEqual(store.db_path, ":memory:")
        finally:
            store.close()


class CorruptDatabaseRecoveryTest(unittest.TestCase):
    def test_corrupt_file_set_aside_never_deleted(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "rizshah.db"
            db.write_bytes(b"this is not a sqlite database" * 8)
            store, note = open_store(str(db))
            try:
                self.assertIsNotNone(note)
                self.assertIn("kharab", note)
                self.assertIn("delete kiye baghair", note)
                # Fresh database works immediately.
                store.create_reminder("test reminder")
                self.assertEqual(len(store.list_reminders()), 1)
            finally:
                store.close()
            aside = list(Path(tmp).glob("rizshah.db.corrupt-*"))
            self.assertEqual(len(aside), 1)
            self.assertIn(b"not a sqlite",
                          aside[0].read_bytes())
            # The live path is a fresh, valid database now.
            store, note = open_store(str(db))
            try:
                self.assertIsNone(note)
                self.assertEqual(len(store.list_reminders()), 1)
            finally:
                store.close()

    def test_unwritable_location_falls_back_with_honest_note(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / "blocker"
            blocker.write_text("a file, not a folder")
            db = blocker / "rizshah.db"  # parent cannot be made
            store, note = open_store(str(db))
            try:
                self.assertEqual(store.db_path, ":memory:")
                self.assertIsNotNone(note)
                self.assertIn("save nahi rahengay", note)
            finally:
                store.close()


class HudWiringTest(unittest.TestCase):
    def test_hud_passes_persistent_database_path(self):
        hud = (Path(__file__).resolve().parent.parent
               / "rizshah" / "client" / "hud.py").read_text(
                   encoding="utf-8")
        self.assertIn("db_path=str(database_path())", hud)
        self.assertIn("db_note", hud)


if __name__ == "__main__":
    unittest.main()
