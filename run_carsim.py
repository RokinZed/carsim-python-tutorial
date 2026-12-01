"""One independent CarSim DLL run using a complete vehicle template and SI CSVs."""
from __future__ import annotations

import argparse
import bisect
import csv
import ctypes
import hashlib
import json
import math
import os
from pathlib import Path
import re
import statistics
import struct
import subprocess
import sys
import time
import uuid

G = 9.80665


def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_curve(path, value_column):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    points = [(float(row["station_m"]), float(row[value_column])) for row in rows]
    if len(points) < 2 or any(not math.isfinite(v) for point in points for v in point):
        raise ValueError(f"Invalid curve in {path}")
    if points[0][0] != 0 or any(b[0] <= a[0] for a, b in zip(points, points[1:])):
        raise ValueError(f"Stations must start at 0 and strictly increase in {path}")
    return points


def set_scalar(text, key, value):
    pattern = rf"(?m)^{re.escape(key)}[ \t]+[^\r\n]*$"
    replacement = f"{key} {value}"
    text, count = re.subn(pattern, lambda _: replacement, text)
    return text if count else text + "\n" + replacement + "\n"


def prepare(config_path):
    config_path = config_path.resolve()
    config = json.loads(config_path.read_text(encoding="utf-8-sig"))
    for key in ["dll", "data_dir", "template", "road_csv", "speed_csv", "output_root"]:
        path = Path(config[key]).expanduser()
        config[key] = str((config_path.parent / path).resolve() if not path.is_absolute() else path.resolve())
    for key in ["dll", "template", "road_csv", "speed_csv"]:
        if not Path(config[key]).is_file():
            raise FileNotFoundError(f"Check config field {key}: {config[key]}")
    if not Path(config["data_dir"]).is_dir():
        raise FileNotFoundError(config["data_dir"])
    if os.name != "nt" or struct.calcsize("P") != 8:
        raise RuntimeError("This example requires 64-bit Windows Python and the 64-bit CarSim solver.")
    road = read_curve(Path(config["road_csv"]), "elevation_m")
    speed = read_curve(Path(config["speed_csv"]), "speed_ms")
    length = road[-1][0]
    if length <= 0 or speed[-1][0] < length or min(v for _, v in speed) <= 0:
        raise ValueError("Speed must be positive and cover the entire positive-length road.")
    if config["timestep_s"] <= 0 or not isinstance(config["output_every_steps"], int) or config["output_every_steps"] < 1:
        raise ValueError("Invalid solver/output timestep.")

    text = Path(config["template"]).read_text(encoding="utf-8-sig")
    if not text.lstrip().startswith("PARSFILE"):
        raise ValueError("Use a complete PARSFILE/echo vehicle template.")
    lines = text.rstrip().splitlines()
    if lines[-1].strip() != "END":
        raise ValueError("The complete template must end with a standalone END line.")
    text = "\n".join(lines[:-1]) + "\n"
    for key in ["ROAD_ZS_TABLE(1)", "SPEED_TARGET_S_TABLE(1)"]:
        text = re.sub(rf"(?ms)^{re.escape(key)}[^\n]*\n.*?^ENDTABLE[^\n]*\n?", "", text)
    for pattern in [
        r"^ROAD_ZS_CONSTANT\(1\).*",
        r"^SPEED_TARGET(?:_S)?_CONSTANT\(1\).*",
        r"^SPEED_TARGET_COMBINE\(1\).*",
        r"^SET_UNITS SPEED_TARGET_S_TABLE\(1\).*",
        r"^WRT_.*",
    ]:
        text = re.sub(pattern, "", text, flags=re.M)
    values = {
        "SEGMENT_LENGTH(1,1)": length, "SSTART": 0, "SSTOP": length,
        "TSTOP": config["simulation_time_limit_s"], "OPT_STOP": 1,
        "MU_ROAD_CONSTANT(1)": .85, "OPT_VS_FILETYPE": 4,
        "TSTEP": config["timestep_s"], "IPRINT": config["output_every_steps"],
        "OPT_ERROR_DIALOG": 0, "OPT_ERROR_SHOW_ALL": 0,
        "OPT_ALL_WRITE": 0, "OPT_WRITE": 1, "OPT_DATAFMT": 2,
    }
    for key, value in values.items():
        text = set_scalar(text, key, value)
    road_table = ["ROAD_ZS_TABLE(1) LINEAR_FLAT"]
    road_table.extend(f" {station:.6f}, {height:.9f}" for station, height in road)
    road_table.append("ENDTABLE")
    speed_table = ["SPEED_TARGET_CONSTANT(1) 0", "SPEED_TARGET_COMBINE(1) ADD",
                   "SET_UNITS SPEED_TARGET_S_TABLE(1) km/h ;", "SPEED_TARGET_S_TABLE(1) LINEAR"]
    speed_table.extend(f" {station:.6f}, {velocity * 3.6:.7f}" for station, velocity in speed)
    speed_table.append("ENDTABLE")
    text += "\n" + "\n".join(road_table + speed_table)
    text += "\nWRT_Time\nWRT_Station\nWRT_Vx\nWRT_Ax\nWRT_Az\nEND\n"

    job_id = time.strftime("run_%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:8]
    job = Path(config["output_root"]) / job_id
    job.mkdir(parents=True, exist_ok=False)
    (job / "input.par").write_text(text, encoding="utf-8")
    # Retain the escaped Windows paths used in the original successful pipeline.
    sim_lines = ["SIMFILE"]
    for key, filename in [("INPUT", "input.par"), ("ECHO", "echo.par"), ("FINAL", "end.par"),
                          ("LOGFILE", "run.log"), ("ERDFILE", "raw.csv")]:
        sim_lines.append(key + " " + str(job / filename).replace("\\", "\\\\"))
    sim_lines.extend(["DATADIR " + config["data_dir"], "DLLFILE " + config["dll"], "END"])
    (job / "run.sim").write_text("\n".join(sim_lines) + "\n", encoding="utf-8")
    write_json(job / "resolved_config.json", config)
    write_json(job / "input_hashes.json", {key: digest(config[key]) for key in ["dll", "template", "road_csv", "speed_csv"]})
    return job, config, road, speed


def native_child(job):
    """Load and release native state within a separate process for this single run."""
    config = json.loads((job / "resolved_config.json").read_text(encoding="utf-8"))
    started = time.perf_counter()
    try:
        os.chdir(job)
        with os.add_dll_directory(str(Path(config["dll"]).parent)):
            solver = ctypes.CDLL(config["dll"])
            solver.vs_run.argtypes = [ctypes.c_char_p]
            solver.vs_run.restype = ctypes.c_int
            solver.vs_get_error_message.argtypes = []
            solver.vs_get_error_message.restype = ctypes.c_char_p
            solver.vs_get_version_product.argtypes = []
            solver.vs_get_version_product.restype = ctypes.c_char_p
            version = (solver.vs_get_version_product() or b"").decode("utf-8", errors="replace")
            code = int(solver.vs_run(str(job / "run.sim").encode("utf-8")))
            message = (solver.vs_get_error_message() or b"").decode("utf-8", errors="replace")
            write_json(job / "native_status.json", {"return_code": code, "error_message": message,
                       "solver_version": version, "wall_seconds": time.perf_counter() - started})
            return 0 if code == 0 else 1
    except Exception as error:
        write_json(job / "native_status.json", {"error": repr(error), "wall_seconds": time.perf_counter() - started})
        return 1


def interpolate(points, station):
    index = min(max(bisect.bisect_right([p[0] for p in points], station) - 1, 0), len(points) - 2)
    left, right = points[index:index + 2]
    fraction = min(max((station - left[0]) / (right[0] - left[0]), 0.), 1.)
    return left[1] + fraction * (right[1] - left[1])


def validate_output(job, config, road, speed):
    metadata = json.loads((job / "raw.vs").read_text(encoding="utf-8-sig"))
    if metadata["VsChannelGroup"].get("XUnits") != "s":
        raise ValueError("Expected time in seconds. Inspect raw.vs before conversion.")
    units = {}
    for channel in metadata["VsChannelGroup"]["Channels"]:
        for alias in channel.get("Name Aliases", []):
            units[alias] = channel.get("Units")
    expected = {"Station": "m", "Vx": "km/h", "Ax": "g", "Az": "g"}
    if any(units.get(key) != unit for key, unit in expected.items()):
        raise ValueError(f"Inspect raw.vs before conversion. Expected {expected}, observed {units}")
    with (job / "raw.csv").open(encoding="utf-8-sig", newline="") as handle:
        for line in handle:
            fields = [value.strip() for value in line.strip().split(",")]
            if {"Time", "Station", "Vx", "Ax", "Az"}.issubset(fields):
                break
        else:
            raise ValueError("Required CSV header not found.")
        reader = csv.DictReader(handle, fieldnames=fields, skipinitialspace=True)
        rows = []
        for record in reader:
            if not record.get("Time"):
                continue
            row = [float(record[key]) for key in ["Time", "Station", "Vx", "Ax", "Az"]]
            if not all(math.isfinite(value) for value in row):
                raise ValueError("Nonfinite native output.")
            row[2] /= 3.6
            row[3] *= G
            row[4] *= G
            rows.append(row + [interpolate(speed, row[1])])
    if len(rows) < 100 or rows[-1][1] < road[-1][0] - .5:
        raise ValueError("Native simulation did not cover the requested road.")
    if any(b[0] <= a[0] or b[1] < a[1] for a, b in zip(rows, rows[1:])):
        raise ValueError("Nonmonotonic time or station.")
    if min(row[2] for row in rows) <= 0:
        raise ValueError("Nonpositive actual speed.")
    intervals = [b[0] - a[0] for a, b in zip(rows, rows[1:])]
    expected_dt = config["timestep_s"] * config["output_every_steps"]
    if max(abs(dt - expected_dt) for dt in intervals) > 1e-7:
        raise ValueError("Observed output interval differs from TSTEP*IPRINT.")
    with (job / "response_si.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["time_s", "station_m", "speed_ms", "ax_ms2", "az_ms2", "command_speed_ms"])
        writer.writerows(rows)
    metrics = {"status": "PASS", "rows": len(rows), "end_station_m": rows[-1][1],
               "duration_s": rows[-1][0] - rows[0][0], "output_dt_s": statistics.median(intervals),
               "actual_initial_speed_ms": rows[0][2], "command_initial_speed_ms": speed[0][1],
               "speed_tracking_rmse_ms": math.sqrt(statistics.mean((r[2] - r[5]) ** 2 for r in rows)),
               "az_rms_ms2": math.sqrt(statistics.mean(r[4] ** 2 for r in rows)), "units": units,
               "raw_sha256": digest(job / "raw.csv"), "si_sha256": digest(job / "response_si.csv")}
    write_json(job / "validation.json", metrics)
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path(__file__).with_name("config.json"))
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--native-child", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.native_child:
        return native_child(args.native_child.resolve())
    if not args.config.is_file():
        parser.error("Configuration missing. Copy config.example.json to config.json and edit your CarSim paths.")
    job, config, road, speed = prepare(args.config)
    print(f"Prepared {job}", flush=True)
    if args.prepare_only:
        return 0
    with (job / "native_console.log").open("w", encoding="utf-8") as console:
        try:
            result = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--native-child", str(job)],
                                    stdout=console, stderr=subprocess.STDOUT, timeout=config["wall_timeout_s"])
        except subprocess.TimeoutExpired:
            write_json(job / "validation.json", {"status": "TIMEOUT", "wall_timeout_s": config["wall_timeout_s"]})
            print(f"Solver timed out. Inspect {job}", flush=True)
            return 1
    if result.returncode != 0:
        write_json(job / "validation.json", {"status": "FAILED", "child_return_code": result.returncode})
        print(f"Native call failed. Inspect native_status.json, run.log and native_console.log in {job}", flush=True)
        return 1
    try:
        metrics = validate_output(job, config, road, speed)
    except Exception as error:
        write_json(job / "validation.json", {"status": "FAILED_OUTPUT_VALIDATION", "error": repr(error)})
        print(f"Output validation failed: {error}. Files retained in {job}", flush=True)
        return 1
    print(json.dumps(metrics, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
