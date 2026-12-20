# Fresh combined synthesis report

Use the bundled synthesis-report skill to write one fresh Korean report covering gefitinib and linezolid. Use the case names 게피티닙 (gefitinib) and 리네졸리드 (linezolid) consistently. Write only report.md in this root. Do not read earlier reports, reviews or target-local task instructions. Verify all declared input hashes with the provided verifier before drafting; stop on changed or missing inputs. The complete PDF, including references, must not exceed 20 pages.

Cover target selection, the selected forward routes and dependencies, both condition models' rank-one records for all five steps, current exploratory yields and their unsupported applicability, all independent order-probe pairs and public controls, literature comparisons, MOPAC, EPI estimates and measured counterparts, independent geometry versus DS display, historical harness results, the final synthesis assessment and, as the closing section, the references. Write the eight section headings first, in order — 표적과 방법, 합성 경로, 조건, 수율과 검증, 문헌, 추가 분석, 종합 평가, 참고문헌 — then fill each one. A report that stops at the assessment is incomplete. Preserve null validated yields and separate model outputs, literature observations and interpretation. Stock membership is not experimental feasibility. Reaction count and longest depth are different quantities. Use short report_step labels in tables; retain source paths and target-local locators. Use clickable primary sources with example/page references, and caption each required image. Do not add optional candidate alternatives unless needed for a concrete conclusion. Correct your own draft after checking it; never change the declared inputs.

**Configured-stock context for the route results** — `report-facts/research-sections/interpretation_scope.json` (SHA-256 `251e82a0c4ae4ae4219b200a796caaa5aae5b39d0c58a06ca067483fc1e658fb`; 6097 bytes), `/interpretation_scope/rows/2`
- 두 표적의 선택 경로 모두 탐색에 사용한 ZINC 재고에 도달했다.
- 구매 가능성과 실험적 합성 가능성은 재고 도달 결과만으로 확인할 수 없다.

## Enriched evidence indexes

Read `report-facts/structure-features.json` and every research section below before drafting. The deterministic verifier checks the full manifest and every input fingerprint. Full target indexes `report-facts/gefitinib.json` and `report-facts/linezolid.json` remain available for supplementary candidates and provenance, but duplicate reading is not required. The shared research files are in `targets/gefitinib/research/`. Use published sources and locators for evidence. Historical original-source fields describe provenance. Include the seven core figures and the two additional analysis figures listed in the research index. Present ASKCOS candidates using their `report_display` fields. Before writing the condition tables, reread `report-facts/research-sections/required_model_results.json`: it projects all ten required rank-one records with exact root-relative source paths. Its table_cells are deterministic data transcriptions, not report prose: copy these cells verbatim to keep chemical strings in inline code. Use required_model_results to write one capability row per condition model. Include required_model_results.capability_score_limit in the existing interpretation-limit column. Distinguish absent output fields, unassigned component roles, and unknown amount units. Use the candidate's source row for its slots and roles. Match each component's exact token in `report-facts/research-sections/chemical_reference/condition_components.json` for its identity, and retain any unresolved identity. For a declared harness comparison contract, use all table_rows under the header 항목 | OpenCode | Pi and all coverage_rows.table_cells under 커버리지 항목 | OpenCode | Pi.

**Historical harness comparison context** — `report-facts/research-sections/interpretation_scope.json` (SHA-256 `251e82a0c4ae4ae4219b200a796caaa5aae5b39d0c58a06ca067483fc1e658fb`; 6097 bytes), `/interpretation_scope/rows/1`
- OpenCode와 Pi의 과거 비교는 같은 스킬, 선언 입력 293개, 모델과 추론 설정을 사용했다.
- 실제 API 요청, 도구 스키마, 토큰 집계의 동등성은 미확인이다.

Use the declared required_method_sources section for calculation methods, model repository links and recorded versions, target-local raw condition paths, and the declared measured property citations. Do not renumber JSON pointers across targets or infer CSV line numbers from read-page offsets.
In Literature, copy the declared candidate–precedent matrix headers and rows from the chemical_interpretation section exactly. Keep the primary links and locators in their cells.
Use the headers and rows of required_method_sources.target_identity_display for the target identity table.
Use route_dependencies.figure_captions for the declared image paths, alt text and neutral captions. Keep step chemistry in the route prose.

**Course evidence in route order**
Source: `report-facts/research-sections/chemical_interpretation.json` (SHA-256 `00b5a8b0c2e0a8a25cc1bc334218a43298b79bc4726a5d0069888684254d6778`; 18512 bytes).
Explain the declared movements, formal charges and limits in route prose. Retain each evidence level and primary source.
Give experimental roles only in the declared course sources table.
- **G1** — `/chemical_interpretation/G1/course_explanation`
  - Evidence level: 동일 기질의 실험 선례 · 교육용 화살표
  - Electron-pair movement: 아닐린 N 비공유전자쌍 → 퀴나졸린 C4, C4=N3 π 전자쌍 → N3. N3 전자쌍이 C4=N3를 회복하고 C4–Cl 결합 전자쌍은 Cl로 이동한다. 탈양성자화 시 아닐린 N–H 결합 전자쌍은 N으로 돌아간다.
  - Formal charge: 교육용 구조에서 아닐린 N은 0 → +1 → 0, 고리 N3는 0 → −1 → 0이다. 이탈 Cl의 형식전하는 −1이다.
  - Limits: 실험은 생성물 연결성을 뒷받침한다. 중간체, 양성자 수용체, 소단계 순서는 확인되지 않았다.
  - Primary source: https://run.unl.pt/server/api/core/bitstreams/209c642a-9375-40b2-9f1b-87eac07d5b3a/content#page=88
- **G2** — `/chemical_interpretation/G2/course_explanation`
  - Evidence level: 동일 기질의 실험 선례 · 문헌이 제안한 Williamson 기전
  - Electron-pair movement: 염기 O 비공유전자쌍 → 페놀의 H, O–H 결합 전자쌍 → 페놀 O. 페녹사이드 O 비공유전자쌍 → 말단 1차 탄소, C–Cl 결합 전자쌍 → Cl.
  - Formal charge: 제안 도식에서 페놀 O는 0 → −1 → 0이며 이탈 Cl의 형식전하는 −1이다.
  - Limits: Sousa 그림 II.11의 염기는 OH⁻로 그려졌고 실험에는 K₂CO₃가 기재됐다. 용액 속 이온 상태와 경쟁 O/N 알킬화의 순서는 확인되지 않았다.
  - Primary source: https://run.unl.pt/server/api/core/bitstreams/209c642a-9375-40b2-9f1b-87eac07d5b3a/content#page=43
  - Primary source: https://www.mdpi.org/molecules/papers/11040286.pdf#page=11
- **L1** — `/chemical_interpretation/L1/course_explanation`
  - Evidence level: 유사 기질의 실험 선례 · 교육용 화살표
  - Electron-pair movement: 곁사슬 아민 N 비공유전자쌍 → 아세트산 무수물의 카보닐 C, C=O π 전자쌍 → O. O 전자쌍이 C=O를 회복하고 아실 C–O 결합 전자쌍은 이탈하는 아세트산 이온의 O로 간다. 탈양성자화 시 N–H 결합 전자쌍은 N으로 돌아간다.
  - Formal charge: 교육용 중간체에서 아민 N은 +1, 카보닐 O는 −1이다. 생성물의 아미드 N과 카보닐 O는 중성이며 고리 N–H는 유지된다.
  - Limits: 예 25의 고리 N은 이미 아릴화돼 있다. 선택 L1의 두 N 사이 선택성, 반응 매질, 중간체와 양성자 전달 경로는 확인되지 않았다.
  - Primary source: https://patentimages.storage.googleapis.com/f5/f9/b4/5d9ba99f875c5e/EP2899185B1.pdf#page=16
- **L2** — `/chemical_interpretation/L2/course_explanation`
  - Evidence level: 선택 경로의 구조 비교 · 카복실산 유사체 실험 선례
  - Electron-pair movement: 소단계의 전자쌍 이동은 미확인이다.
  - Formal charge: 선택 경로에서 모르폴린 N은 전후 모두 중성이며 N–H에서 H 없는 N으로 바뀐다. Br에 para인 F를 모르폴린 N이 대체하고, 남은 F는 Br에 meta, 모르폴린에 ortho다.
  - Limits: 선택된 브로모아렌의 실험 성립 여부, 위치선택성, 전자쌍 이동 순서와 양성자 수용체는 확인되지 않았다.
  - Primary source: https://patentimages.storage.googleapis.com/f5/f9/b4/5d9ba99f875c5e/EP2899185B1.pdf#page=14
- **L3** — `/chemical_interpretation/L3/course_explanation`
  - Evidence level: 동일 기질의 실험 선례 · 형식전하 설명만 가능
  - Electron-pair movement: 형식적 탈양성자화에서 염기 비공유전자쌍 → 고리 N–H의 H, N–H 결합 전자쌍 → 고리 N. 아릴 C–Br 결합 활성화와 C–N 결합 형성의 소단계 화살표는 미확인이다.
  - Formal charge: 고리 N은 출발물과 생성물에서 중성이다. 탈양성자화 도식의 N⁻와 이탈 Br⁻는 형식전하 표시이며 실제 자유 이온 상태는 확인되지 않았다.
  - Limits: 특허는 생성물과 조건을 보고한다. 활성 구리 종, 산화수 변화 및 촉매 순환은 확인되지 않았다.
  - Primary source: https://patentimages.storage.googleapis.com/72/ba/9e/d50f5f780aff4d/CN102850288A.pdf#page=6

Use required_method_sources.yield_checkpoint_display for the existing Yield-BERT methods row, with the exact checkpoint directory and the separately labeled repository revision.
Use the headers and rows of required_method_sources.auxiliary_method_display for a compact auxiliary methods table. Keep calculation, coordinate preparation, and rendering roles distinct. When the geometry method cell gives the full independent-probe count and IDs, preserve that scope. The distance comparison IDs and the conformer used in the two rendered views are separate. State the recorded tool versions in the table and use the analysis sections for interpretation.
For the measured property table, copy the headers and every row of required_method_sources.measured_property_display exactly once. Keep MP and DSC in separate rows and retain each source link and locator.
Copy the headers and rows of yield_input_distinction.current_yield_display for the current yield table. Explain raw prediction classification separately in prose.
Copy the headers and every row of yield_input_distinction.order_probe_display exactly once in the separate order-probe table. Keep the original, reversed and current-match columns distinct. The current-match column compares output values. For actual submitted component order, use the bound target-local context/raw/yield/input.json, not numerical agreement with a probe scenario.
Copy the heading, headers and rows of structure_class_facts.course_sources_display near the route explanations. Use the three distinct headings, headers and rows of yield_input_distinction.current_yield_scope_display, uspto_control_display and drfp_control_display in the yield chapter. These tables carry the evidence facts. Use prose for interpretation without repeating the tables.
In the existing 선택성 prospective check cell, identify 14′/14 (gefitinib) as the direction to measure in the reaction mixture before workup.
If the checker reports `selectivity_ratio` / `ratio_mismatch`, reread `report-facts/research-sections/supplementary_assessment.json` at `/supplementary_assessment/criteria/selectivity/proposed_check`. In the existing selectivity check cell, confirm the declared numerator and denominator order, the reaction-mixture sample before workup, and an explicit proposal to measure the ratio. An isolated yield measures a different endpoint and cannot validate a product ratio.
In the four-column property comparison table, include both declared rows from physical_control.comparison_display, preserving the values, units, approximate markers and source links.
Use target_physical_properties.estimates_display for the four-column target EPI table. Include every target row and all verification_statements alongside the table.
Place the MP/DSC verification statement beside the measured property rows.
Reread `report-facts/research-sections/interpretation_scope.json` in full before the closing assessment. Use its advisory table as a compact summary where it helps explain the scope of the findings and the remaining checks. Keep the closing assessment table.

Read `report-facts/literature-table-source.md` and `report-facts/research-sections/literature_crosswalk.json` in full before drafting the literature table. Use all declared rows. Copy the step, linked source with its locator, and declared conditions from the Markdown table. Author the blank third cell in Korean using the JSON match field and its caveats. Copy the fifth cell verbatim for rows declaring `literal-outcomes-v1`. For other rows, author the fifth cell from the JSON outcome evidence. Preserve yield, purity, ee, and what was measured. Keep interpretation separate from the reported measurements.

Read every research section listed below in full before drafting. If a read is truncated, resume at the next line. The sections contain the same facts as the aggregate `report-facts/research-facts.json`.

- `report-facts/research-sections/additional_analysis_figures.json`
- `report-facts/research-sections/approach_geometry.json`
- `report-facts/research-sections/chemical_interpretation.json`
- `report-facts/research-sections/chemical_reference/condition_components.json`
- `report-facts/research-sections/chemical_reference/model_repositories.json`
- `report-facts/research-sections/chemical_reference/reaction_figures.json`
- `report-facts/research-sections/chemical_reference/route_search.json`
- `report-facts/research-sections/chemical_reference/schema.json`
- `report-facts/research-sections/chemical_reference/target_aryl_identity.json`
- `report-facts/research-sections/drfp_split.json`
- `report-facts/research-sections/epi_reaction_comparison.json`
- `report-facts/research-sections/harness_comparison.json`
- `report-facts/research-sections/identities.json`
- `report-facts/research-sections/interpretation_scope.json`
- `report-facts/research-sections/literature_crosswalk.json`
- `report-facts/research-sections/mopac_analysis.json`
- `report-facts/research-sections/optional_mopac_partial_charges.json`
- `report-facts/research-sections/physical_api_sources.json`
- `report-facts/research-sections/physical_control.json`
- `report-facts/research-sections/required_method_sources.json`
- `report-facts/research-sections/required_model_results.json`
- `report-facts/research-sections/route_dependencies.json`
- `report-facts/research-sections/route_timing_seconds.json`
- `report-facts/research-sections/schema.json`
- `report-facts/research-sections/scope.json`
- `report-facts/research-sections/source_bibliography.json`
- `report-facts/research-sections/sources.json`
- `report-facts/research-sections/structure_class_facts.json`
- `report-facts/research-sections/supplementary_assessment.json`
- `report-facts/research-sections/target_physical_properties.json`
- `report-facts/research-sections/target_substituent_positions.json`
- `report-facts/research-sections/uspto_public_control.json`
- `report-facts/research-sections/yield_input_distinction.json`
- `report-facts/research-sections/yield_status_layers.json`
