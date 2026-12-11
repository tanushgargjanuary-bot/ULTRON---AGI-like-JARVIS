"""Tests for Pillar 3 & 4 modules: ui_events, media_control, worktree_isolation, audio_viseme."""
from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from actions.media_control import TOOL as MEDIA_TOOL, media_control
from core import audio_viseme, ui_events
from core.worktree_isolation import WorktreeSession

ROOT = Path(__file__).resolve().parents[1]


class UiEventsTests(unittest.TestCase):
    def test_wait_for_window_returns_first_match(self):
        with patch("core.ui_events.find_window_titles", return_value=["Visual Studio Code"]):
            self.assertEqual(ui_events.wait_for_window("code", timeout_s=0.1), "Visual Studio Code")

    def test_wait_for_window_times_out_cleanly(self):
        with patch("core.ui_events.find_window_titles", return_value=[]):
            self.assertIsNone(ui_events.wait_for_window("nonexistent-xyz", timeout_s=0.05, poll_s=0.01))


class MediaControlTests(unittest.TestCase):
    def test_rejects_unsupported_action(self):
        res = media_control({"action": "teleport"})
        self.assertTrue(res.startswith("status=failed"))
        self.assertEqual(MEDIA_TOOL["name"], "media_control")

    def test_dispatches_valid_action_with_mocked_vk(self):
        with patch("actions.media_control._OS", "Windows"), \
             patch("actions.media_control._send_vk") as send_vk:
            res = media_control({"action": "play_pause"})
        self.assertTrue(res.startswith("status=done"))
        send_vk.assert_called_once_with(0xB3)


class WorktreeIsolationTests(unittest.TestCase):
    def test_worktree_session_creates_and_cleans_up(self):
        with WorktreeSession(ROOT) as wt:
            self.assertTrue(wt.is_dir())
            self.assertTrue((wt / "main.py").is_file())
        self.assertFalse(wt.exists())


class AudioVisemeTests(unittest.TestCase):
    def test_pcm_level_and_visemes_handle_silence_and_tone(self):
        self.assertEqual(audio_viseme._pcm_level([]), 0.0)
        tone = (np.sin(np.linspace(0, 40 * np.pi, 2048)) * 3000).astype(np.int16)
        self.assertGreater(audio_viseme._pcm_level(tone), 0.0)
        frames = audio_viseme._pcm_visemes(tone)
        self.assertGreater(len(frames), 0)


if __name__ == "__main__":
    unittest.main()
