"""Shared XSAI RTL execution; workload adapters own builds and result decoding."""
import fcntl
import os
from pathlib import Path

from xsai_prof.adapter import digest, revision, validate_rtl_inputs


def execute(args, run, workload):
    noop = Path(args.noop_home).resolve()
    emu = Path(args.emulator) if getattr(args, "emulator", None) else noop / "build/emu"
    if not emu.is_file() or not os.access(emu, os.X_OK):
        raise RuntimeError(f"RTL emulator unavailable: {emu}; doctor records the missing prerequisites")
    config = Path(args.rtl_config).resolve()
    if not config.is_file():
        raise RuntimeError(f"RTL configuration file does not exist: {config}")
    receipt = validate_rtl_inputs(config, emu, getattr(args, "dram_config", None))
    isolated = getattr(args, "isolate_outputs", False)
    if isolated and args.mode == "trace":
        raise RuntimeError("Trace uses the original serialized emulator; isolated output mode is non-trace only")
    run.artifact(config, "rtl-config" + config.suffix)
    run.data.update({"target": "rtl", "mode": args.mode,
                     "rtl": {"emu_sha256": digest(emu), "config_sha256": digest(config), "revision": revision(noop)},
                     "instrumentation": args.mode if args.mode in {"hpm", "trace"} else "none"})
    capture_path = workload.capture_path()
    if capture_path and capture_path.is_file():
        run.artifact(capture_path, "capture.json")
    run.data["output_isolation"] = isolated
    # The runtime filename helper honors NOOP_HOME before its compiled fallback.
    # Pin it to the selected emulator so relinked observers do not write traces
    # into another checkout's build directory.
    simulator_env = {**os.environ, "NOOP_HOME": str(noop)}
    scope = getattr(args, "trace_scope", "full")
    memory_trace = getattr(args, "memory_trace", False)
    if scope != "full" or memory_trace:
        from xsai_prof.collector.rtl.observer import reviewed
        if args.mode != "trace" or not reviewed(receipt):
            raise RuntimeError("Filtered/memory trace requires trace mode and reviewed observer")
    simulator_env["XSAI_PROF_SCOPE"] = scope if args.mode == "trace" else "full"
    from xsai_prof.collector.rtl.observer import cpu_reviewed
    if cpu_reviewed(receipt):
        simulator_env["XSAI_PROF_DB"] = str((run.path / "cpu-observer.db").resolve())
    run.data["trace_capture"] = {"scope": scope, "memory": memory_trace, "environment": {"XSAI_PROF_SCOPE": simulator_env["XSAI_PROF_SCOPE"]}}
    if args.mode == "trace":
        # Current reviewed emulators only support full lifetime output within the selected scope.
        run.data["trace_capture"]["lifetime_policy"] = "full"

    def invocation(binary, stage):
        command = [emu, "-i", binary, "--no-diff"]
        for item in receipt.get("runtime_inputs", []):
            if Path(item["path"]).suffix.lower() == ".ini":
                command += ["--dramsim3-ini", item["path"]]
        if isolated or receipt.get("clock_bridge"):
            directory = run.path / ("dramsim3-" + stage)
            directory.mkdir()
            command += ["--dramsim3-outdir", directory]
        return command
    for index, item in enumerate(receipt.get("runtime_inputs", [])):
        run.artifact(item["path"], f"rtl-runtime-{index}-" + Path(item["path"]).name)
    # Both image builds reuse upstream output paths; serialize them and trace collection.
    with workload.lock() as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with (emu.parent / ".xsai-kda.lock").open("a") as emu_lock:
            fcntl.flock(emu_lock, fcntl.LOCK_EX)
            binary, _ = workload.build(run, "test", "none")
            text = run.command(invocation(binary, "test"), "correctness", cwd=emu.parent, env=simulator_env)
            run.data["correctness"] = workload.correctness(text)
            validate_rtl_inputs(config, emu, getattr(args, "dram_config", None))
            if args.mode == "test":
                return
            binary, elf = workload.build(run, "perf", args.mode)
            command = invocation(binary, "perf")
            # ChiselDB's generated C++ may retain the source checkout's build
            # directory even when the emulator is run from an isolated copy.
            # Snapshot both locations so the newly written DB can be paired
            # with the ELF from this exact run.
            db_roots = [emu.parent]
            if getattr(args, "trace_db_dir", None):
                db_roots.append(Path(args.trace_db_dir))
            if cpu_reviewed(receipt):
                db_roots.append(run.path)
            db_paths = {p for root in db_roots if root.is_dir() for p in root.glob("*.db")}
            before = {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in db_paths}
            if args.mode == "trace":
                tables = " ".join(workload.trace_tables())
                if str(receipt.get('configuration', {}).get('WITH_ROLLINGDB', 0)) == '1':
                    tables += ' ipc cpi td_ xsai_ TLAEvent TLDEvent'
                if memory_trace:
                    tables += " TLAEvent TLDEvent"
                run.data["trace_table_selection"] = tables.split()
                command += ["--dump-db", "--dump-select-db", tables]
                span = getattr(workload, 'config', {}).get('hpm_wave_range')
                if span:
                    wave = run.path / 'hpm.fst'
                    command += ['--dump-wave-full', '--wave-path', str(wave),
                                '-b', str(span[0]), '-e', str(span[1])]
                if args.fork:
                    command += ["--enable-fork"]
            if args.mode == 'trace' and receipt.get('sampling_clock') == 'dpi-x86_64-single-core/v1':
                from xsai_prof.analysis.operator.rtl.pm_clock import observer_script
                script = run.path / 'sample-clocks.gdb'
                script.write_text(observer_script(True))
                run.artifact(script)
                command = ['gdb','-q','-nx','--batch','-x',script,'--args',*command]
            text = run.command(command, "perf", cwd=emu.parent, env=simulator_env)
            validate_rtl_inputs(config, emu, getattr(args, "dram_config", None))
            run.data["measurements"] = workload.measurements(text)
            if args.mode == "perf" and getattr(workload, 'config', {}).get('adapter') == 'program-v1':
                from xsai_prof.collector.throughput import collect as collect_throughput
                collect_throughput(run, command, simulator_env, text)
            if args.mode == "hpm":
                run.data["hpm_rows"] = [line for line in text.splitlines()
                                        if line.startswith("[xsai-") and "-hpm] counter=" in line]
                run.data["hpm_measurements"] = workload.hpm(text, receipt.get("hpm_event_coding"))
                run.data["hpm_labels"] = {
                    "encoding_resolved": all(r["encoding_resolved"] for r in run.data["hpm_measurements"]),
                    "mismatched_counters": sorted({r["counter"] for r in run.data["hpm_measurements"]
                                                  if r["upstream_label_matches_rtl"] is False}),
                    "interpretation": "Use RTL event names and operators; upstream labels may be stale"}
            if len(run.data["measurements"]) != run.data["correctness"]["passed"]:
                raise RuntimeError("Performance case coverage differs from the passing correctness cases")
            if args.mode == "trace":
                after_paths = {p for root in db_roots if root.is_dir() for p in root.glob("*.db")}
                candidates = [p for p in after_paths
                              if before.get(p) != (p.stat().st_mtime_ns, p.stat().st_size)]
                if len(candidates) != 1:
                    raise RuntimeError(f"Expected one new ChiselDB, found {len(candidates)}; refusing to pair an ambiguous DB/ELF")
                workload.analyze(run, candidates[0], elf)
                if span:
                    from xsai_prof.collector.rtl.wave import collect_samples
                    collect_samples(run, wave, receipt, workload.config)
            run.data["performance_eligible"] = args.mode == "perf"
            if args.mode == "perf":
                run.data["metric_semantics"] = workload.metric_semantics
