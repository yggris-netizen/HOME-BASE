from __future__ import annotations

import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from store_common import EXIT_ERROR, EXIT_OK, scan_secret_lines
import release


class SecretsAndReleaseTests(unittest.TestCase):
    def test_a19_trap_files_and_env_example_in_archive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / "vault"
            out_zip = Path(tmp) / "out" / "bundle.zip"
            vault.mkdir(parents=True)
            subprocess.run(["git", "init", str(vault)], capture_output=True, check=True)
            subprocess.run(["git", "-C", str(vault), "config", "user.email", "t@example.com"], capture_output=True, check=True)
            subprocess.run(["git", "-C", str(vault), "config", "user.name", "Tester"], capture_output=True, check=True)

            # Construct synthetic test token in parts
            tok_prefix = "ghp_"
            tok_body = "AbCdEfGhIjKlMnOpQrStUvWxYz123456"
            fake_secret = tok_prefix + tok_body

            (vault / ".env.local").write_text(f"GITHUB_TOKEN={fake_secret}\n", encoding="utf-8")
            (vault / "_private").mkdir()
            (vault / "_private" / "secret.txt").write_text(fake_secret + "\n", encoding="utf-8")
            (vault / ".env.example").write_text("GITHUB_TOKEN=EXAMPLE_VALUE\n", encoding="utf-8")
            (vault / "README.md").write_text("# Demo\n", encoding="utf-8")

            subprocess.run(["git", "-C", str(vault), "add", ".env.example", "README.md"], capture_output=True, check=True)
            subprocess.run(["git", "-C", str(vault), "commit", "-m", "init"], capture_output=True, check=True)

            out = io.StringIO()
            with mock.patch("sys.stdout", out):
                rc = release.main(["--vault", str(vault), "--out", str(out_zip)])
            self.assertEqual(rc, EXIT_OK)
            self.assertTrue(out_zip.exists())
            with zipfile.ZipFile(out_zip, "r") as zf:
                names = set(zf.namelist())
            self.assertIn(".env.example", names)
            self.assertNotIn(".env.local", names)
            self.assertNotIn("_private/secret.txt", names)

    def test_a20_remote_token_blocks_archive_without_leaking_value(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / "vault"
            out_zip = Path(tmp) / "out" / "bad.zip"
            vault.mkdir(parents=True)
            subprocess.run(["git", "init", str(vault)], capture_output=True, check=True)
            subprocess.run(["git", "-C", str(vault), "config", "user.email", "t@example.com"], capture_output=True, check=True)
            subprocess.run(["git", "-C", str(vault), "config", "user.name", "Tester"], capture_output=True, check=True)
            (vault / "README.md").write_text("# Demo\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(vault), "add", "README.md"], capture_output=True, check=True)
            subprocess.run(["git", "-C", str(vault), "commit", "-m", "init"], capture_output=True, check=True)

            secret_val = "SuperSecretValue998877665544332211"
            subprocess.run(
                ["git", "-C", str(vault), "remote", "add", "origin", f"https://example.com/repo.git?token={secret_val}"],
                capture_output=True,
                check=True,
            )

            err = io.StringIO()
            with mock.patch("sys.stderr", err):
                rc = release.main(["--vault", str(vault), "--out", str(out_zip)])
            self.assertEqual(rc, EXIT_ERROR)
            self.assertFalse(out_zip.exists())
            self.assertIn("origin", err.getvalue())
            self.assertNotIn(secret_val, err.getvalue())

    def test_scan_secret_lines_skips_example_and_placeholder(self) -> None:
        sample = "API_KEY=EXAMPLE_KEY_1234567890\nTOKEN=<YOUR_TOKEN_HERE_1234567890>\n"
        self.assertEqual(scan_secret_lines(sample), [])


if __name__ == "__main__":
    unittest.main()
