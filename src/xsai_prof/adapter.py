#!/usr/bin/env python3
"""XSAI workload correctness and RTL profiling adapter (Python standard library)."""
import argparse
import datetime as dt
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

if __name__ == '__main__' and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from xsai_prof.analysis.operator import roi
from xsai_prof.paths import ROOT, runtime_locks


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path, data):
    path = Path(path)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")
        temporary = f.name
    os.replace(temporary, path)


def revision(path):
    # A private snapshot inside a Git workspace must not inherit the containing
    # project's revision. Only an exact repository/worktree root has a revision.
    path = Path(path).resolve()
    top = subprocess.run(["git", "-C", str(path), "rev-parse", "--show-toplevel"],
                         text=True, capture_output=True)
    if top.returncode != 0 or Path(top.stdout.strip()).resolve() != path:
        return None
    result = subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"],
                            text=True, capture_output=True)
    return result.stdout.strip() if result.returncode == 0 else None


def source_identity(path):
    """Include working source changes, not only the upstream Git revision."""
    h = hashlib.sha256()
    files = sorted(p for p in path.rglob("*") if p.is_file()
                   and p.name != ".xsai-kda.lock"
                   and not set(p.relative_to(path).parts) & {".git", "build", "profile", "__pycache__"})
    for p in files:
        h.update(str(p.relative_to(path)).encode() + b"\0")
        h.update(bytes.fromhex(digest(p)))
    return {"revision": revision(path), "sha256": h.hexdigest()}


class Run:
    def __init__(self, args, kind):
        base = Path(args.runs).resolve()
        base.mkdir(parents=True, exist_ok=True)
        self.path = Path(tempfile.mkdtemp(prefix=dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + kind + "-", dir=base))
        self.data = {"schema_version": 1, "kind": kind, "status": "running",
                     "created_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                     "source": source_identity(Path(args.harness).resolve()) if args.harness else None, "commands": [],
                     "artifacts": {}, "selection": {"kernel": args.kernel, "case": args.case},
                     "backend": args.backend, "performance_eligible": False}
        self.save()

    def save(self):
        write_json(self.path / "manifest.json", self.data)

    def command(self, command, name, cwd=None, env=None):
        command = [str(x) for x in command]
        entry = {"argv": command, "cwd": str(cwd or ROOT), "log": name + ".log"}
        self.data["commands"].append(entry)
        self.save()
        print("+", " ".join(command), flush=True)
        with (self.path / entry["log"]).open("w") as output:
            with subprocess.Popen(command, cwd=cwd or ROOT, env=env,
                                  stdout=output, stderr=subprocess.STDOUT) as result:
                entry['pid'] = result.pid
                result.wait()
        entry["exit_code"] = result.returncode
        self.data["artifacts"][entry["log"]] = {"sha256": digest(self.path / entry["log"])}
        self.save()
        text = (self.path / entry["log"]).read_text(errors="replace")
        if result.returncode:
            print(text[-5000:], file=sys.stderr)
            raise RuntimeError(f"{name} failed ({result.returncode}); see {self.path / entry['log']}")
        return text

    def artifact(self, source, name=None):
        source = Path(source)
        target = self.path / (name or source.name)
        if source.resolve() != target.resolve():
            shutil.copy2(source, target)
        self.data["artifacts"][target.name] = {"sha256": digest(target)}
        self.save()
        return target

    def finish(self):
        self.data["status"] = "passed"
        self.save()
        print(f"Run: {self.path}")


def check_correctness(text):
    match = re.search(r"---\s+(\d+) passed,\s+(\d+) failed,\s+(\d+) skipped\s+---", text)
    if not match:
        raise RuntimeError("No workload correctness summary in output")
    passed, failed, skipped = map(int, match.groups())
    if failed or not passed:
        raise RuntimeError(f"Correctness gate rejected: {passed} passed, {failed} failed, {skipped} skipped")
    # Upstream counts every case outside KERNEL/CASE as skipped as well.
    return {"passed": passed, "failed": failed, "reported_skipped": skipped}


def performance_rows(text):
    rows = []
    # The operator description can contain spaces; parse numerical columns from the right.
    for line in text.splitlines():
        fields = line.split()
        if len(fields) < 10 or fields[-9] not in {"RVV-FP32", "CUTE-INT8", "SCALAR"}:
            continue
        try:
            numbers = list(map(float, fields[-8:-1]))
            peak = float(fields[-1].rstrip("%"))
        except ValueError:
            continue
        rows.append(dict(zip(["op", "unit", "cycles_per_run", "instret_per_run", "ipc",
                              "modeled_gops", "effective_gbps", "arithmetic_intensity",
                              "elements_per_cycle", "modeled_peak_pct"],
                             [" ".join(fields[:-9]), fields[-9], *numbers, peak])))
    if not rows or any(r["cycles_per_run"] <= 0 or not all(math.isfinite(v) for v in r.values() if isinstance(v, float)) for r in rows):
        raise RuntimeError("No positive workload performance measurements found")
    return rows


def hpm_measurements(text, event_coding=None):
    """Resolve selectors against this RTL build; preserve upstream labels as claims."""
    coding = {(r["group"].casefold(), int(r["id"])): r for r in (event_coding or [])}
    rows = []
    pattern = (r"\[xsai-[A-Za-z0-9_]+-hpm\] counter=(\d+) event=(\S+)\s+config=0x([0-9a-fA-F]+)"
               r"\s+total=\s*(\d+)\s+per_run=\s*([\d.eE+-]+)")
    for match in re.finditer(pattern, text):
        counter, label, encoded, total, per_run = match.groups()
        counter, selector = int(counter), int(encoded, 16)
        group = next((g for lo, hi, g in [(3, 10, "frontend"), (11, 18, "backend"),
                     (19, 26, "memblock"), (27, 31, "l2 cache")] if lo <= counter <= hi), None)
        ids = [(selector >> shift) & 1023 for shift in (0, 10, 20, 30)]
        events = [coding.get((group, event_id), {}) for event_id in ids]
        names = [event["name"].strip() if event.get("name") is not None else None
                 for event in events]
        operators = []
        for shift in (40, 45, 50):
            op = (selector >> shift) & 31
            operators.append("and" if op & 1 else "xor" if op & 2 else "add" if op & 4 else "or")
        value = float(per_run)
        if not math.isfinite(value) or value < 0:
            raise RuntimeError("Invalid HPM per-run count")
        resolved = all(name is not None for name in names)
        simple = ids[1:] == [0, 0, 0] and operators == ["or"] * 3
        rows.append({"counter": counter, "upstream_label": label, "group": group,
                     "config": "0x" + encoded, "total": int(total), "per_run": value,
                     "event_ids": ids, "rtl_event_names": names, "operators": operators,
                     "rtl_event_signals": [event.get("signal") for event in events],
                     "encoding_resolved": resolved,
                     "upstream_label_matches_rtl": label == names[0] if resolved and simple else None})
    if not rows:
        raise RuntimeError("HPM mode produced no parseable hardware counter rows")
    return rows


def validate_rtl_inputs(config, emu, dram_config=None):
    """Check an optional build receipt's emulator and external memory-model inputs."""
    try:
        receipt = json.loads(Path(config).read_text())
    except (ValueError, UnicodeError):
        return {}
    if not isinstance(receipt, dict):
        return {}
    expected = receipt.get("emulator", {}).get("sha256")
    if expected and digest(emu) != expected:
        raise RuntimeError("RTL build receipt does not match the emulator binary")
    inputs = receipt.get("runtime_inputs", [])
    ini = [entry for entry in inputs if Path(entry["path"]).suffix.lower() == ".ini"]
    if dram_config and len(ini) != 1:
        raise RuntimeError("A DRAM config override requires one recorded .ini input")
    for item in inputs:
        path = Path(config).resolve().parent / item["path"]
        if dram_config and item in ini:
            path = Path(dram_config).resolve()
        item["path"] = str(path)
        if not path.is_file() or digest(path) != item["sha256"]:
            raise RuntimeError(f"RTL runtime input changed or missing: {path}")
    return receipt


def selected(args):
    flags = ["--kernel", args.kernel] if args.kernel else []
    if args.case is not None:
        flags += ["--case", str(args.case)]
    return flags


def harness_lock(args):
    directory = Path(args.harness).resolve() / "build"
    directory.mkdir(parents=True, exist_ok=True)
    return (directory / ".xsai-kda.lock").open("a")


def image(args, run, mode, instrument="none"):
    # Independent workload checkouts still share nexus-am's generated archives.
    # Keep the lock outside AM_HOME so it does not change runtime provenance.
    lock_directory = runtime_locks()
    lock_directory.mkdir(parents=True, exist_ok=True)
    with (lock_directory / ".image-build.lock").open("a") as shared_lock:
        fcntl.flock(shared_lock, fcntl.LOCK_EX)
        return _image(args, run, mode, instrument)


def _image(args, run, mode, instrument="none"):
    if not os.environ.get("AM_HOME"):
        raise RuntimeError("AM_HOME must point to a nexus-am checkout; source xsai-env/env.sh or set it explicitly")
    harness = Path(args.harness).resolve()
    command = ["make", "-C", harness, "image", f"MODE={mode}", f"BACKEND={args.backend}",
               f"TOOLCHAIN={args.toolchain}", f"ARCH={args.arch}", f"RVV_ENABLE={args.rvv_enable}",
               f"HPM={'yes' if instrument == 'hpm' else 'no'}", f"HPM_PROFILE={args.hpm_profile}",
               f"PERFCCT_MARKERS={'yes' if instrument == 'trace' else 'no'}",
               f"PROFILE_DEBUG_INFO={'yes' if instrument == 'trace' else 'no'}"]
    if args.kernel:
        command += [f"KERNEL={args.kernel}"]
    if args.case is not None:
        command += [f"CASE={args.case}"]
    run.command(command, f"image-{mode}")
    stem = harness / f"test/build/test-ops-{args.arch}"
    binary = run.artifact(stem.with_suffix(".bin"), f"{mode}.bin")
    elf = run.artifact(stem.with_suffix(".elf"), f"{mode}.elf")
    if instrument == "trace" and (harness / ".xsai-prof-capture.json").is_file():
        from xsai_prof.collector.capture import instruction
        capture = json.loads((harness / ".xsai-prof-capture.json").read_text())
        if capture.get("ranges"):
            encodings = roi.elf_instruction_encodings(
                elf, args.objdump, args.objdump_mattr)
            expected = [1443, 1444]
            for stage in capture['ranges']['stages']:
                expected.extend((stage['begin_imm'], stage['end_imm']))
            if not all(instruction(i) in encodings.values() for i in expected):
                raise RuntimeError("Requested invocation/stage markers absent from linked ELF; verify kernel build flags/backend before RTL collection")
    run.data["build_environment"] = {key: os.environ.get(key) for key in ("AM_HOME", "LLVM_HOME", "RISCV", "MARCH")}
    run.data["runtime_source"] = source_identity(Path(os.environ["AM_HOME"]).resolve())
    run.data["rvv_enable"] = args.rvv_enable
    run.data["test_harness"] = {
        str(path.relative_to(harness)): digest(path)
        for path in sorted((harness / "test").iterdir())
        if path.is_file() and (path.suffix in {".c", ".h"} or path.name == "Makefile")
    }
    compiler_variables = ("CFLAGS", "CPPFLAGS", "CC_OPT", "ASFLAGS", "LDFLAGS", "PERF_MAX_RUNS", "PERF_TARGET_FLOPS", "PERF_CPU_HZ", "CMAKE_TOOLCHAIN_FILE")
    run.data["build_overrides"] = {key: os.environ.get(key) for key in compiler_variables}
    compiler = (Path(os.environ.get("LLVM_HOME", "")) / "bin/clang") if args.toolchain == "LLVM" else Path(shutil.which("riscv64-linux-gnu-gcc") or "missing")
    run.data["compiler"] = {"path": str(compiler), "sha256": digest(compiler)}
    run.data["toolchain"] = args.toolchain
    run.data["arch"] = args.arch
    run.save()
    return binary, elf


def analyze(args, run, database, elf):
    run.artifact(database, "chiseldb.db")
    run.artifact(elf, "profile.elf")
    profiler = Path(roi.__file__)
    command = [sys.executable, profiler, "--db", run.path / "chiseldb.db", "--elf", run.path / "profile.elf",
               "--output", run.path / "roi", "--window", str(args.window), "--top", str(args.top)]
    for option in ("objdump", "addr2line", "readelf", "objdump_mattr"):
        value = getattr(args, option, None)
        if value:
            command += ["--" + option.replace("_", "-"), value]
    run.data["analyzer"] = {"kind": "xsai-prof-roi", "sha256": digest(profiler)}
    run.data["analyzer"]["scope_adapter_sha256"] = digest(profiler)
    run.command(command, "analyze")
    expected = [run.path / "roi/hotspots.json", run.path / "roi/index.html"]
    if any(not p.is_file() for p in expected):
        raise RuntimeError("Analyzer exited without the required profiling reports")
    for p in expected:
        run.data["artifacts"][str(p.relative_to(run.path))] = {"sha256": digest(p)}
    for p in sorted((run.path / "roi").glob("*")):
        if p.is_file():
            run.data["artifacts"][str(p.relative_to(run.path))] = {"sha256": digest(p)}
    run.data["metric_semantics"] = "retirement gaps are attribution, not exclusive function execution time"


def rtl(args, run):
    from xsai_prof.collector.legacy import LegacyWorkload
    from xsai_prof.collector.rtl import execute
    from types import SimpleNamespace
    api = SimpleNamespace(harness_lock=harness_lock, image=image, check_correctness=check_correctness,
                          performance_rows=performance_rows, hpm_measurements=hpm_measurements,
                          analyze=analyze)
    return execute(args, run, LegacyWorkload(args, api))


def validate_nemu_configuration(home, backend):
    config = Path(home) / ".config"
    if backend == "ame":
        if not config.is_file() or "CONFIG_RVMATRIX=y" not in config.read_text().splitlines():
            raise RuntimeError("AME requires NEMU built with CONFIG_RVMATRIX=y; "
                               "use riscv64-matrix-xs_defconfig in a separate build")


def nemu(args, run):
    home = Path(args.nemu_home).resolve()
    runner = home / "build/riscv64-nemu-interpreter"
    if not runner.is_file() or not os.access(runner, os.X_OK):
        raise RuntimeError(f"Runnable NEMU unavailable: {runner}; a difftest -so library is not an executable")
    validate_nemu_configuration(home, args.backend)
    run.data.update(target="nemu", mode=args.mode,
                    runner={"path": str(runner), "sha256": digest(runner), "revision": revision(home)})
    runner = run.artifact(runner, "nemu-runner")
    if (home / ".config").is_file():
        run.artifact(home / ".config", "nemu.config")
    with harness_lock(args) as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        binary, _ = image(args, run, "test")
        text = run.command([runner, "-b", binary], "correctness", cwd=home)
        run.data["correctness"] = check_correctness(text)
        if args.mode == "perf":
            binary, _ = image(args, run, "perf")
            text = run.command([runner, "-b", binary], "perf", cwd=home)
            run.data["measurements"] = performance_rows(text)
    run.data["metric_semantics"] = "NEMU instruction/counter model for screening only; not XSAI RTL performance"


def load_run(path):
    path = Path(path).resolve()
    if path.is_dir():
        path /= "manifest.json"
    data = json.loads(path.read_text())
    if data.get("status") != "passed":
        raise RuntimeError(f"Run did not pass: {path}")
    for name, entry in data["artifacts"].items():
        artifact = path.parent / name
        if not artifact.is_file() or digest(artifact) != entry["sha256"]:
            raise RuntimeError(f"Artifact changed or missing: {artifact}")
    return data


PERFORMANCE_COMPARISON_FIELDS = ("selection", "rtl", "arch", "toolchain", "build_environment",
                                 "compiler", "runtime_source", "build_overrides", "rvv_enable",
                                 "test_harness", "workload_contract")


def compare_runs(baseline, candidate):
    for data in (baseline, candidate):
        if not data.get("performance_eligible") or data.get("target") != "rtl" or data.get("instrumentation") != "none":
            raise RuntimeError("Ranking requires uninstrumented RTL performance runs")
        check = data.get("correctness", {})
        if check.get("failed") != 0 or not check.get("passed") or check["passed"] != len(data.get("measurements", [])):
            raise RuntimeError("Ranking requires a passing correctness gate")
    for key in PERFORMANCE_COMPARISON_FIELDS:
        if baseline.get(key) != candidate.get(key):
            raise RuntimeError(f"Incomparable runs: {key} differs")
    old = {(r["op"], r["unit"]): r for r in baseline["measurements"]}
    new = {(r["op"], r["unit"]): r for r in candidate["measurements"]}
    if len(old) != len(baseline["measurements"]) or len(new) != len(candidate["measurements"]):
        raise RuntimeError("Ambiguous comparison: duplicate operator descriptions")
    if any(not math.isfinite(r["cycles_per_run"]) or r["cycles_per_run"] <= 0 for r in [*old.values(), *new.values()]):
        raise RuntimeError("Ranking requires finite, positive cycles")
    if not old or old.keys() != new.keys():
        raise RuntimeError("Incomparable runs: operator shapes or units differ")
    return [{"op": op, "unit": unit, "baseline_cycles": old[(op, unit)]["cycles_per_run"],
             "candidate_cycles": new[(op, unit)]["cycles_per_run"],
             "speedup": old[(op, unit)]["cycles_per_run"] / new[(op, unit)]["cycles_per_run"]}
            for op, unit in old]


def main():
    from xsai_prof import reports
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--harness", type=Path)
    p.add_argument("--noop-home", default=os.environ.get("NOOP_HOME"))
    p.add_argument("--nemu-home", default=os.environ.get("NEMU_HOME"))
    p.add_argument("--runs", default=str(ROOT / "runs"))
    sub = p.add_subparsers(dest="command", required=True)
    reports.add_parser(sub)
    for name in ("rtl", "nemu", "analyze"):
        s = sub.add_parser(name)
        s.add_argument("--kernel", default="matmul" if name != "analyze" else None)
        s.add_argument("--case", type=int)
        s.add_argument("--backend", choices=["generic", "scalar", "rvv", "ame", "triton"], default="generic")
        if name in {"rtl", "nemu"}:
            s.add_argument("--mode", choices=["test", "perf", "hpm", "trace"] if name == "rtl" else ["test", "perf"], default="perf")
            s.add_argument("--arch", default="riscv64-xs")
            s.add_argument("--toolchain", choices=["LLVM", "GNU"], default="LLVM")
            s.add_argument("--rvv-enable", choices=["yes", "no"], default="no")
            s.add_argument("--hpm-profile", choices=["memstall", "default"], default="memstall")
        if name == "rtl":
            for name in ('emulator', 'trace-db-dir', 'dram-config'):
                s.add_argument('--' + name, type=Path)
            s.add_argument("--rtl-config", required=True, help="RTL build configuration file, hashed for comparability")
            s.add_argument("--isolate-outputs", action="store_true", help="Use per-run DRAMsim3 output directories (non-trace workers)")
            s.add_argument("--trace-scope", default="full", help="Reviewed observer scope: full, invocation or stage:INDEX")
            s.add_argument("--memory-trace", action="store_true", help="Reviewed observer compact AME A/D capture")
            s.add_argument("--fork", action="store_true")
        if name in {"rtl", "analyze"}:
            s.add_argument("--window", type=int, default=1)
            s.add_argument("--top", type=int, default=30)
            s.add_argument("--objdump", default=shutil.which("riscv64-linux-gnu-objdump"))
            s.add_argument("--addr2line", default=shutil.which("riscv64-linux-gnu-addr2line"))
            s.add_argument("--readelf", default=shutil.which("readelf"))
            s.add_argument("--objdump-mattr", default=os.environ.get("OBJDUMP_MATTR", ""))
        if name == "analyze":
            s.add_argument("--db", type=Path, required=True)
            s.add_argument("--elf", type=Path, required=True)
    c = sub.add_parser("compare", help="Compare two verified, uninstrumented RTL runs")
    c.add_argument("baseline")
    c.add_argument("candidate")
    c.add_argument("--output", type=Path)
    args = p.parse_args()
    if args.command in ('rtl', 'nemu') and not args.harness:
        p.error('--harness is required for a Makefile workload')
    if args.command == 'rtl' and not args.noop_home:
        p.error('--noop-home is required for a Makefile workload')
    if args.command == 'nemu' and not args.nemu_home:
        p.error('Set NEMU_HOME or supply --nemu-home')
    if getattr(args, "case", None) is not None and (args.case < 0 or not args.kernel):
        p.error("--case requires --kernel and must be non-negative")
    run = None
    try:
        if args.command == "profile":
            return reports.dispatch(args, sys.modules[__name__]) or 0
        elif args.command == "compare":
            result = compare_runs(load_run(args.baseline), load_run(args.candidate))
            print(json.dumps(result, indent=2))
            if args.output:
                write_json(args.output, result)
        else:
            run = Run(args, args.command)
            if args.command == "rtl":
                rtl(args, run)
            elif args.command == "nemu":
                nemu(args, run)
            else:
                analyze(args, run, args.db, args.elf)
            run.finish()
    except (RuntimeError, OSError, ValueError, KeyError) as exc:
        if run:
            run.data.update(status="failed", error=str(exc))
            run.save()
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
