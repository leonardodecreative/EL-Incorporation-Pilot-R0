# Local learning and held-out prediction in a 24-node numerical receiver

**Numerical Incorporation Pilot R0 · Emergence Lab · Robert J. S. Cebula**

This archive reproduces the fixed numerical receiver pilot conducted on 21 December 2026. Across 12 seeded worlds, the intact path correctly classified 95 of 96 held-out cues, versus 31 for shuffled training pairs and 24 for a constant template. The cost- and schedule-matched direct queue produced identical forecasts on all 96 probes. Replacing only the retained store X with donor contents redirected all 95 predictions for which intact was correct. Blocked delivery and empty X abstained on all probes.

## Reproduce the result

Python 3.10+ and a POSIX shell with `sha256sum`, `cmp`, and `gzip`. No model, weights, or third-party Python packages are required. Run from this directory.

```sh
sha256sum -c SHA256SUMS
python3 run.py --smoke
python3 audit.py
python3 run.py --output repeat
cmp evidence/fixtures.json repeat/fixtures.json
cmp evidence/precommit.json repeat/precommit.json
cmp evidence/summary.json repeat/summary.json
gzip -dc evidence/receipts.jsonl.gz > repeat/archived-receipts.jsonl
gzip -dc repeat/receipts.jsonl.gz > repeat/replayed-receipts.jsonl
cmp repeat/archived-receipts.jsonl repeat/replayed-receipts.jsonl
```

Choose a fresh output directory for each replay. The comparison uses decompressed receipt bytes because compressed bytes can vary across zlib builds. The checked-in manifest verifies the exact compressed archive bytes. GitHub Actions runs the same checks on the complete published fixture. An exact replay checks repeatability with the original seeds and source.

## Evidence in this archive

| Path | Purpose |
| --- | --- |
| `PROTOCOL.md` | Frozen experimental protocol preserved byte-for-byte for precommit verification |
| `run.py` | Frozen offline receiver, controls, scorer and runner |
| `evidence/fixtures.json` | The 12 seeded worlds and fixed schedules |
| `evidence/precommit.json` | Protocol, source and fixture digests recorded by the runner |
| `evidence/receipts.jsonl.gz` | Tick receipts, full episode checkpoints and pre-score forecast vectors |
| `evidence/summary.json` | All world and probe classifications |
| `audit.py`, `audit.json` | Archived receipt verifier and its recorded result |
| `SHA256SUMS` | Checksums for released archive files |

The scorer classifies an eligible forecast against four fixed outcome templates. The receiver forms numeric predictions from local records and receives externally supplied cue/outcome timing. The archived auditor's field named `mean_squared_error_per_vector` averages squared Euclidean distance per eligible vector. Its calculation sums squared errors over the 24 coordinates before averaging across probes.

Run the checks on the archive before replay. The protocol describes an intended recovery response after a rejected delivery. The pilot source includes recovery state and a recovery step but has no path that creates a recovery ticket after rejection. The blocked-delivery arm deliberately skips the store write. These runs establish the store-mediated numerical prediction result for this fixture.
