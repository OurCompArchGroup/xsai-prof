# Contributing

## Language and documentation

Use English for identifiers, comments, docstrings, CLI help, errors, report labels
and new primary documentation. Explain intent and non-obvious behavior in comments.
Keep command names, JSON keys and units stable across translations.
Describe features as part of XSAI-Prof. Document hardware metrics by their
event, unit, measurement window and supported RTL configuration.

Maintain `README.md` as the primary entry point and `README_zh.md` as its Chinese
companion, with reciprocal links. Link translated guides to their English counterparts. Update translations alongside
changes to installation, supported workloads and measurement semantics.

## Commit messages

Use `type(scope): description` for commit subjects and pull request titles.
Choose the affected module as the scope, such as `system`, `operator`, `rtl`,
`storage` or `ui`. Use `prof` for changes across the profiler.

Use `feat`, `fix`, `refactor`, `perf`, `docs`, `test`, `build`, `ci` or `chore`
as appropriate. Start the description with a lowercase imperative verb and
omit the final period. Aim for 72 characters or fewer in the subject.
For changes that affect compatibility, explain the impact in the body.

```text
feat(prof): add system profiling and reorganize operator profiling
fix(system): preserve zero values for hart and thread IDs
```

For a squash merge, use the reviewed pull request title as the commit subject.
Record test results and platform-specific limitations in the pull request.

## Source organization

| Directory | Contents |
| --- | --- |
| `src/xsai_prof/` | CLI entry point, shared report format and RTL collection adapters. |
| `src/xsai_prof/common/` | `events.py` defines event identities and half-open intervals. `metrics.py` defines metrics, section selection and trace retention. |
| `src/xsai_prof/storage/` | SQLite reports, retention, compression and document integrity. |
| `src/xsai_prof/analysis/system/` | Guest call reader and per-lane interval aggregation. |
| `src/xsai_prof/collector/` | Workload preparation, instrumentation, RTL execution and resume. |
| `src/xsai_prof/analysis/operator/` | Hotspots, memory, sampling, timelines and summaries. The `rtl/` subpackage defines hardware events, clock mappings and CUTE analysis. |
| `src/xsai_prof/cli/` | Metric discovery, terminal and JSON/CSV views, demos and portable report commands. |
| `src/xsai_prof/ui/` | Offline HTML templates, scripts, styles and renderers. |
| `bin/` | CLI launcher for a source checkout. |
| `workloads/`, `platforms/` | Runnable workloads and platform descriptors. |
| `docs/`, `examples/` | User guides and downloadable example reports. |
| `development/tests/` | Unit tests, test fixture and installation, RTL evidence and browser checks. |
| `development/tools/` | Release builder and setuptools hooks for packaging user guides and workload files. |

## System analysis contract

Run `bin/xsai-prof sys view examples/vector-add/vector-add.xsai-rep --format json`.
The two calls share a boundary cycle and cover 590 cycles in total.
`analysis/system/reader.py` exposes `read(path)` and `from_analysis(data)`.
The returned `xsai-prof.system/v1` document contains events and lanes.
Lane event indices address the events array. Each event index addresses the
original call or range in its source array. Resolve event and parent IDs
within the same capture, run, clock and hart/thread. A trace manifest digest
identifies legacy runs without explicit IDs. Keep missing identities null.
The sampling and component windows retain their source clocks. Compute
selection uses the original call index and SN bounds. Do not merge executions
or infer host timestamps from stack snapshots.

Edit `ui/system/workbench.html`, `style.css` and `calls.js` for System presentation.
Preserve the original call index in Operator links (`#context?call=N` and
`#timeline?call=N`). Check nested links with `examples/vector-add-relu`.
Use `ui/operator/` for operator
charts and `ui/common/` for shared controls and styling. Register new assets in
`ui/workbench.py` and check wheel contents.

## Development checks

Run from the repository root:

```sh
python3 -m unittest discover -s development/tests -v
python3 development/tools/build_release.py --output release
python3 development/tests/verify_cli_workflow_install.py --wheel release/*.whl --output workflow-install
```

Choose fresh output paths for repeated checks. The build produces an sdist and
then builds a wheel from that sdist offline. The install check exercises the exact
wheel in a separate virtual environment outside the source checkout.

For UI changes, generate a demo analysis with the installed CLI and run
`development/tests/verify_profiler_browser.py --analysis PATH --output NEW_PATH` in an
environment with Playwright and Chromium. Record the tested wheel and browser.

When the report UI or HTML export changes, regenerate every example ZIP from
its sibling `.xsai-rep` with the checkout's `bin/xsai-prof export`. Verify that
both HTML files inside each ZIP in `examples/` match a fresh export with the
same filename. Test both directions of navigation offline and check the five
groups and 17 tracks independently for each workload. Update the
download sizes in both READMEs if they change.

For collection changes, also validate the affected adapter against a configured
RTL target. Record source, runtime, toolchain, emulator, workload, measurement
scope and actual implementation. Keep existing runs and their receipts intact.

## Preparing a release

- Align the package version, change log, README and supported workload table.
- Check documentation links and packaged runner/SDK resources.
- Run software, isolated installation and browser checks on the candidate.
- Review RTL acceptance for affected collection paths and list pending checks.
- Review licenses, attribution and distribution contents before publishing.

Keep historical module names and report schemas compatible when practical.
Explain migrations and observable behavior changes in the change log.
