"""Offline regression checks for native output parsing and unit conversion."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run_carsim


class NativeOutputTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.job = Path(self.directory.name)
        self.config = {"timestep_s": 0.005, "output_every_steps": 10}
        self.road = [(0., 0.), (300., 0.)]
        self.speed = [(0., 20.), (300., 20.)]
        self.metadata = {"VsChannelGroup": {
            "XUnits": "s",
            "Channels": [{"Name Aliases": [name], "Units": unit} for name, unit in
                         [("Station", "m"), ("Vx", "km/h"), ("Ax", "g"), ("Az", "g")]],
        }}
        self.write_metadata()
        with (self.job / "raw.csv").open("w", newline="", encoding="utf-8") as handle:
            handle.write("Synthetic parser fixture\n")
            writer = csv.writer(handle)
            writer.writerow(["Time", "Az", "Station", "Ax", "Vx"])
            for index in range(301):
                writer.writerow([index * .05, .2, float(index), -.1, 72.])

    def write_metadata(self):
        (self.job / "raw.vs").write_text(json.dumps(self.metadata), encoding="utf-8")

    def test_header_order_and_si_units(self):
        result = run_carsim.validate_output(self.job, self.config, self.road, self.speed)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["rows"], 301)
        with (self.job / "response_si.csv").open(encoding="utf-8") as handle:
            row = next(csv.DictReader(handle))
        self.assertAlmostEqual(float(row["speed_ms"]), 20.)
        self.assertAlmostEqual(float(row["az_ms2"]), 1.96133)
        self.assertAlmostEqual(float(row["ax_ms2"]), -.980665)
        self.assertAlmostEqual(result["output_dt_s"], .05)
        self.assertAlmostEqual(result["speed_tracking_rmse_ms"], 0.)

    def test_different_acceleration_unit_requires_review(self):
        self.metadata["VsChannelGroup"]["Channels"][-1]["Units"] = "m/s^2"
        self.write_metadata()
        with self.assertRaisesRegex(ValueError, "Inspect raw.vs"):
            run_carsim.validate_output(self.job, self.config, self.road, self.speed)

    def test_incomplete_road_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "did not cover"):
            run_carsim.validate_output(self.job, self.config, [(0., 0.), (400., 0.)], self.speed)

    def test_missing_configuration_explains_setup(self):
        result = subprocess.run(
            [sys.executable, str(Path(run_carsim.__file__)), "--config", str(self.job / "missing.json")],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("Copy config.example.json", result.stderr)


if __name__ == "__main__":
    unittest.main()
