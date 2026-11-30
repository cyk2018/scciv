import os
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class SichuanCheckCommandTests(unittest.TestCase):
    def test_pipeline_check_accepts_the_sichuan_data_contract(self):
        env = {**os.environ, "PYTHONPATH": "."}
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "-m", "pipeline", "check"],
            cwd=ROOT,
            env=env,
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Sichuan data contracts", result.stdout)
        self.assertIn("0 fail", result.stdout)


if __name__ == "__main__":
    unittest.main()
