# Solar job input verification

Run the repository verifier before opening a prepared Solar job for report
generation. It supports prepared version 1 single-target jobs, including
diagnostic-only jobs, and combined jobs. Give `--job` the directory containing
the root `job-manifest.json`.

```text
python -B scripts/verify_solar_inputs.py --job "<prepared-job-directory>"
```

The verifier reads the root manifest and checks the byte count and SHA-256 of
each file in its `files` inventory. For a combined job, this includes any
declared child manifests as files. Paths must stay inside the job directory.
The verifier rejects traversal in inventory names, symlinks and Windows
reparse points, as well as missing or changed inputs.

Success prints one JSON object with `status: verified`, `verified_files`, and
the verified `skill_sha256`. Failed verification exits with status 1 and
prints the reason to standard error.

The command reads only the root manifest and declared input files. It leaves
the job directory and any existing report intact. It makes no model calls.
Successful verification establishes agreement with the supplied manifest. Any
independent check of the manifest's origin uses a separately recorded digest.
