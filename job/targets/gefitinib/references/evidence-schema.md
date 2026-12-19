# Evidence bundle schema v1

Run `python scripts/validate_evidence.py <bundle.json>` from the project root.
The command returns 0 when the bundle passes and 1 on a read or validation
error. An error identifies the offending field when possible.

Validation covers schema, references, numeric bounds, and local file hashes.
Chemical plausibility, model outputs and applicability claims, and literature
claims require independent review.

## Fields

Use UTF-8 JSON with unique object keys. The top-level fields are
`schema_version` (integer `1`), `target`, `runs`, `steps`, `estimates`, and
`failures`. All listed fields are required unless marked optional, and unknown
fields are rejected. Text fields must be nonblank strings unless null is
explicitly allowed. The four collections are arrays and may be empty.

| Object | Fields |
| --- | --- |
| `target` | `name`, `smiles`. |
| `runs[]` | `run_id`, `model`, `model_version`, `status`, `source`, `sha256`. |
| `steps[]` | `step_id`, `reactants` (a nonempty array of strings), `product`, `reaction_class`. |
| `estimates[]` | `step_id`, `run_id`, `quantity`, `evidence_kind`, `applicability`, `rationale`, `source_locator`. Optional `value`, `unit`, and `source`. |
| `failures[]` | `run_id`, `message`, and optional `step_id`. Use these records for run-level or step-level issues. |

`run_id` and `step_id` are unique within their respective arrays. All
references must resolve to the corresponding record by exact string match.
The run record supplies the model identity and version for an estimate.

## Runs and sources

- `status` is `success`, `failed`, `unsupported`, or `not_run`. A successful
  run requires a model version and a local raw source with its SHA-256. For the
  other statuses, use `null` for an unknown version and use `null` for both
  `source` and `sha256` when there is no raw source. If either source field is
  populated, both are required.
- A run's `source` is a relative file path from the directory containing the
  bundle JSON. Use forward slashes. Absolute paths, drive prefixes, backslashes,
  colons, control characters, empty components, and components ending in a dot
  or space are prohibited. The resolved path must stay inside the bundle
  directory, including through symbolic links. `sha256` is a case-insensitive
  string of 64 hexadecimal digits computed from the file's exact bytes.
- A prediction uses its run's local source. A literature estimate either uses
  the run's hashed local source or supplies its own `source` as an absolute
  HTTP(S) URL without credentials. The validator checks URL syntax locally.
  Provide a nonblank `source_locator` for any sourced estimate, such as a page,
  table, row, or JSON pointer. Use `source_locator: null` for a valueless
  prediction whose run has no source.

## Estimates

- `evidence_kind` is `prediction` or `literature`. `applicability` is
  `supported`, `out_of_domain`, or `unknown`. Use `rationale` to record the
  basis for that judgment or why the value is unavailable.
- Omit `value` or use `null` to record an unavailable result. Numeric
  predictions require a successful run. A numeric yield prediction
  additionally requires `applicability` of `supported`. Literature values
  may be recorded independently of model execution status when sourced.
- A numeric `value` must be a finite JSON number in the range of a Python
  float and must have a `unit`. An unavailable value may omit its unit or
  use `null`. A supplied unit for a recognized quantity must match its rules.
- `quantity` starts with a lowercase ASCII letter and may additionally
  contain lowercase ASCII letters, digits, and underscores. `yield` uses
  `percent` and must be in the inclusive range 0 to 100. `temperature` uses
  `K` or `C`. The validator adds 273.15 to Celsius values to check the
  inclusive lower bound of 0 K. Other identifiers accept any nonblank unit.

## Synthetic test fixture only

Save the JSON as `evidence.json`. Place `raw.json` beside it with exactly
three bytes `7b 7d 0a` in hexadecimal, meaning `{}` followed by one LF
newline. All names, values, and locators below are fixture data.

```json
{
  "schema_version": 1,
  "target": {"name": "Synthetic target", "smiles": "*"},
  "runs": [
    {
      "run_id": "run-1",
      "model": "fixture-model",
      "model_version": "0",
      "status": "success",
      "source": "raw.json",
      "sha256": "ca3d163bab055381827226140568f3bef7eaac187cebd76878e0b63e9e442356"
    }
  ],
  "steps": [
    {
      "step_id": "step-1",
      "reactants": ["*"],
      "product": "*",
      "reaction_class": "fixture only"
    }
  ],
  "estimates": [
    {
      "step_id": "step-1",
      "run_id": "run-1",
      "quantity": "yield",
      "value": 50,
      "unit": "percent",
      "evidence_kind": "prediction",
      "applicability": "supported",
      "rationale": "Synthetic applicability statement.",
      "source_locator": "fixture row 1"
    }
  ],
  "failures": []
}
```
