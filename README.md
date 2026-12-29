# GeneDecision

GeneDecision is a single-user research workbench for exploring candidate genes in analyzed result tables. Follow each candidate back to individual observations, review evidence against an explicit hypothesis and save a versioned report. The workbench operates locally. It uses the existing human interpretation and deterministic decision services.

**Version 1.0.0** includes a Chinese-language interface, a Python command and an optional Apple Silicon app. [中文使用指南](docs/LOCAL_WORKBENCH.md) covers the workflow, storage, recovery and limits. [Mac build notes](macos/README.md) describe the offline desktop build.

## Open the workbench

Use a private, non-synchronized folder outside any repository. The first launch creates a read-only, fictional example with two tables and three reports. Create a separate project to work with your own tables.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install .
genedecision --workspace "$HOME/GeneDecision-Local/Projects"
```

The Python command serves only the local loopback address and opens a session in the default browser. Keep the session link private and stop it with Ctrl+C. The Mac app bundles its own runtime, opens no server port and stores its project library in the adjacent `Projects` folder. You only need one of these launch methods.

### What gets saved

- Import UTF-8 or BOM-marked UTF-16 CSV/TSV result tables. Declare columns, identifier mapping, category membership, measurement definitions and numeric comparisons. Preserve raw values, duplicate rows, unresolved identifiers and QC declarations.
- A single table suffices. The union includes keys matched in at least one run. It retains nonmatching and unknown observations for those keys. The table count uses distinct source file contents. It makes no claim of independent replication.
- Select observations, local notes or manually entered public excerpts for one candidate. Confirm the exact hypothesis and evidence scope. Record a rationale for each judgment. The deterministic rules produce one of three research priorities with limitations, conflicts and gaps. They do not rank genes.
- Export a Chinese summary, a detailed HTML report, a lossless snapshot, a table audit bundle or a single-project backup. Recover backups into new directories only.

**Privacy and interpretation.** The library, exports and backups contain sensitive material in unencrypted form. Keep them local. Never upload research material or its metadata to GitHub. The workbench does not call external connectors or language models. A passing consistency check cannot establish scientific validity. See [the data-handling rules](AGENTS.md).

## Try the Discovery library

Use Python 3.11 or newer. From this checkout, install the package and run the synthetic examples:

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install .
python examples/discovery_categories_demo.py
python examples/discovery_numeric_demo.py
python examples/discovery_bundle_demo.py
```

The examples build their own invented inputs and run locally without external services. To inspect the structure of a local table:

```sh
python -m genedecision.discovery path/to/table.csv
```

See [run, export and combine local Discovery results](docs/DISCOVERY_RUN_AND_EXPORT.md) to go from a table to a reproducible candidate bundle. The [Discovery walkthrough](docs/DISCOVERY_WORKFLOW.md), [column and identifier contracts](docs/DISCOVERY_COLUMN_CONTRACT_V1.md), and [exploratory numerical conditions](docs/DISCOVERY_NUMERIC_6B4B.md) describe the individual steps. The workbench uses the same Discovery operations and adds a local review queue and report history.

## Tests

```sh
python -m pip install 'pytest>=8,<9'
python -m pytest
```

The offline tests use synthetic data. Exploratory matches are scientifically unverified and do not establish significance, causality or eligibility. Keep unpublished datasets, databases, outputs and credentials outside the repository and out of issues and pull requests.

### Reproduce the installed wheel check

On pull requests and pushes to `main`, CI builds a wheel on Ubuntu with Python 3.11–3.14, installs it into a fresh environment, and runs the synthetic tests and demos. Dependency installation uses public packages. The tests and demos need no external services, credentials or research data.

To reproduce one matrix entry locally, run this from the checkout with the corresponding Python on your `PATH`:

```sh
(
  set -eu
  mkdir -p qa-output
  check_dir=$(mktemp -d "$PWD/qa-output/wheel-check.XXXXXXXX")
  python -m pip --isolated wheel --no-deps --wheel-dir "$check_dir/dist" .
  python -m venv "$check_dir/venv"
  wheel_python="$check_dir/venv/bin/python"
  "$wheel_python" -m pip --isolated install \
    "$check_dir"/dist/genedecision-*.whl 'pytest>=8,<9'
  mkdir "$check_dir/check"
  cp -R tests examples pyproject.toml "$check_dir/check/"
  cd "$check_dir/check"
  unset PYTHONPATH
  export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
  test ! -e src
  "$wheel_python" -I - <<'PY'
import sysconfig
from importlib.metadata import distribution
from pathlib import Path

import genedecision

expected = Path(sysconfig.get_path("purelib"), "genedecision", "__init__.py").resolve()
installed = Path(distribution("genedecision").locate_file("genedecision/__init__.py")).resolve()
actual = Path(genedecision.__file__).resolve()
if not actual == installed == expected:
    raise SystemExit(f"Expected the installed wheel at {expected}, got {actual}")
print(f"Testing installed package at {actual}")
PY
  "$wheel_python" -I -m pytest -o pythonpath= -m 'not live' tests
  "$wheel_python" -I examples/discovery_categories_demo.py
  "$wheel_python" -I examples/discovery_numeric_demo.py
  "$wheel_python" -I examples/discovery_bundle_demo.py
)
```

The origin check confirms that Python imports the package from the fresh environment. The temporary test directory has no `src/` tree, and the pytest override disables the checkout's usual source import path. The CLI subprocess test therefore cannot fall back to the checkout either.

## License

The code and included documentation are available under the [MIT License](LICENSE). External data and services are subject to their own terms.
