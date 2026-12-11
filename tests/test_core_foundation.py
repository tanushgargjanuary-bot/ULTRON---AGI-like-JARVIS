"""Behavioral tests closing the remaining MAP.md module-coverage gaps:
core/avatar_mesh.py, core/platform_support.py, and core/viseme.py.
"""
from __future__ import annotations

import unittest
from unittest.mock import patch

from core import avatar_mesh, orchestrator, platform_support, viseme


class AvatarMeshTests(unittest.TestCase):
    def test_get_head_mesh_produces_valid_geometry(self):
        mesh = avatar_mesh.get_head_mesh()
        self.assertGreater(mesh["n_face"], 400)
        self.assertGreater(mesh["n_head"], mesh["n_face"])
        self.assertEqual(mesh["verts"].shape[1], 3)
        self.assertEqual(mesh["normals"].shape, mesh["verts"].shape)
        self.assertEqual(mesh["faces"].shape[1], 3)
        self.assertIn("lips_out", mesh["landmarks"])


class PlatformSupportTests(unittest.TestCase):
    def test_detect_returns_support_contract(self):
        sup = platform_support.detect()
        self.assertIsInstance(sup, platform_support.Support)
        self.assertTrue(sup.os_name)

    def test_linux_session_detection(self):
        with patch.dict("os.environ", {"XDG_SESSION_TYPE": "wayland"}, clear=True):
            self.assertEqual(platform_support._linux_session(), "wayland")
        with patch.dict("os.environ", {"DISPLAY": ":0"}, clear=True):
            self.assertEqual(platform_support._linux_session(), "x11")


class VisemeTests(unittest.TestCase):
    def test_stream_blends_text_and_audio_frames(self):
        stream = viseme.VisemeStream()
        stream.feed_text("Hello world! Merhaba.")
        self.assertGreater(stream.pending, 0)
        frames = stream.frames([(0.0, 0.0, 0.0), (0.8, 0.4, 0.1), (0.6, 0.3, -0.2)], hop=0.05)
        self.assertEqual(len(frames), 3)
        self.assertEqual(frames[0], (0.0, 0.0, 0.0))
        self.assertTrue(0.0 <= frames[1][1] <= 1.0)
        self.assertTrue(-1.0 <= frames[1][2] <= 1.0)


class OrchestratorShimTests(unittest.TestCase):
    def test_engine_pipeline_reexports_core_orchestrator(self):
        from providers import engine_pipeline
        self.assertIs(engine_pipeline.PipelineEngine, orchestrator.PipelineEngine)


if __name__ == "__main__":
    unittest.main()
