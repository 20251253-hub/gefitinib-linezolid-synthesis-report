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
| 제출 라벨 | `linezolid` |
| 제출 SMILES | `CC(=O)NC[C@H]1CN(c2ccc(N3CCOCC3)c(F)c2)C(=O)O1` |
| 검증된 이성질체 SMILES | `CC(=O)NC[C@H]1CN(c2ccc(N3CCOCC3)c(F)c2)C(=O)O1` |
| InChIKey | `TYZROVQLWOKYKF-ZDUSSCGKSA-N` |
| 분자식 | `C16H20FN3O4` |
| 형식 전하 | 0 |
| 기록된 원자 입체중심 | `[[5, "S"]]` |

표적 출처: `context/solar-context.json` `/target/validated`, `/target`.

입체중심 출처: `figures/manifest.json` `/target/chiral_centers`.

![검증된 표적 구조](figures/target.png)

검증된 표적 구조. 출처: `figures/manifest.json` `/target/image`.

## 2. 합성 경로

### 단계 1

단계 ID: `route-0.root.r0.m0.r0`.

선행 단계: 없음.

반응 SMILES: `CC(=O)OC(C)=O.NC[C@H]1CNC(=O)O1>>CC(=O)NC[C@H]1CNC(=O)O1`.

구조·의존관계 출처: `context/solar-context.json` `/selected_route/steps/0`.

![단계 1 반응](figures/step-01.png)

단계 1 반응 구조. 출처: `figures/manifest.json` `/steps/0/image`.

### 단계 2

단계 ID: `route-0.root.r0.m1.r0`.

선행 단계: 없음.

반응 SMILES: `C1COCCN1.Fc1ccc(Br)cc1F>>Fc1cc(Br)ccc1N1CCOCC1`.

구조·의존관계 출처: `context/solar-context.json` `/selected_route/steps/1`.

![단계 2 반응](figures/step-02.png)

단계 2 반응 구조. 출처: `figures/manifest.json` `/steps/1/image`.

### 단계 3

단계 ID: `route-0.root.r0`.

선행 단계: `route-0.root.r0.m0.r0`, `route-0.root.r0.m1.r0`.

반응 SMILES: `CC(=O)NC[C@H]1CNC(=O)O1.Fc1cc(Br)ccc1N1CCOCC1>>CC(=O)NC[C@H]1CN(c2ccc(N3CCOCC3)c(F)c2)C(=O)O1`.

구조·의존관계 출처: `context/solar-context.json` `/selected_route/steps/2`.

![단계 3 반응](figures/step-03.png)

단계 3 반응 구조. 출처: `figures/manifest.json` `/steps/2/image`.
```

### Declared selected-route display

For a standalone selected route, use the structure records as the basis of the route explanation. Preserve the exact step IDs, forward dependencies and reactant and product SMILES, and use the declared step figure paths and captions. Add chemical names, ring locants and bond-change claims only from separately verified records. Follow the combined job's figure paths and required tables in a combined bundle. Use the declared yield protocol checkpoint, revision and exact normalization formula and parameters with their source locators when available. Each condition source contributes at most three ranked rows. Component names do not assign roles or amounts. Keep raw diagnostic values separate from execution, evidence, applicability and validated yield. An absent value is unavailable. Describe only the recorded Yield-BERT submitted reactions and scenarios. Preserve each exact submitted reaction and cite its input source when supplied. Report repeated or reordered Yield-BERT inputs only when separately declared with their own results. Parrot canonicalization is not a Yield-BERT order probe. The normalized prediction is a dimensionless z value and has no prescribed 0–100 bounds. The outside-0–100 flag describes only the unclipped model percent. Follow any separate required tables declared by the job.

```json
{
  "steps": [
    {
      "step_id": "route-0.root.r0.m0.r0",
      "structure": {
        "forward_order": 1,
        "depends_on": [],
        "reactant_smiles": [
          "CC(=O)OC(C)=O",
          "NC[C@H]1CNC(=O)O1"
        ],
        "product_smiles": "CC(=O)NC[C@H]1CNC(=O)O1",
        "source": {
          "path": "context/solar-context.json",
          "locator": "/selected_route/steps/0"
        },
        "figure": {
          "path": "figures/step-01.png",
          "caption": "route-0.root.r0.m0.r0 단계의 반응 구조.",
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
              "score": "-2.69924",
              "component_smiles": [
                "ClCCl",
                "CCN(CC)CC"
              ],
              "source_csv_line": 2
            },
            {
              "rank": 2,
              "score": "-2.75451",
              "component_smiles": [
                "c1ccncc1"
              ],
              "source_csv_line": 3
            },
            {
              "rank": 3,
              "score": "-3.00519",
              "component_smiles": [
                "ClCCl",
                "c1ccncc1"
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
              "score": 0.08953845240261815,
              "temperature_k": 295.99,
              "temperature_c": 22.84,
              "component_smiles": [
                "c1ccncc1"
              ],
              "source_locator": "#/0/candidates/0",
              "amounts_omitted_reason": "Raw amount units are unknown.",
              "roles_unassigned": true
            },
            {
              "rank": 2,
              "score": 0.030850931326462907,
              "temperature_k": 293.73,
              "temperature_c": 20.58,
              "component_smiles": [
                "O",
                "c1ccncc1"
              ],
              "source_locator": "#/0/candidates/1",
              "amounts_omitted_reason": "Raw amount units are unknown.",
              "roles_unassigned": true
            },
            {
              "rank": 3,
              "score": 0.029983671217432704,
              "temperature_k": 286.12,
              "temperature_c": 12.97,
              "component_smiles": [
                "ClCCl",
                "CCN(CC)CC"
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
          "reaction_smiles": "CC(=O)OC(C)=O.NC[C@H]1CNC(=O)O1>>CC(=O)NC[C@H]1CNC(=O)O1",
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
          "normalized_prediction": 0.4236641824245453,
          "unclipped_model_percent": 68.11863712542868,
          "unclipped_model_percent_outside_0_to_100": false
        }
      }
    },
    {
      "step_id": "route-0.root.r0.m1.r0",
      "structure": {
        "forward_order": 2,
        "depends_on": [],
        "reactant_smiles": [
          "C1COCCN1",
          "Fc1ccc(Br)cc1F"
        ],
        "product_smiles": "Fc1cc(Br)ccc1N1CCOCC1",
        "source": {
          "path": "context/solar-context.json",
          "locator": "/selected_route/steps/1"
        },
        "figure": {
          "path": "figures/step-02.png",
          "caption": "route-0.root.r0.m1.r0 단계의 반응 구조.",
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
              "score": "-2.57933",
              "component_smiles": [
                "CN(C)C=O",
                "O=C([O-])[O-].[K+].[K+]"
              ],
              "source_csv_line": 17
            },
            {
              "rank": 2,
              "score": "-2.63039",
              "component_smiles": [
                "CS(C)=O",
                "O=C([O-])[O-].[K+].[K+]"
              ],
              "source_csv_line": 18
            },
            {
              "rank": 3,
              "score": "-3.23304",
              "component_smiles": [
                "CC#N",
                "CCN(C(C)C)C(C)C"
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
              "score": 0.009793153544331584,
              "temperature_k": 366.36,
              "temperature_c": 93.21,
              "component_smiles": [
                "CN(C)C=O",
                "O",
                "O=C(O[K])O[K]"
              ],
              "source_locator": "#/1/candidates/0",
              "amounts_omitted_reason": "Raw amount units are unknown.",
              "roles_unassigned": true
            },
            {
              "rank": 2,
              "score": 0.009666870102418363,
              "temperature_k": 407.99,
              "temperature_c": 134.84,
              "component_smiles": [
                "O",
                "CCOC(C)=O",
                "CS(C)=O"
              ],
              "source_locator": "#/1/candidates/1",
              "amounts_omitted_reason": "Raw amount units are unknown.",
              "roles_unassigned": true
            },
            {
              "rank": 3,
              "score": 0.005721559486086689,
              "temperature_k": 413.3,
              "temperature_c": 140.15,
              "component_smiles": [
                "CCOC(C)=O",
                "CS(C)=O"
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
          "reaction_smiles": "C1COCCN1.Fc1ccc(Br)cc1F>>Fc1cc(Br)ccc1N1CCOCC1",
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
          "normalized_prediction": 0.22838522493839264,
          "unclipped_model_percent": 62.91284412303016,
          "unclipped_model_percent_outside_0_to_100": false
        }
      }
    },
    {
      "step_id": "route-0.root.r0",
      "structure": {
        "forward_order": 3,
        "depends_on": [
          "route-0.root.r0.m0.r0",
          "route-0.root.r0.m1.r0"
        ],
        "reactant_smiles": [
          "CC(=O)NC[C@H]1CNC(=O)O1",
          "Fc1cc(Br)ccc1N1CCOCC1"
        ],
        "product_smiles": "CC(=O)NC[C@H]1CN(c2ccc(N3CCOCC3)c(F)c2)C(=O)O1",
        "source": {
          "path": "context/solar-context.json",
          "locator": "/selected_route/steps/2"
        },
        "figure": {
          "path": "figures/step-03.png",
          "caption": "route-0.root.r0 단계의 반응 구조.",
          "source": {
            "path": "figures/manifest.json",
            "locator": "/steps/2/image"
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
              "score": "-1.65653",
              "component_smiles": [
                "I[Cu]I",
                "C1COCCO1",
                "N[C@@H]1CCCC[C@H]1N",
                "O=C([O-])[O-].[K+].[K+]"
              ],
              "source_csv_line": 32
            },
            {
              "rank": 2,
              "score": "-1.77403",
              "component_smiles": [
                "[Cu]I",
                "C1COCCO1",
                "N[C@@H]1CCCC[C@H]1N",
                "O=C([O-])[O-].[K+].[K+]"
              ],
              "source_csv_line": 33
            },
            {
              "rank": 3,
              "score": "-2.89519",
              "component_smiles": [
                "[Cu]I",
                "C1COCCO1",
                "CNCCNC",
                "O=C([O-])[O-].[K+].[K+]"
              ],
              "source_csv_line": 34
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
              "score": 0.07343502918883536,
              "temperature_k": 365.96,
              "temperature_c": 92.81,
              "component_smiles": [
                "C1COCCO1",
                "O=P(O[K])(O[K])O[K]",
                "[Cu]I"
              ],
              "source_locator": "#/2/candidates/0",
              "amounts_omitted_reason": "Raw amount units are unknown.",
              "roles_unassigned": true
            },
            {
              "rank": 2,
              "score": 0.060343833137011936,
              "temperature_k": 361.76,
              "temperature_c": 88.61,
              "component_smiles": [
                "O=C(O[K])O[K]",
                "C1COCCO1",
                "[Cu]I"
              ],
              "source_locator": "#/2/candidates/1",
              "amounts_omitted_reason": "Raw amount units are unknown.",
              "roles_unassigned": true
            },
            {
              "rank": 3,
              "score": 0.03911322456364971,
              "temperature_k": 366.47,
              "temperature_c": 93.32,
              "component_smiles": [
                "O=P(O[K])(O[K])O[K]",
                "[Cu]I"
              ],
              "source_locator": "#/2/candidates/2",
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
        "source_locator": "#/2",
        "submitted_input": {
          "reaction_smiles": "CC(=O)NC[C@H]1CNC(=O)O1.Fc1cc(Br)ccc1N1CCOCC1>>CC(=O)NC[C@H]1CN(c2ccc(N3CCOCC3)c(F)c2)C(=O)O1",
          "scenario_id": "route-reactants-and-products-only",
          "source": {
            "path": "context/raw/yield/input.json",
            "locator": "/2/reaction_smiles"
          },
          "protocol_source": {
            "path": "context/raw/yield/protocol.json",
            "locator": "/inputs/2/reaction_smiles"
          }
        },
        "raw_diagnostic": {
          "normalized_prediction": -0.20613417029380798,
          "unclipped_model_percent": 51.32932249722148,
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
