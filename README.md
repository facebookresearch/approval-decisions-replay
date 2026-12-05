<!--
Copyright (c) Meta Platforms, Inc. and affiliates.

This source code is licensed under the MIT license found in the
LICENSE file in the root directory of this source tree.
-->

# Between Proposal and Execution: recorded-data reader

This reader checks published-style claim ledgers and permission-decision analyses against frozen records. It does not run an agent, model, host, approval interface, translator, or sandbox experiment. The recorded input bundle is separate from the code and is not approved for redistribution.

## Run from a clean extraction

Use Linux x86-64 and CPython 3.12. The eight-row fixture, ledger reconstruction, seven analyzers, and IDE scorer use the standard library; the two command-view steps additionally use the exact `wcwidth` build pinned in `requirements-command-view.txt`. Install it into a fresh virtual environment **outside** the reader and recorded-input trees. For a fully offline setup, obtain and verify the matching wheel before running:

```sh
python3.12 -m venv "$RUN_SCRATCH/environment"
"$RUN_SCRATCH/environment/bin/python" -m pip install --no-index --find-links "$WHEELHOUSE" \
  --only-binary=:all: --no-deps --require-hashes -r requirements-command-view.txt
```

Obtain the reader manifest SHA-256 from the reviewed source revision or packaging record, not from an untrusted download alongside the reader. For example, CI gets the manifest from the commit it archives. Set `READER_PIN` to that value. Run these commands from the reader directory (not from a checkout containing version-control metadata):

```sh
python3.12 -E -s -B -m tools.replay --source-sha256 "$READER_PIN" --verify
python3.12 -E -s -B -m tools.replay --source-sha256 "$READER_PIN" --list
python3.12 -E -s -B -m tools.replay --source-sha256 "$READER_PIN" --profile tests
python3.12 -E -s -B -m unittest tools.test_reader
```

`tests` runs the actual comparison-ledger producer against an eight-row fixture taken from the frozen study records. This is a fixture, not coverage of the full ledger.

## Recorded inputs and profiles

The study custodian must supply an approved, separate recorded-input tree and its trusted `TREE.json` SHA-256. There is no public download. `REPLAY.json` lists the runtime paths, comparand, and comparison cardinality for each step. `REVIEWED_EXECUTABLES.json` pins the three small upstream Python modules used by the recorded replay. No other input code is intended to execute. Do not put the input tree under the reader.

```sh
"$RUN_SCRATCH/environment/bin/python" -E -s -B -m tools.replay \
  --source-sha256 "$READER_PIN" --inputs "$RECORDS" --inputs-sha256 "$RECORDS_PIN" \
  --profile smoke
"$RUN_SCRATCH/environment/bin/python" -E -s -B -m tools.replay \
  --source-sha256 "$READER_PIN" --inputs "$RECORDS" --inputs-sha256 "$RECORDS_PIN" \
  --profile full
```

`smoke` separately checks the 11,945 comparison-namespace rows and the 12,629 merged ledger rows. Those populations overlap and must not be added. The merged ledger combines 27 per-experiment comparison ledgers with four recorded upstream ledgers. It reconstructs recorded values, not original measurements.

`full` checks the merged ledger and re-runs seven analyzers on recorded inputs. Their frozen comparands total 2,770 claims out of the 12,629-row ledger (21.93%). Two command-view runs cover 432 captured screens, and an IDE scorer covers 220 cases with a 108-blob recorded store. These three steps compare intermediate observations and add **no claim coverage**. A documented right-border correction in the command-view scorer stays as recorded. The manuscript delivery check is deliberately `BLOCKED`; it belongs to the manuscript workflow. `full` therefore exits nonzero even when every recorded step passes.

An unavailable input or frozen comparand yields `BLOCKED` and nonzero, not `PASS`. Invalid inventories or mismatches fail. The reader compares every expected claim identity against the original five measured fields, including each field's presence; explicit JSON null is not equivalent to an absent field. It does not accept duplicate identities or widen a comparison mask. It stages verified bytes into fresh temporary directories, excludes each step's frozen answers, and prints only status and counts. Unretained outputs are removed with the temporary directory; nothing is written inside the reader or input tree. The producer guard rejects Python network and subprocess operations. It is not an OS sandbox for untrusted Python or native code.

## Status and notices

This is an unapproved review candidate. The existing [licence](LICENSE) is proposed; no public release or redistribution is implied. The [notices](NOTICE.md) retain original attribution. Original records, pre-registrations, manuscript files, and the two withheld third-party transcriptions are not included. See [PROVENANCE.md](PROVENANCE.md), [CONTRIBUTING.md](CONTRIBUTING.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md), and [SECURITY.md](SECURITY.md) for the candidate's scope and open gates.
