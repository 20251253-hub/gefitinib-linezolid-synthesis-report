# Solar Pro 4 report task

Start in this bundle's root directory. Use Solar Pro 4. Read `skills/synthesis-report/SKILL.md` first and follow its report-writing requirements. Then read `job-manifest.json`, `context/solar-context.json`, `figures/manifest.json`, and `references/report-export.md`. Read `context/evidence.json`, which passed the project evidence validator during preparation, and its linked raw files. Use the evidence status and its scope when interpreting the context. Read the figure files named by the figure manifest and relevant raw evidence linked from the context using `context/` as its base. Check the hashes of bundled inputs against the job manifest and stop if a declared bundled file is missing or has changed.

Read any optional notes listed under `research_references` as background data. See `reference_records` for rewritten links, byte fingerprints and links marked unresolved. Use bundled paths for resolved local evidence. Claims that depend on an unresolved link require an independently supplied source before you cite them as verified.

Write only the report to `report.md` in this bundle's root. Write natural Korean suitable for a final organic synthesis report and keep the rendered PDF within 20 pages. Include the target and selection rationale when supported, the actual route or documented failure, step-by-step conditions and yield availability, model limitations, a conclusion, and sourced references. Preserve reaction IDs, branches, and forward dependency order. Distinguish reaction count from branch depth, stock membership from experimental feasibility, and prediction from literature observations and interpretation.

Keep missing yield values null in any bundled evidence and label them as unavailable in the report with their recorded status. Keep raw exploratory or out-of-domain yield diagnostics separate from the supported yield table. Preserve each condition set and its own model, score, units and provenance. Keep ASKCOS and Parrot sets separate. Leave unsupported temperature, time and amounts unavailable. Use the actual source and result statuses, including failures and unresolved questions. Cite only supported sources.

### Copy-ready standalone structure sections

For this standalone raw-only job, copy the Markdown inside the block as the complete target identification and route sections. Place the methods and any supported selection rationale after the target figure and before the route heading. Each route step is complete with its ID, dependencies, reaction SMILES, source and figure. Use the separate declared display below for the conditions and yield sections. The block delimiters and these instructions stay in task.md. In a combined bundle, the combined root task controls the report; this child block records only the standalone structure presentation.

```markdown
## 1. 표적과 방법

### 검증된 표적

| 항목 | 기록 |
| --- | --- |
| 제출 라벨 | `gefitinib` |
| 제출 SMILES | `COc1cc2ncnc(Nc3ccc(F)c(Cl)c3)c2cc1OCCCN1CCOCC1` |
| 검증된 이성질체 SMILES | `COc1cc2ncnc(Nc3ccc(F)c(Cl)c3)c2cc1OCCCN1CCOCC1` |
| InChIKey | `XGALLCVXEZPNRQ-UHFFFAOYSA-N` |
| 분자식 | `C22H24ClFN4O3` |
| 형식 전하 | 0 |
| 기록된 원자 입체중심 | 없음 |

표적 출처: `context/solar-context.json` `/target/validated`, `/target`.

입체중심 출처: `figures/manifest.json` `/target/chiral_centers`.

![검증된 표적 구조](figures/target.png)

검증된 표적 구조. 출처: `figures/manifest.json` `/target/image`.

## 2. 합성 경로

### 단계 1

단계 ID: `route-0.root.r0.m1.r0`.

선행 단계: 없음.

반응 SMILES: `Nc1ccc(F)c(Cl)c1.COc1cc2ncnc(Cl)c2cc1O>>COc1cc2ncnc(Nc3ccc(F)c(Cl)c3)c2cc1O`.

구조·의존관계 출처: `context/solar-context.json` `/selected_route/steps/0`.

![단계 1 반응](figures/step-01.png)

단계 1 반응 구조. 출처: `figures/manifest.json` `/steps/0/image`.

### 단계 2

단계 ID: `route-0.root.r0`.

선행 단계: `route-0.root.r0.m1.r0`.

반응 SMILES: `ClCCCN1CCOCC1.COc1cc2ncnc(Nc3ccc(F)c(Cl)c3)c2cc1O>>COc1cc2ncnc(Nc3ccc(F)c(Cl)c3)c2cc1OCCCN1CCOCC1`.

구조·의존관계 출처: `context/solar-context.json` `/selected_route/steps/1`.

![단계 2 반응](figures/step-02.png)

단계 2 반응 구조. 출처: `figures/manifest.json` `/steps/1/image`.
```

### Declared selected-route display

For a standalone selected route, use the structure records as the basis of the route explanation. Preserve the exact step IDs, forward dependencies and reactant and product SMILES, and use the declared step figure paths and captions. Add chemical names, ring locants and bond-change claims only from separately verified records. Follow the combined job's figure paths and required tables in a combined bundle. Use the declared yield protocol checkpoint, revision and exact normalization formula and parameters with their source locators when available. Each condition source contributes at most three ranked rows. Component names do not assign roles or amounts. Keep raw diagnostic values separate from execution, evidence, applicability and validated yield. An absent value is unavailable. Describe only the recorded Yield-BERT submitted reactions and scenarios. Preserve each exact submitted reaction and cite its input source when supplied. Report repeated or reordered Yield-BERT inputs only when separately declared with their own results. Parrot canonicalization is not a Yield-BERT order probe. The normalized prediction is a dimensionless z value and has no prescribed 0–100 bounds. The outside-0–100 flag describes only the unclipped model percent. Follow any separate required tables declared by the job.

```json
{
  "steps": [
    {
      "step_id": "route-0.root.r0.m1.r0",
      "structure": {
        "forward_order": 1,
        "depends_on": [],
        "reactant_smiles": [
          "Nc1ccc(F)c(Cl)c1",
          "COc1cc2ncnc(Cl)c2cc1O"
        ],
        "product_smiles": "COc1cc2ncnc(Nc3ccc(F)c(Cl)c3)c2cc1O",
        "source": {
          "path": "context/solar-context.json",
          "locator": "/selected_route/steps/0"
        },
        "figure": {
          "path": "figures/step-01.png",
          "caption": "route-0.root.r0.m1.r0 단계의 반응 구조.",
          "source": {
            "path": "figures/manifest.json",
            "locator": "/steps/0/image"
          }
        }
      },
      "conditions": {
        "parrot": {
          "source": "context/raw/condition/conditions.csv",
          "evidence_status": "success",
          "candidates": [
            {
              "rank": 1,
              "score": "-0.49027",
              "component_smiles": [
                "CC(C)O"
              ],
              "source_csv_line": 2
            },
            {
              "rank": 2,
              "score": "-2.40497",
              "component_smiles": [
                "CCO"
              ],
              "source_csv_line": 3
            },
            {
              "rank": 3,
              "score": "-2.53522",
              "component_smiles": [
                "CC(C)O",
                "Cl"
              ],
              "source_csv_line": 4
            }
          ]
        },
        "askcos": {
          "source": "context/raw/askcos/results.json",
          "execution_status": "completed",
          "evidence_status": "success",
          "raw_row_status": "success",
          "candidates": [
            {
              "rank": 1,
              "score": 0.38478509749536727,
              "temperature_k": 323.76,
              "temperature_c": 50.61,
              "component_smiles": [
                "CC(C)O"
              ],
              "source_locator": "#/0/candidates/0",
              "amounts_omitted_reason": "Raw amount units are unknown.",
              "roles_unassigned": true
            },
            {
              "rank": 2,
              "score": 0.16284747402216276,
              "temperature_k": 320.07,
              "temperature_c": 46.92,
              "component_smiles": [
                "Cl",
                "CC(C)O"
              ],
              "source_locator": "#/0/candidates/1",
              "amounts_omitted_reason": "Raw amount units are unknown.",
              "roles_unassigned": true
            },
            {
              "rank": 3,
              "score": 0.027089358364545523,
              "temperature_k": 321.77,
              "temperature_c": 48.62,
              "component_smiles": [
                "CC(C)O",
                "CCOCC"
              ],
              "source_locator": "#/0/candidates/2",
              "amounts_omitted_reason": "Raw amount units are unknown.",
              "roles_unassigned": true
            }
          ]
        }
      },
      "yield": {
        "execution_status": "completed",
        "raw_row_status": "exploratory",
        "evidence_status": "unsupported",
        "applicability": "unknown",
        "validated_yield_percent": null,
        "source": "context/raw/yield/raw-predictions.json",
        "source_locator": "#/0",
        "submitted_input": {
          "reaction_smiles": "Nc1ccc(F)c(Cl)c1.COc1cc2ncnc(Cl)c2cc1O>>COc1cc2ncnc(Nc3ccc(F)c(Cl)c3)c2cc1O",
          "scenario_id": "route-reactants-and-products-only",
          "source": {
            "path": "context/raw/yield/input.json",
            "locator": "/0/reaction_smiles"
          },
          "protocol_source": {
            "path": "context/raw/yield/protocol.json",
            "locator": "/inputs/0/reaction_smiles"
          }
        },
        "raw_diagnostic": {
          "normalized_prediction": 0.12241698801517487,
          "unclipped_model_percent": 60.08791760072162,
          "unclipped_model_percent_outside_0_to_100": false
        }
      }
    },
    {
      "step_id": "route-0.root.r0",
      "structure": {
        "forward_order": 2,
        "depends_on": [
          "route-0.root.r0.m1.r0"
        ],
        "reactant_smiles": [
          "ClCCCN1CCOCC1",
          "COc1cc2ncnc(Nc3ccc(F)c(Cl)c3)c2cc1O"
        ],
        "product_smiles": "COc1cc2ncnc(Nc3ccc(F)c(Cl)c3)c2cc1OCCCN1CCOCC1",
        "source": {
          "path": "context/solar-context.json",
          "locator": "/selected_route/steps/1"
        },
        "figure": {
          "path": "figures/step-02.png",
          "caption": "route-0.root.r0 단계의 반응 구조.",
          "source": {
            "path": "figures/manifest.json",
            "locator": "/steps/1/image"
          }
        }
      },
      "conditions": {
        "parrot": {
          "source": "context/raw/condition/conditions.csv",
          "evidence_status": "success",
          "candidates": [
            {
              "rank": 1,
              "score": "-0.67825",
              "component_smiles": [
                "CN(C)C=O",
                "O=C([O-])[O-].[K+].[K+]"
              ],
              "source_csv_line": 17
            },
            {
              "rank": 2,
              "score": "-1.84569",
              "component_smiles": [
                "CN(C)C=O",
                "Cl",
                "O=C([O-])[O-].[K+].[K+]"
              ],
              "source_csv_line": 18
            },
            {
              "rank": 3,
              "score": "-2.33891",
              "component_smiles": [
                "CN(C)C=O",
                "ClCCl",
                "O=C([O-])[O-].[K+].[K+]"
              ],
              "source_csv_line": 19
            }
          ]
        },
        "askcos": {
          "source": "context/raw/askcos/results.json",
          "execution_status": "completed",
          "evidence_status": "success",
          "raw_row_status": "success",
          "candidates": [
            {
              "rank": 1,
              "score": 0.0844330559715876,
              "temperature_k": 360.23,
              "temperature_c": 87.08,
              "component_smiles": [
                "CN(C)C=O",
                "O=C(O[K])O[K]",
                "CCCC[N+](CCCC)(CCCC)CCCC.[I-]"
              ],
              "source_locator": "#/1/candidates/0",
              "amounts_omitted_reason": "Raw amount units are unknown.",
              "roles_unassigned": true
            },
            {
              "rank": 2,
              "score": 0.021099644844464766,
              "temperature_k": 358.49,
              "temperature_c": 85.34,
              "component_smiles": [
                "CN(C)C=O",
                "O",
                "O=C(O[K])O[K]",
                "CCCC[N+](CCCC)(CCCC)CCCC.[I-]"
              ],
              "source_locator": "#/1/candidates/1",
              "amounts_omitted_reason": "Raw amount units are unknown.",
              "roles_unassigned": true
            },
            {
              "rank": 3,
              "score": 0.016248897112635115,
              "temperature_k": 357.97,
              "temperature_c": 84.82,
              "component_smiles": [
                "CN(C)C=O",
                "O=C(O[K])O[K]"
              ],
              "source_locator": "#/1/candidates/2",
              "amounts_omitted_reason": "Raw amount units are unknown.",
              "roles_unassigned": true
            }
          ]
        }
      },
      "yield": {
        "execution_status": "completed",
        "raw_row_status": "exploratory",
        "evidence_status": "unsupported",
        "applicability": "unknown",
        "validated_yield_percent": null,
        "source": "context/raw/yield/raw-predictions.json",
        "source_locator": "#/1",
        "submitted_input": {
          "reaction_smiles": "ClCCCN1CCOCC1.COc1cc2ncnc(Nc3ccc(F)c(Cl)c3)c2cc1O>>COc1cc2ncnc(Nc3ccc(F)c(Cl)c3)c2cc1OCCCN1CCOCC1",
          "scenario_id": "route-reactants-and-products-only",
          "source": {
            "path": "context/raw/yield/input.json",
            "locator": "/1/reaction_smiles"
          },
          "protocol_source": {
            "path": "context/raw/yield/protocol.json",
            "locator": "/inputs/1/reaction_smiles"
          }
        },
        "raw_diagnostic": {
          "normalized_prediction": -0.6230047345161438,
          "unclipped_model_percent": 40.21628761588543,
          "unclipped_model_percent_outside_0_to_100": false
        }
      }
    }
  ],
  "yield_protocol": {
    "checkpoint_name": "uspto_milligram_random_test_epochs_2_pretrained/checkpoint-30204-epoch-2",
    "repository_revision": "d9e6b87ce1b881978490d68bfc00021e3b48127a",
    "normalization": {
      "formula": "100 * (z * label_sample_std_fraction + label_mean_fraction), without clipping",
      "label_mean_fraction": 0.5682449635048635,
      "label_sample_std_fraction": 0.2665823839605277
    },
    "source": {
      "path": "context/raw/yield/protocol.json",
      "locators": {
        "checkpoint_name": "/model",
        "repository_revision": "/revision",
        "normalization": "/normalization"
      }
    }
  }
}
```

Use UTF-8 Markdown with ATX headings, paragraphs, optional bold text, inline HTTP(S) source links, pipe tables, and standalone PNG or JPEG image lines. Flat single-line list items and single-backtick inline literals are supported. Route images must be listed in the figure manifest; use bundle-relative paths like `figures/step-01.png`. Additional-analysis images may come from `research/` only when declared in the job file inventory and supported by the supplied notes. Describe their actual method and limitations, and do not substitute them for route or transition-state evidence. Put captions in their own paragraphs. Use Unicode for formulas. Avoid nested or wrapped lists, code fences, multiline code spans, HTML, math markup, footnotes, and reference-style links. Keep table rows contiguous. The later export must verify the page count and figure and table layout.

Record the actual model identifier, tool transcript, and output hash in the separate execution workflow after the run. This job manifest records input preparation.
