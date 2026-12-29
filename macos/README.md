# Local Mac build

The desktop shell runs an embedded Apple Silicon CPython 3.12 interpreter, displays bundled pages in a nonpersistent WebKit view and exchanges line-delimited commands through pipes. The native build does not start the optional browser server. The deployment target is macOS 13.

## Inputs

Use an approved local toolchain with Swift, the macOS SDK, codesign, Python 3.12, Hatchling and the matching Pydantic dependencies already installed. Supply a reviewed, relocatable Apple Silicon CPython 3.12 prefix. The executable must include the standard extension modules and run without links to development libraries. A virtual environment pointing back to a system interpreter is not such a prefix.

Use a fresh build directory. The optional icon must be an original local ICNS. Omitting `--icon` uses the default app icon.

```sh
mkdir -p qa-output/build
python3.12 -m hatchling build -t wheel -d qa-output/build
python3.12 macos/build.py \
  --python-prefix "$STANDALONE_PYTHON_PREFIX" \
  --wheel qa-output/build/genedecision-1.0.0-py3-none-any.whl \
  --output qa-output/build/GeneDecision.app
codesign --verify --deep --strict qa-output/build/GeneDecision.app
```

The builder stages files beside the requested output, copies selected runtime files and distribution metadata, checks imports, applies a local ad-hoc signature and verifies the app. It refuses to replace an existing destination. Inspect linked libraries and component notices before any distribution. A local signature is not an Apple Developer ID or a notarization ticket. Building an application grants no permission to publish it.

Before starting a production app, put it in a private writable folder outside the source tree. Its adjacent `Projects` directory contains the database, temporary inputs and local exports. This library is not encrypted. Keep it out of sync services and source control.

## Native acceptance test

Add `--check-ui` and choose a **different** output such as `qa-output/synthetic/GeneDecision Test.app`. Launch this test application locally. It creates a separate random library named `SyntheticProjects-…`, runs the test-only script in `tests/browser/native-check.js`, writes numbered synthetic screenshots and `check.txt` beside the test app, and exits automatically. Use a fresh output directory so old screenshots cannot be mistaken for the new run.

The success marker is `passed`. The test covers read-only example reports, a fresh project, a browser File containing invented CSV input, column selection, decimal and QC predicates, source trace, a saved draft, a manual citation, explicit confirmation, report generation, different settings on the same bytes, category membership, an ambiguous mapping, exports and a verified backup. It does not select a file through the operating system picker or publish anything. Do not deliver this test build.

Test the production artifact separately. Verify its signature after extracting the archive, check that no test script or workspace is bundled, run the included interpreter without external site-packages, reopen saved synthetic projects and recover a single-project backup into a new directory. The shipped build must not contain project data, test results, local paths or credentials.
