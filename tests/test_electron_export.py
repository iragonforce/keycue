"""Run the optional Electron integration's pure Node tests in CI."""
import shutil
import subprocess
import unittest
from pathlib import Path


class TestElectronExporter(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node is unavailable")
    def test_electron_shim_contract(self):
        root = Path(__file__).resolve().parent.parent
        js = root / "integrations/electron/keycue-exporter.test.cjs"
        completed = subprocess.run(
            ["node", "--test", str(js)],
            cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, timeout=15,
        )
        self.assertEqual(completed.returncode, 0, completed.stdout)


if __name__ == "__main__":
    unittest.main()
