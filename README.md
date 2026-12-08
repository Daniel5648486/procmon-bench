# procmon-bench

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24961042.svg)](https://doi.org/10.5281/zenodo.24961042)

An installable evaluation toolkit for causal fault monitoring in TEP and wafer processes. It tracks early new notices, late confirmed coverage, normal notification burden, and normal alarm active time. The wafer protocol adds normal wafer review and reports independent quality or fault labels at the wafer level.

```sh
python -m pip install ".[test]"
python -m pytest -q
procmon-bench --format markdown
make reproduce-tables
```

The CLI and Make target reproduce the included synthetic table. The public
[evidence directory](evidence) contains aggregate results and descriptive
literature coding. It supports the evidence outputs below. Full historical
evaluation additionally requires the original permitted inputs and frozen
project artifacts. The MIT license applies to software authored for this package.

## Obtain data and build the evidence outputs

- [Eigenvector Research LAM 9600 metal-etch data](https://eigenvector.com/resources/data-sets/metal-etch-data-for-fault-detection-evaluation/)
- [BOSCH plasma-etch measurements, Zenodo record 17122442](https://doi.org/10.5281/zenodo.17122442)

Download the process traces from their providers and follow the source terms.
Obtain papers via the DOI or public record in the coding table. PDF page
locations in the coding may depend on which edition is used. The released
coding retains the reviewed classifications and evidence notes with public
identifiers in place of local retrieval paths.

Run the project-authored evidence builder from the repository root:

```sh
python scripts/build_evidence.py --output build/evidence
python -m pip install matplotlib
python scripts/build_evidence.py --output build/evidence --figure
```

The first command writes the literature denominator and pitfall tables. With
Matplotlib installed the last command also renders the survey chart as vector PDF
and 300 DPI PNG. Put generated outputs outside the release tree or in ignored
root `build/`. The `sources` paths in the evidence registry are provenance
locators in the original research archive. The public builder reads the
included aggregate objects.

## Data and roles

Create one CSV per run or wafer from legally obtained telemetry. The TEP loader accepts a verified monotonically increasing `time` column plus registered measurement or manipulation columns. LAM and BOSCH also require `step`, which identifies a contiguous recipe or observation segment. Specify `max_gap` in native clock units when the acquisition contract defines a gap. Use the source data dictionary for channel identity and time conversion. For BOSCH, physical metrology belongs in the evaluator truth map. For LAM, retain tool, recipe and campaign provenance in the archive supporting the split. For TEP, keep the seed, simulated fault ID and onset in the independent generator or evaluator records. Native spreadsheet, TXM and binary formats can be converted to this explicit interchange format by the data custodian.

1. Register every unit and its raw CSV SHA-256 with `data_contract.Unit`. The normal roles `train`, `validation` and `calibration` each require an archived normal-evidence SHA-256. Put runs from a shared TEP background in one independence group. For campaign-held-out evaluation use the full LAM campaign or BOSCH lot as the independence group. Test manifests contain identities, roles and hashes. Store quality labels and fault onsets separately.
2. Use `workflow.load_normal_role` for training, candidate selection and threshold calibration. Fit feature transforms from training, choose model settings on validation, then run `protocol_v2.calibrate` on untouched normal calibration. Pass time, endpoint, and wafer-review caps that were registered before scoring. Verify actual model artifacts and hash the serialized policy before sealing all planned arms.
3. Use `workflow.score_holdout` with the frozen plan and its registered SHA-256. Each model receives features through a causal window. A forecast gets only samples strictly before the scored endpoint. Reconstruction may include the endpoint. The driver resets across supplied segment boundaries.
4. Store the source hashes, frozen hash, blind score records and per-arm/unit score hashes. The independent evaluator passes the complete blind receipts to `data_contract.reveal_truth`. Missing labels remain explicit. The toolkit checks the hashes from the supplied registrations. The custodian establishes the provenance and independence of the inputs and loads the exact registered model weights.
5. Report each arm's normal held-out notice starts and active time. For wafer tasks report normal wafer-review fraction. Use `fault_coverage` with an independently supplied onset and predeclared half-open windows for continuous-process tests. Keep censored late windows explicit. `paired_holm` uses paired independent cluster aggregates, node-level rows or consecutive scored endpoints do not constitute extra independent samples. Use `paired_equivalence` on each required normal burden metric with predeclared margins and actual absolute caps before interpreting a late coverage difference as load-matched.

`monitors.RidgeMonitor` is a training-only standardized reference. `monitors.CallableMonitor` wraps pretrained window-to-endpoint predictors, including deep models with externally pinned preprocessing and weights. `generators.random_onset.schedule` supplies clock-aligned randomized onsets for a caller-provided simulator, with a common onset per background. `simulate` checks fault and matched-normal prefixes at the byte level.

## Leaderboard template

| Dataset, split hash, protocol | Model and freeze hash | Early new notice | Late complete windows and occupancy | Normal notices and units | Normal active / observable time | Normal wafers reviewed | Positive wafers hit | Missing truth |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Register clock and ground truth | Register weights and scale | count / scheduled | complete / scheduled and confirmed fraction | count / eligible | duration / exposure | count / eligible | count / eligible positives | count / scored |

An enable interval spans one eligible score to the next eligible score in the same segment. The terminal interval and inter-segment gaps are censored. The wafer denominator uses normal wafers with eligible scores and independently known truth.

## Container

```sh
docker build -t procmon-bench:0.1.0 .
docker run --rm procmon-bench:0.1.0
```

Citation metadata is in [CITATION.cff](CITATION.cff) and [.zenodo.json](.zenodo.json).
The authors are Da Yuan Lin and David E. Bernal Neira.
See the [release checklist](RELEASE_CHECKLIST.md) for the tracked-file review
and Zenodo steps.
