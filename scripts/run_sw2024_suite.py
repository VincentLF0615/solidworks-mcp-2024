"""Run SolidWorks integration tests in small, isolated batches.

Each batch starts a fresh SolidWorks process, waits until its COM server is
ready, runs at most --batch-size tests, then stops only the process it started.
This avoids the commit-memory growth that makes a single long SolidWorks test
session fail after a few dozen documents.

Example:
    python scripts/run_sw2024_suite.py --batch-size 8 --output-dir _test-results
"""

from __future__ import annotations

import argparse
import os
import pathlib
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

import pythoncom
import win32com.client


def collect_tests(root: pathlib.Path) -> list[str]:
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-m", "solidworks", "-p", "no:cacheprovider"],
        cwd=root, capture_output=True, text=True, errors="replace",
    )
    if result.returncode not in (0, 5):
        raise RuntimeError(f"pytest collection failed:\n{result.stdout}\n{result.stderr}")
    return [line.strip() for line in result.stdout.splitlines() if "::" in line and not line.startswith(" ")]


def solidworks_executable(explicit: str | None) -> str:
    if explicit:
        return explicit
    candidates = [
        r"D:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\SLDWORKS.exe",
        r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\SLDWORKS.exe",
    ]
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
    raise RuntimeError("SolidWorks executable not found; pass --solidworks-exe.")


def solidworks_running() -> bool:
    result = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq SLDWORKS.exe", "/FO", "CSV", "/NH"],
        capture_output=True, text=True, errors="replace",
    )
    return "SLDWORKS.EXE" in result.stdout.upper()


def wait_ready(process: subprocess.Popen, timeout: float = 120.0) -> None:
    deadline = time.time() + timeout
    pythoncom.CoInitialize()
    try:
        while time.time() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f"SolidWorks exited during startup with code {process.returncode}")
            try:
                app = win32com.client.GetActiveObject("SldWorks.Application")
                if app is not None and app.RevisionNumber:
                    return
            except Exception:
                time.sleep(2)
        raise RuntimeError("SolidWorks did not expose its COM server in time")
    finally:
        pythoncom.CoUninitialize()


def stop_process(process: subprocess.Popen) -> None:
    if process.poll() is None:
        subprocess.run(["taskkill", "/PID", str(process.pid), "/F", "/T"],
                       capture_output=True, text=True, errors="replace")
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass


def junit_summary(path: pathlib.Path) -> dict:
    if not path.exists():
        return {"tests": 0, "failures": 0, "errors": 0, "skipped": 0, "failed_nodes": []}
    root = ET.parse(path).getroot()
    cases = list(root.iter("testcase"))
    failed = []
    for case in cases:
        failure = case.find("failure")
        error = case.find("error")
        if failure is not None or error is not None:
            node = f"{case.attrib.get('classname')}::{case.attrib.get('name')}"
            detail = failure if failure is not None else error
            failed.append({"node": node, "message": detail.attrib.get("message", "")})
    return {
        "tests": len(cases),
        "failures": sum(c.find("failure") is not None for c in cases),
        "errors": sum(c.find("error") is not None for c in cases),
        "skipped": sum(c.find("skipped") is not None for c in cases),
        "failed_nodes": failed,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=str(pathlib.Path(__file__).resolve().parents[1]))
    parser.add_argument("--output-dir", default="_test-results")
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--batch-timeout", type=float, default=600.0, help="seconds allowed for one pytest batch")
    parser.add_argument("--start", type=int, default=0, help="first batch index, for resuming")
    parser.add_argument("--max-batches", type=int, help="stop after this many batches (smoke testing the runner)")
    parser.add_argument("--solidworks-exe")
    args = parser.parse_args()
    if solidworks_running():
        raise RuntimeError("SOLIDWORKS is already running; close it before this isolated test run.")
    root = pathlib.Path(args.root).resolve()
    output = pathlib.Path(args.output_dir)
    if not output.is_absolute():
        output = root / output
    output.mkdir(parents=True, exist_ok=True)
    tests = collect_tests(root)
    batches = [tests[i:i + args.batch_size] for i in range(0, len(tests), args.batch_size)]
    print(f"collected {len(tests)} tests in {len(batches)} batches", flush=True)
    executable = solidworks_executable(args.solidworks_exe)
    all_results = []
    for index, batch in enumerate(batches):
        if index < args.start:
            continue
        if args.max_batches is not None and index >= args.start + args.max_batches:
            break
        xml = output / f"batch-{index:03}.xml"
        log = output / f"batch-{index:03}.log"
        print(f"[batch {index + 1}/{len(batches)}] {len(batch)} tests", flush=True)
        process = subprocess.Popen([executable], cwd=root)
        try:
            wait_ready(process)
            with open(log, "w", encoding="utf-8") as handle:
                try:
                    result = subprocess.run(
                        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=short",
                         f"--junitxml={xml}", *batch],
                        cwd=root, stdout=handle, stderr=subprocess.STDOUT, text=True, errors="replace",
                        timeout=args.batch_timeout,
                    )
                except subprocess.TimeoutExpired:
                    handle.write(f"\nBATCH TIMEOUT after {args.batch_timeout:g} seconds\n")
                    summary = {
                        "tests": len(batch), "failures": 0, "errors": 1, "skipped": 0,
                        "failed_nodes": [{"node": f"batch-{index:03}", "message": f"timeout after {args.batch_timeout:g}s"}],
                    }
                    returncode = 124
                else:
                    summary = junit_summary(xml)
                    returncode = result.returncode
            summary.update({"batch": index, "returncode": returncode, "log": str(log), "xml": str(xml)})
            all_results.append(summary)
            print(f"  tests={summary['tests']} failures={summary['failures']} errors={summary['errors']} "
                  f"skipped={summary['skipped']} rc={returncode}", flush=True)
            for failed in summary["failed_nodes"]:
                print(f"  FAIL {failed['node']}: {failed['message'][:160]}", flush=True)
        finally:
            stop_process(process)
            time.sleep(2)
    report = output / "summary.json"
    import json
    report.write_text(json.dumps({"batches": all_results}, ensure_ascii=False, indent=2), encoding="utf-8")
    totals = {key: sum(item[key] for item in all_results) for key in ("tests", "failures", "errors", "skipped")}
    print(f"TOTAL {totals}; report={report}", flush=True)
    return 1 if totals["failures"] or totals["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
