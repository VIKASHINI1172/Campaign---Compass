# Campaign Compass

## Reproduce the scored output

Use Python 3.10 or newer. Extract this archive into a directory called code beside the original read-only dataset directory. Run from their parent directory. A system FFmpeg installation is preferred. The imageio-ffmpeg package supplies a fallback executable on supported systems.

```sh
python3 -m pip install -r code/requirements.txt
python3 code/main.py --fresh
```

The second command is the complete reproduction command. It invokes the in-process generate_case API, writes code/traces/case_*.json and replaces output.csv only after all requests pass serialization checks. Omit --fresh to resume. Existing trace checksums, request fields, evidence, code fingerprints and final rows are checked before reuse. The creative review integration is already installed. The scored run needs no credentials.

## Verify

```sh
python3 code/evaluation/main.py --validate-only
python3 code/evaluation/main.py
python3 code/test_run.py
```

The first command verifies CSV shape and budget accounting. The second reconstructs case evidence and audits the decision traces. Read evaluation/evaluation.md for case verdicts, evaluation/usage_report.md for scored usage, and evaluation/failure_analysis.md for worked-example limitations. The third checks interruption, cache invalidation, corruption and CSV correspondence. The sample scorer accepts a CSV containing the 37 example IDs only.

## How decisions are made

SQLite connections use read-only immutable mode. Each request retrieves its own campaign, scopes, cutoff-visible reports, limits, comparison assignments and relevant peer evidence. The runner resolves explicitly superseded signed reconciliations before analysis and preserves the affected source IDs. Qualification uses the requested event, not the most numerous funnel stage. Pooled rates use summed numerators and denominators. The eligibility screen compares exact counts to the requested operator and threshold.

The allocator ranks eligible placements by efficiency, applying scope and ad limits. Recognized exclusive blocks must fit in full. Positive capacity is treated as expected outcomes at historical yield. Unsupported funds stay unallocated. Validation replays eligibility and accounting before and after writing. A rejected proposal is rebuilt and a second failure triggers a hold.

Completed comparison findings retain assignment IDs, outcome counts and protected metrics. Refill deliveries with incompatible assignments remain separate. Proposed test costs do not consume rollout spend. Known review schedules include delivery and settlement days. Visual observations are a reviewed, hash-indexed input from development. Playback checks use original segment bounds. Engagement can suggest a test but never authorizes a booking.

## Costs and limits

The scored path uses local templates and no paid inference. Optional live sample writing is isolated in agent/rationale.py and disabled by default. Its estimates depend on provider pricing and completion behavior can vary. The archived visual observations are static. Replacing media or changing decoder availability may alter eligibility. The code uses rules for recognized request language, not a complete natural-language interpreter. It does not guarantee the best feasible portfolio, causal attribution, equivalence of benchmark cohorts or full coverage of free-text what-if questions. There is no official score in this archive.
