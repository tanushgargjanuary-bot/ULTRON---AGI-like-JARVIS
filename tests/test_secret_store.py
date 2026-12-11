"""Tests for core/secret_store.py — reversible Windows DPAPI secret protection."""
from __future__ import annotations

import platform
import unittest
from unittest.mock import patch

from core import secret_store


class SecretStoreTests(unittest.TestCase):
    def test_mapping_roundtrip_preserves_non_secret_fields(self):
        cfg = {
            "gemini_api_key": "test-secret-key-1234",
            "groq_api_key": "",
            "voice": "Puck",
        }
        protected = secret_store.protect_mapping(cfg, ["gemini_api_key", "groq_api_key"])
        self.assertEqual(protected["voice"], "Puck")
        self.assertEqual(protected["groq_api_key"], "")
        if platform.system() == "Windows" and secret_store.is_dpapi_supported():
            self.assertTrue(secret_store.is_protected(protected["gemini_api_key"]))
            self.assertNotIn("test-secret-key-1234", protected["gemini_api_key"])
        restored = secret_store.unprotect_mapping(protected, ["gemini_api_key", "groq_api_key"])
        self.assertEqual(restored, cfg)

    def test_unprotect_passes_through_plaintext_seamlessly(self):
        self.assertEqual(secret_store.unprotect_secret("plain-key"), "plain-key")
        self.assertEqual(secret_store.protect_secret(""), "")

    def test_non_windows_fallback_passes_through_unless_required(self):
        with patch("core.secret_store.is_dpapi_supported", return_value=False):
            self.assertEqual(secret_store.protect_secret("abc"), "abc")
            with self.assertRaises(RuntimeError):
                secret_store.protect_secret("abc", require_dpapi=True)
            with self.assertRaises(RuntimeError):
                secret_store.unprotect_secret("dpapi:v1:AAAA")


if __name__ == "__main__":
    unittest.main()
