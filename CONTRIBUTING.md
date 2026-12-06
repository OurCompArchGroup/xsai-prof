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

## Source organization

| Directory | Contents |
| --- | --- |
| `src/xsai_prof/` | CLI entry point, shared report format and RTL collection adapters. |
| `src/xsai_prof/collection/` | Workload preparation, instrumentation, RTL execution and resume. |
| `src/xsai_prof/analysis/` | Hotspots, memory, sampling, timelines and summaries. The `rtl/` subpackage defines hardware events, clock mappings and CUTE analysis. |
| `src/xsai_prof/commands/` | Metric discovery, terminal and JSON/CSV views, demos and portable report commands. |
| `src/xsai_prof/ui/` | Offline HTML templates, scripts, styles and renderers. |
| `bin/` | CLI launcher for a source checkout. |
| `workloads/`, `platforms/` | Runnable workloads and platform descriptors. |
| `docs/`, `examples/` | User guides and downloadable example reports. |
| `development/tests/` | Unit tests, test fixture and installation, RTL evidence and browser checks. |
| `development/tools/` | Release builder and setuptools hooks for packaging user guides and workload files. |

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
the HTML inside each ZIP in `examples/` matches a fresh export. Update the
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
