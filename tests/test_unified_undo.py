"""Tests for Issue #5: one unified `undo` command across all write tools and plugins."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from actions import (
    background_monitor,
    code_helper,
    desktop,
    dev_agent,
    file_controller,
    file_processor,
    flight_finder,
    reminder,
    youtube_video,
)
from core import undo
from custom_jarvis.addon_runtime import AddonRegistry
from custom_jarvis.evidence import BackupManager
from custom_jarvis.knowledge import KnowledgeStore
from custom_jarvis.tools import registry as custom_raw_registry
from memory import memory_manager as mm
from plugins import github_tool


class _UndoBase(unittest.TestCase):
    def setUp(self):
        undo.clear()
        self.addCleanup(undo.clear)
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.root = Path(self._temp.name).resolve()


class UnifiedUndoCoreTests(_UndoBase):
    def test_undo_command_list_and_empty_and_unknown(self):
        self.assertIn("not changed anything", undo.undo_command("list"))
        self.assertIn("nothing to undo", undo.undo_command())
        self.assertIn("Unknown undo action", undo.undo_command("bogus"))

        p = self.root / "note.txt"
        undoable, before = undo.snapshot_file(p)
        self.assertTrue(undoable)
        self.assertIsNone(before)
        p.write_text("hello", encoding="utf-8")
        undo.push_file_write_undo("wrote note.txt", p, before)

        listed = undo.undo_command("list")
        self.assertIn("1. wrote note.txt", listed)
        result = undo.undo_command("undo")
        self.assertTrue(result.startswith("Undone:"))
        self.assertFalse(p.exists())

    def test_push_file_write_undo_refuses_when_modified_externally(self):
        p = self.root / "data.txt"
        p.write_text("original", encoding="utf-8")
        undoable, before = undo.snapshot_file(p)
        self.assertTrue(undoable)
        p.write_text("tool edit", encoding="utf-8")
        undo.push_file_write_undo("edit data.txt", p, before)

        p.write_text("external edit", encoding="utf-8")
        msg = undo.undo_command()
        self.assertIn("changed after it was written", msg)
        self.assertEqual(p.read_text(encoding="utf-8"), "external edit")

    def test_snapshot_file_respects_max_bytes(self):
        p = self.root / "big.bin"
        p.write_bytes(b"a" * 32)
        undoable, before = undo.snapshot_file(p, max_bytes=16)
        self.assertFalse(undoable)
        self.assertIsNone(before)

    def test_snapshot_rejects_symlink_target(self):
        outside = self.root / "outside.txt"
        outside.write_text("outside", encoding="utf-8")
        link = self.root / "link.txt"
        try:
            link.symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation is unavailable")
        undoable, before = undo.snapshot_file(link)
        self.assertFalse(undoable)
        self.assertIsNone(before)

    def test_undo_refuses_target_replaced_by_symlink(self):
        target = self.root / "target.txt"
        outside = self.root / "outside.txt"
        target.write_text("tool output", encoding="utf-8")
        outside.write_text("keep me", encoding="utf-8")
        undoable, before = undo.snapshot_file(target)
        self.assertTrue(undoable)
        self.assertTrue(undo.push_file_write_undo("write target", target, before))
        target.unlink()
        try:
            target.symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation is unavailable")
        result = undo.undo_command()
        self.assertIn("Could not safely undo", result)
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")

    def test_undo_refuses_parent_directory_replaced_by_symlink(self):
        parent = self.root / "parent"
        moved = self.root / "parent-moved"
        outside = self.root / "outside"
        parent.mkdir()
        outside.mkdir()
        target = parent / "target.txt"
        target.write_text("tool output", encoding="utf-8")
        undoable, before = undo.snapshot_file(target)
        self.assertTrue(undoable)
        self.assertTrue(undo.push_file_write_undo("write target", target, before))
        parent.rename(moved)
        try:
            parent.symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation is unavailable")
        result = undo.undo_command()
        self.assertIn("Could not safely undo", result)
        self.assertTrue((moved / "target.txt").exists())
        self.assertFalse((outside / "target.txt").exists())


class CodeHelperUndoTests(_UndoBase):
    def test_write_edit_optimize_and_build_are_all_undoable(self):
        target = self.root / "hello.py"
        fake_model = SimpleNamespace(
            generate_content=lambda _p: SimpleNamespace(text="print('v1')\n")
        )
        with mock.patch.object(code_helper, "_get_gemini", return_value=fake_model):
            res = code_helper.code_helper({
                "action": "write",
                "description": "say hi",
                "output_path": str(target),
            })
        self.assertIn("Code written", res)
        self.assertTrue(target.exists())
        self.assertTrue(undo.undo_command().startswith("Undone:"))
        self.assertFalse(target.exists())

        target.write_text("x = 1\n", encoding="utf-8")
        fake_edit = SimpleNamespace(
            generate_content=lambda _p: SimpleNamespace(text="x = 2\n")
        )
        with mock.patch.object(code_helper, "_get_gemini", return_value=fake_edit):
            code_helper.code_helper({
                "action": "edit",
                "file_path": str(target),
                "description": "set x to 2",
            })
        self.assertEqual(target.read_text(encoding="utf-8"), "x = 2")
        restored = undo.undo_command()
        self.assertIn("Restored the previous contents", restored)
        self.assertEqual(target.read_text(encoding="utf-8"), "x = 1\n")

        fake_opt = SimpleNamespace(
            generate_content=lambda _p: SimpleNamespace(text="x = 3\n")
        )
        with mock.patch.object(code_helper, "_get_gemini", return_value=fake_opt):
            code_helper.code_helper({
                "action": "optimize",
                "file_path": str(target),
            })
        self.assertEqual(target.read_text(encoding="utf-8"), "x = 3")
        undo.undo_command()
        self.assertEqual(target.read_text(encoding="utf-8"), "x = 1\n")

        # Build: initial write fails, fix succeeds -> single undo entry restores original
        responses = iter([
            SimpleNamespace(text="broken("),
            SimpleNamespace(text="print('fixed')\n"),
        ])
        fake_build = SimpleNamespace(generate_content=lambda _p: next(responses))
        run_outputs = iter(["SyntaxError: bad", "fixed"])
        with mock.patch.object(code_helper, "_get_gemini", return_value=fake_build), \
             mock.patch.object(code_helper, "_run_file", side_effect=lambda *a, **k: next(run_outputs)):
            build_msg = code_helper.code_helper({
                "action": "build",
                "description": "print fixed",
                "output_path": str(target),
            })
        self.assertIn("Build complete", build_msg)
        self.assertEqual(len(undo.history()), 1)
        undo.undo_command()
        self.assertEqual(target.read_text(encoding="utf-8"), "x = 1\n")


class FileProcessorNonTextUndoTests(_UndoBase):
    def test_image_resize_convert_compress_undo(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow not installed")

        src = self.root / "pic.png"
        Image.new("RGB", (20, 20), color="red").save(src)

        r1 = file_processor._process_image(src, "resize", {"width": 10, "height": 10})
        self.assertIn("Saved:", r1)
        resized = self.root / "pic_resized_10x10.png"
        self.assertTrue(resized.exists())
        undo.undo_command()
        self.assertFalse(resized.exists())

        r2 = file_processor._process_image(src, "convert", {"format": "jpg"})
        self.assertIn("Saved:", r2)
        converted = self.root / "pic_converted.jpg"
        self.assertTrue(converted.exists())
        undo.undo_command()
        self.assertFalse(converted.exists())

        r3 = file_processor._process_image(src, "compress", {"quality": 60})
        self.assertIn("Saved:", r3)
        compressed = self.root / "pic_compressed_q60.jpg"
        self.assertTrue(compressed.exists())
        undo.undo_command()
        self.assertFalse(compressed.exists())

    def test_video_output_undo(self):
        src = self.root / "clip.mp4"
        src.write_bytes(b"fakevideo")

        def fake_run(cmd, **_kwargs):
            if "-version" in cmd:
                return SimpleNamespace(returncode=0)
            # Last positional path before '-y' is the output path
            out_path = Path(cmd[-2])
            out_path.write_bytes(b"audio-bytes")
            return SimpleNamespace(returncode=0)

        with mock.patch.object(file_processor.subprocess, "run", side_effect=fake_run):
            res = file_processor._process_video(src, "extract_audio", {})
        self.assertIn("Saved:", res)
        out = self.root / "clip_audio.mp3"
        self.assertTrue(out.exists())
        undo.undo_command()
        self.assertFalse(out.exists())

    def test_archive_extract_undo_preserves_existing_and_removes_extracted(self):
        archive = self.root / "bundle.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("sub/a.txt", "alpha")
            zf.writestr("b.txt", "beta")

        dest = self.root / "bundle"
        dest.mkdir()
        keep = dest / "keep.txt"
        keep.write_text("keep", encoding="utf-8")

        res = file_processor._process_archive(archive, "extract", {"destination": str(dest)})
        self.assertIn("Extracted to", res)
        self.assertTrue((dest / "sub" / "a.txt").exists())
        self.assertTrue((dest / "b.txt").exists())

        undo.undo_command()
        self.assertFalse((dest / "sub" / "a.txt").exists())
        self.assertFalse((dest / "sub").exists())
        self.assertFalse((dest / "b.txt").exists())
        self.assertTrue(keep.exists())


class DesktopAndFileControllerUndoTests(_UndoBase):
    def test_desktop_organize_clean_and_wallpaper_undo(self):
        desk = self.root / "Desktop"
        desk.mkdir()
        f1 = desk / "photo.png"
        f2 = desk / "notes.txt"
        f1.write_bytes(b"png")
        f2.write_text("txt", encoding="utf-8")

        with mock.patch.object(desktop, "_get_desktop", return_value=desk):
            msg = desktop.organize_desktop("by_type")
        self.assertIn("2 files moved", msg)
        self.assertTrue((desk / "Images" / "photo.png").exists())
        self.assertTrue((desk / "Documents" / "notes.txt").exists())

        undo.undo_command()
        self.assertTrue(f1.exists())
        self.assertTrue(f2.exists())
        self.assertFalse((desk / "Images").exists())
        self.assertFalse((desk / "Documents").exists())

        with mock.patch.object(desktop, "_get_desktop", return_value=desk):
            clean_msg = desktop.clean_desktop()
        self.assertIn("2 files archived", clean_msg)
        self.assertFalse(f1.exists())
        undo.undo_command()
        self.assertTrue(f1.exists())
        self.assertTrue(f2.exists())

        old_wp = self.root / "old.jpg"
        new_wp = self.root / "new.jpg"
        old_wp.write_bytes(b"old")
        new_wp.write_bytes(b"new")
        applied = []

        def fake_apply(p):
            applied.append(str(p))
            return f"Wallpaper set: {Path(p).name}"

        readings = iter([f"Current wallpaper: {old_wp}", f"Current wallpaper: {new_wp}"])
        with mock.patch.object(desktop, "get_current_wallpaper", side_effect=lambda: next(readings)), \
             mock.patch.object(desktop, "_apply_wallpaper", side_effect=fake_apply):
            desktop.set_wallpaper(str(new_wp))
            self.assertEqual(applied, [str(new_wp)])
            undo.undo_command()
        self.assertEqual(applied, [str(new_wp), str(old_wp)])

    def test_file_controller_create_file_over_large_existing_does_not_delete_on_undo(self):
        big = self.root / "big.txt"
        big.write_bytes(b"x" * (file_controller._UNDO_CONTENT_LIMIT + 10))
        with mock.patch.object(file_controller, "_SAFE_ROOTS", [self.root]):
            reply = file_controller.create_file(str(big), content="small")
        self.assertIn("cannot be undone", reply)
        self.assertFalse(undo.can_undo())
        self.assertEqual(big.read_text(encoding="utf-8"), "small")


class DevAgentAndOutputWritersUndoTests(_UndoBase):
    def test_dev_agent_build_project_undo_removes_generated_project(self):
        projects_root = self.root / "JarvisProjects"
        plan = {
            "project_name": "demo_app",
            "files": [{"path": "pkg/main.py", "description": "entry", "imports": []}],
            "entry_point": "pkg/main.py",
            "run_command": "python pkg/main.py",
            "dependencies": [],
        }
        with mock.patch.object(dev_agent, "PROJECTS_DIR", projects_root), \
             mock.patch.object(dev_agent, "_coding_provider", return_value=""), \
             mock.patch.object(dev_agent, "_plan_project", return_value=plan), \
             mock.patch.object(dev_agent, "_write_file", side_effect=lambda **kw: (
                 (kw["project_dir"] / kw["file_info"]["path"]).parent.mkdir(parents=True, exist_ok=True),
                 (kw["project_dir"] / kw["file_info"]["path"]).write_text("print('ok')\n", encoding="utf-8"),
                 "print('ok')\n",
             )[2]), \
             mock.patch.object(dev_agent, "_open_vscode", return_value=False), \
             mock.patch.object(dev_agent, "_run_project", return_value="STDOUT:\nok"):
            out = dev_agent._build_project("demo", "python", "demo_app", 10)
        self.assertIn("working", out)
        proj = projects_root / "demo_app"
        self.assertTrue((proj / "pkg" / "main.py").exists())

        undo.undo_command()
        self.assertFalse(proj.exists())

    def test_flight_finder_and_youtube_save_undo(self):
        fake_home = self.root / "home"
        fake_home.mkdir()
        with mock.patch.object(flight_finder.Path, "home", return_value=fake_home), \
             mock.patch.object(flight_finder.subprocess, "Popen"):
            saved_flight = Path(flight_finder._save_to_desktop("flights", "DEL", "BOM"))
        self.assertTrue(saved_flight.exists())
        undo.undo_command()
        self.assertFalse(saved_flight.exists())

        with mock.patch.object(youtube_video.Path, "home", return_value=fake_home), \
             mock.patch.object(youtube_video.subprocess, "Popen"):
            saved_yt = Path(youtube_video._save_summary("summary text", "https://youtu.be/abc"))
        self.assertTrue(saved_yt.exists())
        undo.undo_command()
        self.assertFalse(saved_yt.exists())


class ReminderMonitorAndPluginsUndoTests(_UndoBase):
    def test_reminder_undo_cancels_task_and_deletes_script(self):
        scripts_dir = self.root / "reminders"
        scripts_dir.mkdir()
        calls = []

        def fake_run(cmd, **_kwargs):
            calls.append(cmd)
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        with mock.patch.object(reminder, "_scripts_dir", return_value=scripts_dir), \
             mock.patch.object(reminder, "_get_os", return_value="windows"), \
             mock.patch.object(reminder, "_schedule_windows", return_value="JARVISReminder_20990101_090000"), \
             mock.patch.object(reminder.subprocess, "run", side_effect=fake_run):
            res = reminder.reminder({"date": "2099-01-01", "time": "09:00", "message": "Call"})
            self.assertIn("Reminder set", res)
            script = scripts_dir / "JARVISReminder_20990101_090000.py"
            self.assertTrue(script.exists())

            undo_msg = undo.undo_command()
        self.assertTrue(undo_msg.startswith("Undone:"))
        self.assertFalse(script.exists())
        self.assertTrue(any(cmd[:3] == ["schtasks", "/Delete", "/TN"] for cmd in calls))

    def test_background_monitor_add_and_remove_undo(self):
        mem_file = self.root / "long_term.json"
        chg_file = self.root / "changes.json"
        mem_file.write_text("{}", encoding="utf-8")
        with mock.patch.multiple(mm, MEMORY_PATH=mem_file, CHANGES_PATH=chg_file):
            added = background_monitor.add_monitor("Python releases")
            self.assertIn("Now monitoring", added)
            self.assertEqual(background_monitor.list_monitors(), ["Python releases"])

            undo.undo_command()
            self.assertEqual(background_monitor.list_monitors(), [])

            background_monitor.add_monitor("Rust releases")
            undo.clear()
            removed = background_monitor.remove_monitor("Rust releases")
            self.assertIn("Stopped monitoring", removed)
            self.assertEqual(background_monitor.list_monitors(), [])

            undo.undo_command()
            self.assertEqual(background_monitor.list_monitors(), ["Rust releases"])

    def test_github_tool_watch_and_unwatch_undo(self):
        watch_path = self.root / "github_watch.json"
        with mock.patch.object(github_tool, "_state", return_value=watch_path):
            r1 = github_tool.run({"action": "watch", "repository": "owner/repo"})
            self.assertIn("Watching owner/repo", r1)
            self.assertEqual(json.loads(watch_path.read_text(encoding="utf-8"))["repos"], ["owner/repo"])

            undo.undo_command()
            self.assertEqual(json.loads(watch_path.read_text(encoding="utf-8"))["repos"], [])

            github_tool.run({"action": "watch", "language": "python"})
            undo.clear()
            r2 = github_tool.run({"action": "unwatch", "language": "python"})
            self.assertIn("No longer watching", r2)
            self.assertEqual(json.loads(watch_path.read_text(encoding="utf-8"))["languages"], [])

            undo.undo_command()
            self.assertEqual(json.loads(watch_path.read_text(encoding="utf-8"))["languages"], ["python"])

    def test_custom_jarvis_write_file_registers_unified_undo(self):
        ws = self.root / "workspace"
        ws.mkdir()
        target = ws / "app.txt"
        target.write_text("before\n", encoding="utf-8")

        store = KnowledgeStore(self.root / "knowledge.sqlite3")
        backups = BackupManager(self.root / "backups")
        reg = AddonRegistry(custom_raw_registry, lambda _n, _a: True, store, backups)
        reg.select_workspace(ws)

        # Observe file first so StateDriftGuard permits write_file.
        read_res = reg.execute("read_file", path="app.txt")
        self.assertTrue(read_res.success)

        write_res = reg.execute("write_file", path="app.txt", content="after\n")
        self.assertTrue(write_res.success)
        self.assertEqual(target.read_text(encoding="utf-8"), "after\n")

        self.assertTrue(undo.can_undo())
        self.assertIn("custom write app.txt", undo.peek())
        undo_msg = undo.undo_command()
        self.assertTrue(undo_msg.startswith("Undone:"))
        self.assertEqual(target.read_text(encoding="utf-8"), "before\n")

    def test_memory_update_with_undo_forgets_new_and_restores_old(self):
        mem_file = self.root / "long_term.json"
        chg_file = self.root / "changes.json"
        mem_file.write_text("{}", encoding="utf-8")
        with mock.patch.multiple(mm, MEMORY_PATH=mem_file, CHANGES_PATH=chg_file):
            mm.update_memory_with_undo({"notes": {"city": {"value": "Delhi"}}})
            self.assertEqual(mm.load_memory()["notes"]["city"]["value"], "Delhi")
            undo.undo_command()
            self.assertNotIn("city", mm.load_memory().get("notes", {}))

            mm.update_memory({"notes": {"city": {"value": "Mumbai"}}})
            mm.update_memory_with_undo({"notes": {"city": {"value": "Pune"}}})
            self.assertEqual(mm.load_memory()["notes"]["city"]["value"], "Pune")
            undo.undo_command()
            self.assertEqual(mm.load_memory()["notes"]["city"]["value"], "Mumbai")


class HandleRelativeUndoRaceTests(_UndoBase):
    def _replace_parent_after_check(self, parent: Path, moved: Path, target_name: str):
        state = {"swapped": False}

        def swap(_target, _operation):
            try:
                parent.rename(moved)
            except OSError:
                if os.name != "nt":
                    raise
                state["blocked"] = True
                return
            state["swapped"] = True
            parent.mkdir()
            (parent / target_name).write_text("outside sentinel", encoding="utf-8")

        return swap, state

    def test_parent_swap_before_unlink_cannot_redirect_outside(self):
        parent = self.root / "parent"
        moved = self.root / "parent-original"
        parent.mkdir()
        target = parent / "target.txt"
        undoable, before = undo.snapshot_file(target)
        self.assertTrue(undoable)
        target.write_text("tool output", encoding="utf-8")
        self.assertTrue(undo.push_file_write_undo("create target", target, before))

        outside = self.root / "outside"
        outside.mkdir()
        outside_target = outside / target.name
        outside_target.write_text("keep outside", encoding="utf-8")
        hook, state = self._replace_parent_after_check(parent, moved, target.name)
        with mock.patch.object(undo, "_before_destructive", side_effect=hook):
            result = undo.undo_command()

        self.assertTrue(result.startswith("Undone:"))
        self.assertEqual(outside_target.read_text(encoding="utf-8"), "keep outside")
        if state["swapped"]:
            self.assertFalse((moved / target.name).exists())
            self.assertEqual(target.read_text(encoding="utf-8"), "outside sentinel")
        else:
            self.assertFalse(target.exists())

    def test_parent_swap_before_replace_cannot_redirect_outside(self):
        parent = self.root / "parent"
        moved = self.root / "parent-original"
        parent.mkdir()
        target = parent / "target.txt"
        target.write_text("before", encoding="utf-8")
        undoable, before = undo.snapshot_file(target)
        self.assertTrue(undoable)
        target.write_text("tool output", encoding="utf-8")
        self.assertTrue(undo.push_file_write_undo("edit target", target, before))

        outside = self.root / "outside"
        outside.mkdir()
        outside_target = outside / target.name
        outside_target.write_text("keep outside", encoding="utf-8")
        hook, state = self._replace_parent_after_check(parent, moved, target.name)
        with mock.patch.object(undo, "_before_destructive", side_effect=hook):
            result = undo.undo_command()

        self.assertTrue(result.startswith("Undone:"))
        self.assertIn("Restored the previous contents", result)
        self.assertEqual(outside_target.read_text(encoding="utf-8"), "keep outside")
        if state["swapped"]:
            self.assertEqual((moved / target.name).read_text(encoding="utf-8"), "before")
            self.assertEqual(target.read_text(encoding="utf-8"), "outside sentinel")
        else:
            self.assertEqual(target.read_text(encoding="utf-8"), "before")


class WindowsUndoBackendImportTests(_UndoBase):
    def test_windows_backend_is_importable_and_fails_closed_off_windows(self):
        from core import undo_windows

        self.assertTrue(callable(undo_windows.undo_file_write))
        if os.name != "nt":
            with self.assertRaises(OSError):
                undo_windows.parent_identity(self.root / "target.txt")

    def test_rename_parent_handle_uses_minimal_access(self):
        from core import undo_windows

        path = self.root / "target.txt"
        expected = (
            undo_windows._FILE_ADD_FILE
            | undo_windows._FILE_TRAVERSE
            | undo_windows._FILE_READ_ATTRIBUTES
            | undo_windows._SYNCHRONIZE
        )
        sentinel = object()
        with mock.patch.object(
            undo_windows, "_open_parent_with_access", return_value=sentinel
        ) as opener:
            result = undo_windows._open_parent_for_rename(path)
        self.assertIs(result, sentinel)
        opener.assert_called_once_with(path, expected)

    def test_rename_buffer_includes_full_structure_and_filename(self):
        from core import undo_windows

        calls = []
        fake_kernel32 = SimpleNamespace(
            SetFileInformationByHandle=lambda *args: calls.append(args) or True
        )
        with mock.patch.object(undo_windows, "_KERNEL32", fake_kernel32):
            undo_windows._rename_relative(
                undo_windows._HANDLE(1234),
                undo_windows._HANDLE(5678),
                "restored.txt",
            )

        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1], undo_windows._FILE_RENAME_INFO_EX)
        self.assertEqual(
            calls[0][3],
            max(
                undo_windows.ctypes.sizeof(undo_windows._RenameInfo),
                undo_windows._RenameInfo.FileName.offset
                + len("restored.txt".encode("utf-16-le")),
            ),
        )

    def test_rename_invalid_parameter_retries_without_posix_flag(self):
        from core import undo_windows

        calls = []
        outcomes = iter((False, True))

        def set_file_information(*args):
            info = undo_windows.ctypes.cast(
                args[2], undo_windows.ctypes.POINTER(undo_windows._RenameInfo)
            ).contents
            calls.append((args[1], int(info.Flags), int(info.RootDirectory or 0)))
            return next(outcomes)

        error = OSError(22, "invalid parameter")
        error.winerror = 87
        fake_kernel32 = SimpleNamespace(
            SetFileInformationByHandle=set_file_information
        )
        with mock.patch.object(undo_windows, "_KERNEL32", fake_kernel32), mock.patch.object(
            undo_windows, "_win_error", return_value=error
        ):
            undo_windows._rename_relative(
                undo_windows._HANDLE(1234),
                undo_windows._HANDLE(5678),
                "restored.txt",
            )

        self.assertEqual(calls, [
            (undo_windows._FILE_RENAME_INFO_EX,
             undo_windows._FILE_RENAME_REPLACE | undo_windows._FILE_RENAME_POSIX,
             5678),
            (undo_windows._FILE_RENAME_INFO_EX,
             undo_windows._FILE_RENAME_REPLACE,
             5678),
        ])



if __name__ == "__main__":
    unittest.main()
