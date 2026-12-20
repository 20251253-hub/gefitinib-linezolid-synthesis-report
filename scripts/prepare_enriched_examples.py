"""Prepare the enriched two-target writer job from the public saved-evidence packs."""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    sys.dont_write_bytecode = True

if __package__:
    from .build_report_facts import build_facts, fingerprint, parse
    from .check_report import (
        ASSESSMENT_CLOSING_CONTRACT, LITERATURE_DISPLAY_CONTRACT, LITERATURE_OUTCOME_CONTRACT,
        assessment_closing_labels, candidate_precedent_rows, literature_display_values, literature_outcome_cell,
        current_yield_display, measured_property_display, order_probe_display, physical_control_display,
        target_epi_display, yield_percent_display, ENRICHED_DISPLAYS, ENRICHED_PROSE_PERIOD_POLICIES,
        COURSE_ROLE_HEADER, COURSE_SOURCE_FIELDS, COURSE_SOURCES_V2,
        TARGET_EPI_CAUSE_CONTRACT, TARGET_EPI_CONTRACT, TARGET_EPI_PREDICTION_FORM_CONTRACT,
        TARGET_EPI_RELATIONSHIP_CONTRACT, TARGET_EPI_RELATIONSHIP_CONTRACTS,
        target_epi_gap_cause_statement, target_epi_prediction_form_statement,
        selectivity_ratio_labels,
    )
    from .prepare_combined_solar_job import MANIFEST, TASK, checked_path, prepare as combine, source_file
    from .prepare_solar_job import CONTEXT, EVIDENCE, SKILL, Snapshot, load_object, prepare, require, safe_relative, yield_submitted_inputs
    from .run_solar_writer import required_images
    from .validate_evidence import validate_bundle
    from .verify_solar_inputs import verify
else:
    from build_report_facts import build_facts, fingerprint, parse
    from check_report import (
        ASSESSMENT_CLOSING_CONTRACT, LITERATURE_DISPLAY_CONTRACT, LITERATURE_OUTCOME_CONTRACT,
        assessment_closing_labels, candidate_precedent_rows, literature_display_values, literature_outcome_cell,
        current_yield_display, measured_property_display, order_probe_display, physical_control_display,
        target_epi_display, yield_percent_display, ENRICHED_DISPLAYS, ENRICHED_PROSE_PERIOD_POLICIES,
        COURSE_ROLE_HEADER, COURSE_SOURCE_FIELDS, COURSE_SOURCES_V2,
        TARGET_EPI_CAUSE_CONTRACT, TARGET_EPI_CONTRACT, TARGET_EPI_PREDICTION_FORM_CONTRACT,
        TARGET_EPI_RELATIONSHIP_CONTRACT, TARGET_EPI_RELATIONSHIP_CONTRACTS,
        target_epi_gap_cause_statement, target_epi_prediction_form_statement,
        selectivity_ratio_labels,
    )
    from prepare_combined_solar_job import MANIFEST, TASK, checked_path, prepare as combine, source_file
    from prepare_solar_job import CONTEXT, EVIDENCE, SKILL, Snapshot, load_object, prepare, require, safe_relative, yield_submitted_inputs
    from run_solar_writer import required_images
    from validate_evidence import validate_bundle
    from verify_solar_inputs import verify


PROJECT = Path(__file__).resolve().parents[1]
TARGETS = ("gefitinib", "linezolid")
TARGET_LABELS = {"gefitinib": "게피티닙", "linezolid": "리네졸리드"}
SHARED_RESEARCH = "targets/gefitinib/research"
RESEARCH_FACTS = "report-facts/research-facts.json"
RESEARCH_SECTIONS = "report-facts/research-sections"
LITERATURE_TABLE_SOURCE = "report-facts/literature-table-source.md"
CHEMICAL_REFERENCE_SPLIT_BYTES = 15_000
MAX_RESEARCH_SECTION_BYTES = 20_000
OPENCODE_READ_LINE_LIMIT = 2_000
# Pi textPage reserves 512 bytes of its 24 KiB output budget for the envelope.
MAX_ESCAPED_SECTION_BYTES = 24 * 1024 - 512
STRUCTURE_FEATURES = "report-facts/structure-features.json"

# Exact saved spellings. Unlisted source strings pass through verbatim.
LITERATURE_LOCATOR_DISPLAY = {
    "WO2008125867A2 Example1": "WO2008125867A2 Example 1",
    "Sousa TableII.4 entry1": "Sousa Table II.4 entry 1",
    "Sousa TableII.4 entry5": "Sousa Table II.4 entry 5",
    "Knesl et al. Molecules2006 11(4),286–297,compound3,p296": "Knesl et al. Molecules 2006 11(4), 286–297, compound 3, p 296",
    "WO2015188318A1 Example5": "WO2015188318A1 Example 5",
    "WO2013180403A1 ComparativeExample2-1": "WO2013180403A1 Comparative Example 2-1",
    "EP2899185B1 Example25": "EP2899185B1 Example 25",
    "EP2899185B1 Example16": "EP2899185B1 Example 16",
    "CN102850288A Example1 [0021–0022]": "CN102850288A Example 1 [0021–0022]",
}
LITERATURE_CONDITIONS_DISPLAY = {
    "DMF, K2CO3, 80°C, 24h; 1.5equiv22,2equivbase": "DMF, K2CO3, 80 °C, 24 h; 1.5 equiv 22, 2 equiv base",
    "tert-butanol reflux24h;1.1equiv22;K2CO3 2equiv": "tert-butanol reflux 24 h; 1.1 equiv 22; K2CO3 2 equiv",
    "DMF; K2CO3,80°C,12h,Ar": "DMF; K2CO3, 80 °C, 12 h, Ar",
    ("Aqueous HCl/DCM hydrolysis at room temperature; neutralize to about pH7; add Ac2O at room temperature for 1h; "
     "ethyl acetate recrystallization. Combined sequence, not current L1 alone."):
    ("Aqueous HCl/DCM hydrolysis at room temperature; neutralize to about pH 7; add Ac2O at room temperature for 1 h; "
     "ethyl acetate recrystallization. Combined sequence, not current L1 alone."),
    ("Reflux in morpholine; starting-material disappearance in a 29h sample; acidification and ethanol recrystallization. "
     "Difluorobenzoic acid analogue, not current L2 substrate."):
    ("Reflux in morpholine; starting-material disappearance in a 29 h sample; acidification and ethanol recrystallization. "
     "Difluorobenzoic acid analogue, not current L2 substrate."),
    "CuI,K2CO3,(±)-1,2-cyclohexanediamine,1,4-dioxane,N2,110°C,20h":
        "CuI, K2CO3, (±)-1,2-cyclohexanediamine, 1,4-dioxane, N2, 110 °C, 20 h",
}


def json_bytes(data, *, indent=2):
    return (json.dumps(data, indent=indent, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def section_limit(content, *, pretty):
    if len(content) >= MAX_RESEARCH_SECTION_BYTES:
        return "size limit"
    text = content.decode("utf-8")
    if pretty and any(len(line.encode("utf-16-le")) // 2 >= OPENCODE_READ_LINE_LIMIT
                      for line in text.split("\n")):
        return "OpenCode line limit"
    if len(json.dumps(text, ensure_ascii=False).encode("utf-8")) > MAX_ESCAPED_SECTION_BYTES:
        return "escaped Pi page limit"
    return None


def section_bytes(name, piece, *, section_format):
    pretty = section_format == "pretty"
    if pretty:
        content = json_bytes(piece, indent=1 if name == "required_method_sources" else 2)
        if name in {"chemical_interpretation", "structure_class_facts", "yield_input_distinction"} and section_limit(content, pretty=True):
            content = json_bytes(piece, indent=0)
    else:
        content = (json.dumps(piece, ensure_ascii=False, sort_keys=True, allow_nan=False,
                              separators=(",", ":")) + "\n").encode("utf-8")
    limit = section_limit(content, pretty=pretty)
    require(limit is None, f"Research section exceeds {limit}: {name}")
    return content


def checked_read(root, name, expected):
    raw = source_file(root, safe_relative(name)).read_bytes()
    require(fingerprint(raw) == expected, f"{name}: published fingerprint mismatch")
    return raw


@dataclass(frozen=True)
class Binding:
    path: str
    original: dict
    published: dict
    keep_locator: bool
    locator_map: dict | None = None


def core_bindings(core):
    manifest = load_object(source_file(core, "manifest.json"))
    require(manifest.get("format") == "solar-saved-core-fixtures" and manifest.get("schema_version") == 1,
            "Expected the version 1 core fixture manifest")
    require(set(manifest["targets"]) == set(TARGETS), "Unexpected core target set")
    bindings = {}
    for target in TARGETS:
        for entry in manifest["targets"][target]["artifacts"]:
            path = safe_relative(entry["path"])
            require(path.startswith(f"{target}/context/") or path.startswith(f"{target}/figures/"),
                    f"Unexpected core artifact path: {path}")
            original = safe_relative(entry["source_locator"])
            require(original == f"targets/{path}" and original not in bindings,
                    f"Invalid or duplicate core source locator: {original}")
            checked_read(core, path, entry["published"])
            # Portable contexts preserve scientific JSON pointers and figure step records.
            bindings[original] = Binding(original, entry["original"], entry["published"], True)
    return bindings


def verify_child_core(job, target, bindings):
    manifest = load_object(source_file(job, MANIFEST))
    prefix = f"targets/{target}/"
    expected = {path.removeprefix(prefix): item.published for path, item in bindings.items() if path.startswith(prefix)}
    actual = {path: item for path, item in manifest["files"].items() if path.startswith(("context/", "figures/"))}
    require(actual == expected, f"{target}: prepared core inventory differs from the package")


def load_research_pack(root, core):
    manifest = load_object(source_file(root, "manifest.json"))
    require(manifest.get("schema") == "shared-enriched-research-pack-v1"
            and manifest.get("path_base") == "this_directory", "Unexpected research pack manifest")
    artifacts = manifest["artifacts"]
    sources = manifest["source_map"]
    assets = {safe_relative(path): checked_read(root, path, {"bytes": item["bytes"], "sha256": item["sha256"]})
              for path, item in artifacts.items()}
    bindings = {}
    for original, item in sources.items():
        safe_relative(original)
        path = safe_relative(item["path"])
        require(path in assets and fingerprint(assets[path]) == item["published"],
                f"{original}: mapped research fingerprint differs from its published artifact")
        policy = item["locator_policy"]
        require(policy in ("byte_exact", "line_numbers_preserved_links_updated", "original_source_only"),
                f"{original}: unknown locator policy")
        require(policy != "byte_exact" or item["original"] == item["published"],
                f"{original}: byte-exact source fingerprints differ")
        bindings[original] = Binding(f"{SHARED_RESEARCH}/{path}", item["original"], item["published"],
                                     policy != "original_source_only", item.get("locator_map"))
    for original, item in manifest["core_bindings"].items():
        policy = item["locator_policy"]
        require(policy in ("byte_exact", "rebind_to_portable_output"), f"{original}: unknown core locator policy")
        if original == "targets/gefitinib/references/models.md":
            require(item["path"] == "../../../references/models.md" and policy == "byte_exact"
                    and item["original"] == item["published"], "Unexpected canonical reference binding")
            checked_read(PROJECT, "references/models.md", item["published"])
        else:
            require(original in core and item["path"] == f"../core/{original.removeprefix('targets/')}"
                    and core[original].original == item["original"] and core[original].published == item["published"],
                    f"{original}: research pack binding differs from the core fixture")
            require(policy != "byte_exact" or item["original"] == item["published"],
                    f"{original}: byte-exact core fingerprints differ")
    require(manifest["template"] == sources[RESEARCH_FACTS]["path"], "Unexpected research facts template")
    templates = []
    for name in (RESEARCH_FACTS, STRUCTURE_FEATURES):
        path = sources[name]["path"]
        templates.append(parse(assets.pop(path), dict, path))
    for path in (".gitattributes", "README.md"):
        assets.pop(path)
    return assets, *templates, bindings


def rebind_source(record, bindings, inventory):
    path = safe_relative(record["path"])
    supplied = record["sha256"]
    if path not in bindings:
        require(path in inventory and supplied == inventory[path]["sha256"], f"Unmapped research source: {path}")
        return record
    binding = bindings[path]
    require(supplied == binding.original["sha256"], f"{path}: original source SHA-256 mismatch")
    require(inventory.get(binding.path) == binding.published, f"{path}: published source is absent or changed")
    linked = {**record, "path": binding.path, "sha256": binding.published["sha256"]}
    if path != binding.path or binding.original != binding.published or not binding.keep_locator:
        linked["original_source"] = {key: record[key] for key in ("path", "sha256", "locator") if key in record}
    if not binding.keep_locator:
        locator = linked.pop("locator", None)
        if binding.locator_map and locator in binding.locator_map:
            linked["locator"] = binding.locator_map[locator]
    return linked


def rebind_research(value, bindings, inventory):
    if isinstance(value, list):
        return [rebind_research(item, bindings, inventory) for item in value]
    if not isinstance(value, dict):
        return value
    if "path" in value and "sha256" in value:
        return rebind_source(value, bindings, inventory)
    linked = {}
    for key, item in value.items():
        if key == "image":
            path = safe_relative(item)
            image = bindings[path].path if path in bindings else path
            require(image in inventory and Path(image).suffix.lower() in (".png", ".jpg", ".jpeg"),
                    f"Unmapped research figure: {path}")
            if path in bindings:
                require(inventory[image] == bindings[path].published, f"{path}: published figure changed")
            linked[key] = image
        else:
            linked[key] = rebind_research(item, bindings, inventory)
    return linked


def rebind_structure_features(features, job, writer_indexes, inventory):
    require(set(features["targets"]) == set(TARGETS), "Unexpected structure feature target set")
    for target, item in features["targets"].items():
        context = load_object(source_file(job, f"targets/{target}/{CONTEXT}"))
        steps = context["selected_route"]["steps"]
        require(len(item["steps"]) == len(steps), f"{target}: structure feature step count mismatch")
        for feature, step in zip(item["steps"], steps):
            expected = [("reactants", value) for value in step["reactants"]] + [("product", step["product"])]
            actual = [(row["role"], row["smiles"]) for row in feature["structures"]]
            require(feature["step_id"] == f"{target}:{step['step_id']}" and actual == expected,
                    f"{target}: structure feature reaction differs from the portable context")
        source = writer_indexes[target]
        item["original_source"] = {"path": item["source"], "sha256": item["source_sha256"]}
        item["source"] = source
        item["source_sha256"] = inventory[source]["sha256"]
    return features


def attach_research(job, assets):
    snapshot = Snapshot(job)
    for path, raw in assets.items():
        snapshot.write(f"research/{path}", raw)
    manifest_path = source_file(job, MANIFEST)
    manifest = load_object(manifest_path)
    require(not manifest["files"].keys() & snapshot.files.keys(), "Research overwrites a core job input")
    manifest["files"].update(snapshot.files)
    manifest["research_references"] = sorted(path for path in snapshot.files if path.endswith(".md"))
    manifest_path.write_bytes(json_bytes(manifest))


def write_facts(job, staging):
    indexes = {}
    for target in TARGETS:
        child = staging / target
        path = f"report-facts/{target}.json"
        data = json_bytes(build_facts(child))
        indexes[target] = path
        job.write(path, data)
    return indexes


def write_research_sections(snapshot, research, *, section_format="compact"):
    require(section_format in ("compact", "pretty"), "Unknown research section format")
    sections = []
    for key, value in sorted(research.items()):
        require(re.fullmatch(r"[a-z][a-z0-9_]*", key), f"Invalid research section key: {key!r}")
        section_value = {key: value}
        if key == "chemical_reference" and len(json_bytes(section_value)) > CHEMICAL_REFERENCE_SPLIT_BYTES:
            require(isinstance(value, dict), "chemical_reference must be an object")
            pieces = {}
            for group, records in sorted(value.items()):
                require(re.fullmatch(r"[a-z][a-z0-9_]*", group),
                        f"Invalid chemical reference group: {group!r}")
                pieces[f"{key}/{group}"] = {key: {group: records}}
        else:
            pieces = {key: section_value}
        for name, piece in pieces.items():
            section = f"{RESEARCH_SECTIONS}/{name}.json"
            snapshot.write(section, section_bytes(name, piece, section_format=section_format))
            sections.append(section)
    return sections


def required_model_results(job, writer_indexes, inventory):
    """Project current rank-one records with root-relative, unrenumbered citations."""
    rows = []
    for target, path in writer_indexes.items():
        facts = load_object(source_file(job, path))
        labels = {step["step_id"]: f"{target[0].upper()}{step['forward_order']}" for step in facts["steps"]}
        for step in facts["steps"]:
            parrot = step["parrot"]["top_three"][0]
            askcos = step["askcos"]["top_three"][0]["report_display"]
            require(parrot["rank"] == askcos["rank"] == 1, "Expected rank-one candidates")
            sources = {}
            for model in ("parrot", "askcos"):
                source = f"targets/{target}/{safe_relative(step[model]['source'])}"
                require(source in inventory, f"Missing candidate source: {source}")
                sources[model] = {"path": source, **inventory[source]}
            rows.append({"target": target, "step_id": step["step_id"],
                         "report_step": f"{target[0].upper()}{step['forward_order']}",
                         "depends_on": [labels[dependency] for dependency in step["depends_on"]],
                         "parrot": {**parrot, "source": sources["parrot"]},
                         "askcos": {**askcos, "source": sources["askcos"]}})
            row = rows[-1]
            def literal(value):
                if value is None or value == "":
                    return "null"
                require(isinstance(value, str) and not any(c in value for c in "`\r\n"),
                        "Condition token cannot be represented as a single inline literal")
                return f"`{value}`"
            row["table_cells"] = {
                "parrot": [row["report_step"], str(parrot["beam_score"]),
                           "; ".join(f"{key}: {literal(parrot.get(key))}" for key in ("solvent1", "solvent2")),
                           "; ".join(f"{key}: {literal(parrot.get(key))}" for key in ("catalyst1", "reagent1", "reagent2")),
                           f"CSV line {parrot['source_csv_line']}"],
                "askcos": [row["report_step"], f"{askcos['score']:.6f}",
                           "; ".join(literal(value) for value in askcos["component_smiles"]),
                           f"{askcos['temperature_c']:.2f} / {askcos['temperature_k']:.2f}",
                           askcos["source_locator"]],
            }
    require(len({row["report_step"] for row in rows}) == len(rows), "Duplicate report step labels")
    return {"table_contract": "rank-one-five-column-v1",
            "layout_contract": "condition-tables-only-v1",
            "capability_score_limit": "점수로 모델 간 순위나 반응 성공 확률을 판단할 수 없다.",
            "scope": "Current target-local rank-one records; preserve source paths and locators exactly.",
            "csv_line_convention": "One-based physical file line including header; not a returned page offset.",
            "json_pointer_convention": "Each target has its own zero-based array. Do not renumber across targets.",
            "rows": rows}


def project_current_yield(job, writer_indexes, inventory, route_rows, yield_input, yield_layers):
    percentages = yield_input["current_generic_percent"]
    scopes = yield_input["execution_scope"]["targets"]
    require(percentages.keys() == {row["report_step"] for row in route_rows}, "Current yield percentages do not match the selected steps")
    by_step = {}
    for target, path in writer_indexes.items():
        facts = json.loads(checked_read(job, path, inventory[path]))
        yield_runs = [(i, run) for i, run in enumerate(facts["runs"]) if run["run_id"] == "yield"]
        require(len(yield_runs) == 1, f"{target}: expected one current yield evidence run")
        run_index, run = yield_runs[0]
        execution = scopes[target]["yield_execution_status"]
        require(execution == facts["run_statuses"]["yield"], f"{target}: current yield execution status mismatch")
        require(run["status"] == yield_layers["yield_evidence"], f"{target}: current yield evidence status mismatch")
        for index, step in enumerate(facts["steps"]):
            key = (target, step["step_id"])
            require(step["step_id"].startswith(f"{target}:") and key not in by_step,
                    f"{target}: expected a unique qualified yield step")
            prediction = step["yield"]
            prediction_path = f"targets/{target}/{safe_relative(prediction['source'])}"
            require(prediction["source"] == run["source"] and inventory[prediction_path]["sha256"] == run["sha256"],
                    f"{target}: current yield prediction source mismatch")
            by_step[key] = (prediction, {
                "target": target, "step_id": step["step_id"], "yield_execution_status": execution,
                "yield_evidence": run["status"], "applicability": prediction["applicability"],
                "validated_yield_percent": prediction["validated_yield_percent"],
                "sources": {
                    "writer_facts": {"path": path, **inventory[path], "locators": [
                        "/run_statuses/yield", f"/runs/{run_index}/status", f"/steps/{index}/yield",
                    ]},
                    "raw_prediction": {"path": prediction_path, **inventory[prediction_path],
                                       "locator": prediction["source_locator"]},
                },
            })
    require(by_step.keys() == {(row["target"], row["step_id"]) for row in route_rows},
            "Current yield rows do not match the selected target and step IDs")
    records = []
    for row in route_rows:
        step = row["report_step"]
        prediction, record = by_step[row["target"], row["step_id"]]
        percent = percentages[step]
        require(yield_percent_display(percent) == yield_percent_display(prediction["diagnostic"]["unclipped_model_percent"]),
                f"{step}: current yield percentage does not match its diagnostic")
        records.append({**record, "report_step": step, "current_generic_percent": percent})
    yield_input["current_yield_rows"] = records
    yield_input["current_yield_display"] = current_yield_display(records)


def projected_display(name, cells_with_sources):
    schema, heading, headers, ids = ENRICHED_DISPLAYS[name]
    if name in ENRICHED_PROSE_PERIOD_POLICIES:
        schema, _ = ENRICHED_PROSE_PERIOD_POLICIES[name]
    return {"schema": schema, "heading": heading, "headers": list(headers),
            "rows": [{"id": key, "table_cells": cells, "sources": sources}
                     for key, (cells, sources) in zip(ids, cells_with_sources, strict=True)]}


def current_yield_scope(job, inventory, records):
    """Join the inputs actually scored in the target-local completion records."""
    inputs, protocols, predictions = [], [], []
    outside, unknown = [], []
    for target in dict.fromkeys(record["target"] for record in records):
        prefix = f"targets/{target}/"
        snapshot = Snapshot(job / prefix)
        snapshot.files = {path.removeprefix(prefix): pin for path, pin in inventory.items()
                          if path.startswith(prefix)}
        base = "context/raw/yield/"
        paths = {name: base + name + ".json" for name in ("input", "protocol", "manifest", "raw-predictions")}
        loaded = {name: json.loads(checked_read(snapshot.root, path, snapshot.files[path]))
                  for name, path in paths.items()}
        completion, protocol = loaded["manifest"], loaded["protocol"]
        require(isinstance(completed := completion.get("artifacts"), dict)
                and all(completed.get(name + ".json") == snapshot.files[paths[name]]
                        for name in ("protocol", "raw-predictions")),
                f"{target}: Yield scope completion fingerprints do not match")
        submitted = yield_submitted_inputs(snapshot, {"source": "raw/yield/input.json"},
                                           completed, protocol, paths["protocol"])
        scenario = protocol["scenario"]
        description = scenario.get("description")
        require(scenario["id"] == "route-reactants-and-products-only" and isinstance(description, str)
                and "No canonicalization or added conditions" in description
                and "Experimental conditions and scale are unknown." in description,
                f"{target}: Yield protocol does not declare the saved scoring scope")

        def reference(name, locators):
            path = paths[name]
            return {"path": prefix + path, **snapshot.files[path], "locator": ", ".join(locators)}

        input_locators, protocol_locators, raw_locators = [], ["/input", "/scenario"], []
        raw_rows = loaded["raw-predictions"]
        target_records = [record for record in records if record["target"] == target]
        require(all(completion.get("status") == record["yield_execution_status"] for record in target_records),
                f"{target}: Yield scope completion status does not match")
        for record in target_records:
            step, status = record["step_id"].removeprefix(f"{target}:"), record["report_step"]
            loc = record["sources"]["raw_prediction"]["locator"]
            require(re.fullmatch(r"#/(0|[1-9][0-9]*)", loc) is not None and int(loc[2:]) < len(raw_rows),
                    f"{status}: invalid current Yield scope locator")
            raw = raw_rows[int(loc[2:])]
            entry = submitted.get((target, step))
            require(entry is not None and (raw["target"], raw["step_id"]) == (target, step)
                    and raw["reaction_smiles"] == entry["reaction_smiles"] and raw["scenario_id"] == entry["scenario_id"]
                    and len(raw["reaction_smiles"].split(">>")) == 2 and all(raw["reaction_smiles"].split(">>")),
                    f"{status}: Yield submitted input does not match the current raw result")
            diag = raw["diagnostic"]
            percent, flag = diag.get("unclipped_model_percent"), diag.get("outside_0_to_100")
            if flag is None:
                unknown.append(status)
            else:
                require(type(flag) is bool and type(percent) in (int, float)
                        and flag == (not 0 <= percent <= 100), f"{status}: invalid recorded Yield range flag")
                if flag:
                    outside.append(status)
            input_locators.append(entry["source"]["locator"])
            protocol_locators.append(entry["protocol_source"]["locator"])
            raw_locators.append(loc)
        inputs.append(reference("input", input_locators))
        protocols.extend((reference("protocol", protocol_locators), reference("manifest", ["/artifacts"])))
        predictions.append(reference("raw-predictions", raw_locators))

    range_text = ", ".join(outside) if outside else "없음"
    if unknown:
        range_text += f" (범위 상태 미기록: {', '.join(unknown)})"
    return projected_display("current_yield_scope", [
        (["실제 입력", "반응물과 생성물을 모두 포함한 반응 SMILES."], inputs),
        (["입력 순서·실험 정보", "제출된 성분 순서 그대로 채점. 실험 조건과 규모는 미기록. 순서 교환 대조는 별도 실행."],
         protocols),
        (["백분율 범위", "무차원 정규화 출력과 별개로, 절단하지 않은 환산 백분율에만 0–100% 범위를 적용. "
          f"기록된 범위 이탈: {range_text}."], predictions),
    ])


def course_and_control_displays(job, research, inventory, section_format):
    def section_source(section, **locators):
        payload = section_bytes(section, {section: research[section]}, section_format=section_format)
        path = f"{RESEARCH_SECTIONS}/{section}.json"
        pin = fingerprint(payload)
        return [[{"path": path, **pin, "locator": ", ".join(f"/{section}/{item}" for item in pointers)}]
                for pointers in locators.values()]

    chemical = research["chemical_interpretation"]
    steps = ENRICHED_DISPLAYS["course_sources"][3]
    roles = [chemical[step]["course_explanation"].get("experimental_roles") for step in steps]
    include_roles = all(isinstance(role, str) and role.strip() and role.splitlines() == [role] and "|" not in role
                        for role in roles)
    fields = COURSE_SOURCE_FIELDS if include_roles else COURSE_SOURCE_FIELDS[:2]
    course_rows = []
    for step, role in zip(steps, roles, strict=True):
        explanation = chemical[step]["course_explanation"]
        urls = explanation["primary_urls"]
        labels = ("Sousa 그림 II.11 (제안 도식)", "Knesl (별도 실험)") if step == "G2" else ("원문",)
        links = " · ".join(f"[{label}]({url})" for label, url in zip(labels, urls, strict=True))
        [sources] = section_source("chemical_interpretation", course=[
            f"{step}/course_explanation/{field}" for field in fields
        ])
        cells = [step, explanation["evidence_level"], links]
        if include_roles:
            cells.append(role)
        course_rows.append((cells, sources))
    course_display = projected_display("course_sources", course_rows)
    if include_roles:
        course_display["schema"] = COURSE_SOURCES_V2
        course_display["headers"].append(COURSE_ROLE_HEADER)
    research["structure_class_facts"]["course_sources_display"] = course_display

    yield_input = research["yield_input_distinction"]
    yield_input["current_yield_scope_display"] = current_yield_scope(job, inventory, yield_input["current_yield_rows"])
    uspto = research["uspto_public_control"]
    uspto_cells = [
        ["모델", uspto["model_identity"]],
        ["데이터셋·시험 행", uspto["dataset_identity"]],
        ["평가 단위", "저장된 체크포인트를 사용한 시험 행 1건의 추론."],
        ["시험 라벨·예측·차이", f'라벨 {uspto["test_label_percent"]}% · 예측 {uspto["model_output_percent"]}% · '
         f'예측−라벨 {uspto["signed_difference_percentage_points"]} 백분율포인트.'],
        ["해석 범위", "공개 홀드아웃에서 추론과 환산을 확인한 단일 대조. 표적 단계의 정확도는 검증되지 않았다."],
    ]
    require("One saved checkpoint inference" in uspto["evaluation_unit"]
            and "one public held-out control" in uspto["scope"], "Unexpected USPTO control scope")
    uspto_refs = section_source("uspto_public_control", model=("model_identity",), data=("dataset_identity",),
                                unit=("evaluation_unit",), values=("test_label_percent", "model_output_percent",
                                                                  "signed_difference_percentage_points"), scope=("scope",))
    yield_input["uspto_control_display"] = projected_display("uspto_control", zip(uspto_cells, uspto_refs, strict=True))

    drfp = research["drfp_split"]
    split, overlap = drfp["method"]["split"], drfp["observed_overlap_scope"]
    require(overlap["compared_partitions"] == ["training", "holdout"]
            and "One fixed fit on training rows only, no tuning, no holdout refit and no target predictions."
            in drfp["fit_policy"] and "One fixed train/holdout fit" in drfp["evaluation_unit"]
            and drfp["dataset_source_revision"]["path_in_repository"] in drfp["dataset_identity"]
            and drfp["dataset_source_revision"]["repository_commit"] in drfp["dataset_identity"]
            and "related scaffolds or starting materials may cross" in drfp["unverified"],
            "Unexpected DRFP split, fit or dataset scope")
    drfp_cells = [
        ["모델", drfp["model_identity"]],
        ["데이터셋", drfp["dataset_identity"]],
        ["분할·그룹화", f'{split["method"]} · n_splits={split["n_splits"]} · test_size={split["test_size"]} · '
         f'random_state={split["random_state"]}. {drfp["method"]["group_key"]}'],
        ["평가 단위·적합 정책", "생성물 연결성 단위 그룹 홀드아웃 1회. 원본 CSV의 훈련 행으로만 고정 적합 1회. "
         "튜닝·홀드아웃 재적합·표적 예측 없음."],
        ["훈련·홀드아웃 수", f'훈련 {drfp["train_rows"]}행 · 홀드아웃 {drfp["holdout_rows"]}행 '
         f'({drfp["holdout_product_groups"]}개 생성물 그룹).'],
        ["오차·기준선", f'MAE {drfp["mae_percentage_points"]} 백분율포인트 · 훈련 평균 기준선 MAE '
         f'{drfp["mean_baseline_mae_percentage_points"]} 백분율포인트 · R² {drfp["r_squared"]}.'],
        ["중복 비교 범위", f'훈련·홀드아웃 간 생성물 그룹 중복 {overlap["canonical_product_group_overlap"]} · '
         f'훈련·홀드아웃 간 정확한 반응 중복 {overlap["exact_reaction_overlap"]}.'],
        ["해석 범위", "유사 골격이나 출발 물질은 분할을 가로지를 수 있다. 표적 약물의 정확도는 검증되지 않았다."],
    ]
    drfp_refs = section_source("drfp_split", model=("model_identity",), data=("dataset_identity", "dataset_source_revision"),
                               split=("method/split", "method/group_key"), fit=("evaluation_unit", "fit_policy"),
                               counts=("train_rows", "holdout_rows", "holdout_product_groups"),
                               metrics=("mae_percentage_points", "mean_baseline_mae_percentage_points", "r_squared"),
                               overlap=("observed_overlap_scope",), scope=("unverified", "fit_policy"))
    yield_input["drfp_control_display"] = projected_display("drfp_control", zip(drfp_cells, drfp_refs, strict=True))


def project_harness_coverage(comparison):
    labels = {
        "api_epi_estimates_with_units": "EPI 추정값과 단위",
        "auxiliary_method_attribution": "보조 분석 도구 귀속",
        "current_exploratory_yield_values": "현재 탐색 수율",
        "declared_image_paths": "선언된 이미지 경로",
        "depicted_bond_changes": "묘사된 결합 변화",
        "literature_step_source_assignments": "문헌 단계 출처 할당",
        "original_reversed_order_probe_pairs": "원순서·역순서 쌍",
        "required_rank1_condition_content": "필수 1순위 조건",
        "required_rank1_condition_content_with_current_local_locator": "필수 1순위 조건과 출처 위치",
        "target_topology_records": "표적 경로 연결",
    }
    require(isinstance(comparison, dict), "Expected a harness comparison object")
    coverage = comparison.get("coverage")
    require(isinstance(coverage, dict) and coverage, "Expected declared harness coverage metrics")
    rows = []
    for metric, counts in sorted(coverage.items()):
        require(isinstance(counts, dict) and all(type(counts.get(key)) is int for key in ("openCode", "pi", "total")),
                f"Invalid harness coverage counts: {metric}")
        total = counts["total"]
        require(all(0 <= counts[key] <= total for key in ("openCode", "pi")), f"Invalid harness denominator: {metric}")
        rows.append({"metric": metric, "table_cells": [labels.get(metric, metric.replace("_", " ")),
                     f"{counts['openCode']} / {total}", f"{counts['pi']} / {total}"]})
    comparison["table_contract"] = "harness-comparison-three-column-v1"
    comparison["coverage_rows"] = rows


def representative_selectivity_case(selectivity, sources):
    """Bind the proposed measurement gap to its single recorded observation."""
    try:
        scope = selectivity["check_scope"]
        gap = scope["measurement_gap"]
        record, step = gap["source_record"], scope["report_step"]
        observations = selectivity["observations"]
        if (not all(isinstance(value, str) and value.strip() for value in (record, step))
                or not isinstance(observations, list)):
            return None
        matches = [row for row in observations if isinstance(row, dict) and row.get("source_record") == record]
        if len(matches) != 1:
            return None
        observation = matches[0]
        competing, target = scope["competing_product"], scope["target_product"]
        observed_refs, gap_refs = observation["references"], gap["references"]
        product_ref = scope["product_identity_reference"]
        if (observation.get("report_step") != step
                or observation.get("evidence_kind") != "reported_qualitative_assignment"
                or observation.get("quantitative_product_ratio_reported") is not False
                or gap.get("measurement") != "quantitative_product_ratio"
                or gap.get("status") != "not_reported_for_representative_experiment"
                or gap.get("numerator_product") != competing["source_label"]
                or gap.get("denominator_product") != target["source_label"]
                or competing["source_label"] == target["source_label"]
                or not all(isinstance(refs, list) and refs for refs in (observed_refs, gap_refs))):
            return None
        for ref in [*observed_refs, *gap_refs, product_ref]:
            if (ref["source_id"] not in sources or not isinstance(ref["locator"], str)
                    or not ref["locator"].strip()):
                return None
        if not all(isinstance(observation[key], str) and observation[key].strip()
                   for key in ("method", "assigned_major_product")):
            return None
        return {
            "report_step": step,
            "source_record": record,
            "observed_measurement": {key: observation[key] for key in (
                "method", "evidence_kind", "assigned_major_product", "references",
            )},
            "measurement_gap": {key: gap[key] for key in ("measurement", "status", "references")},
            "product_pair": {
                "numerator_product": competing,
                "denominator_product": target,
                "reference": product_ref,
            },
        }
    except (KeyError, TypeError, AttributeError):
        return None


def project_selectivity_assessment(selectivity, sources):
    representative = representative_selectivity_case(selectivity, sources)
    if representative is None:
        return
    selectivity["representative_case"] = representative
    proposal = selectivity.get("proposed_check")
    gap = representative["measurement_gap"]
    pair = representative["product_pair"]
    if (isinstance(proposal, dict)
            and proposal.get("status") == "future_proposal"
            and proposal.get("source_record") == representative["source_record"]
            and proposal.get("measurement") == gap["measurement"]
            and proposal.get("numerator_product") == pair["numerator_product"]["source_label"]
            and proposal.get("denominator_product") == pair["denominator_product"]["source_label"]
            and isinstance(references := proposal.get("evidence_references"), list)
            and all(ref in references for ref in [pair["reference"], *gap["references"]])):
        # The other experiments remain in the literature crosswalk and its bound sources.
        selectivity["check_scope"].pop("separate_measurements", None)


def auxiliary_method_display(methods, renderer=None, *, optimizer=None, probe_ids=()):
    """Make optional presentation rows from the already bound method records."""
    rows = []

    def add(row_id, role, item, *method_fields, locators=None):
        if not item or not all(isinstance(item.get(key), str) and item[key].strip()
                               for key in ("tool", "version", *method_fields)):
            return
        binding = item["source"]
        if locators:
            binding = {**binding, "locators": locators}
        rows.append({
            "id": row_id,
            "table_cells": [role, f"{item['tool']} {item['version']}", "; ".join(item[key] for key in method_fields)],
            "sources": [binding, *([item["method_source"]] if "method_source" in item else [])],
        })

    mopac = methods.get("mopac", {})
    add("mopac", "페놀 중간체 pKa 계산", mopac, "hamiltonian", "solvent_model",
        locators=["/method/version", "/pka/hamiltonian", "/pka/solvent_model"])
    if preparation := mopac.get("preparation"):
        locators = preparation["source"]["locators"]
        display_preparation = {
            **preparation, "method": f"{preparation['method']}; selected conformer {preparation['selected_conformer']}",
        }
        add("mopac_preparation", "MOPAC 입력 배좌 준비", display_preparation, "method",
            locators=[locators[0], "/selected_conformer", locators[-1]])
    add("epi", "물성 추정", methods.get("epi"), "module")
    geometry = methods.get("rdkit_geometry")
    geometry_locators = None
    if geometry and optimizer:
        geometry = {**geometry, "method": f"{optimizer['embedding']}; {optimizer['force_field']}"}
    if geometry and probe_ids:
        ids = ", ".join(map(str, probe_ids))
        geometry = {**geometry, "method": (
            f"{geometry['method']}; 독립 거리 프로브 계산: 배좌 {len(probe_ids)}개 (ID {ids})"
        )}
        geometry_locators = [*geometry["source"]["locators"], "/records"]
    add("rdkit_geometry", "접근 기하 좌표 준비", geometry, "method", locators=geometry_locators)
    if renderer:
        label, method, binding = renderer
        rows.append({"id": "renderer", "table_cells": ["배좌 그림 렌더링", label, method], "sources": [binding]})
    if rows:
        return {"schema": "auxiliary-method-table-v1", "headers": ["분석 역할", "도구·버전", "방법"], "rows": rows}
    return None


def required_method_sources(job, research, writer_indexes, inventory, *, targets=None):
    """Project the recorded method and citation fields from declared job files."""
    def source(path, *locators):
        require(path in inventory, f"Method source is absent from the job inventory: {path}")
        return {"path": path, "sha256": inventory[path]["sha256"], "locators": list(locators)}

    def pinned_json(path):
        return json.loads(checked_read(job, path, inventory[path]))

    geometry_path = f"{SHARED_RESEARCH}/geometry/accessibility-probe.json"
    mopac_path = research["sources"]["mopac_raw"]["path"]
    physical_path = f"{SHARED_RESEARCH}/epi/target-physical-facts.json"
    drfp_path = f"{SHARED_RESEARCH}/controls/drfp-versions.json"
    geometry = pinned_json(geometry_path)
    mopac = pinned_json(mopac_path)
    physical = pinned_json(physical_path)["target_physical_properties"]
    drfp = pinned_json(drfp_path)
    rdkit = {"tool": "RDKit", "version": geometry["rdkit_version"],
             "method": geometry["method"], "recorded_raw_method": geometry["method"],
             "source": source(geometry_path, "/rdkit_version", "/method")}
    if (optimizer := research.get("approach_geometry", {}).get("optimizer")) is not None:
        cap = optimizer["max_iterations_per_conformer"]
        require(type(cap) is int and cap > 0 and optimizer["actual_iterations_recorded"] is False,
                "Invalid saved RDKit optimization settings")
        evidence = optimizer["source"]
        rdkit["method"] = (
            f"{optimizer['embedding']} conformer generation, seed {optimizer['seed']}; "
            f"{optimizer['force_field']} optimization, maximum {cap:,} optimization iterations per conformer; "
            f"{optimizer['molecular_form']}. "
            "Actual iteration counts were not recorded."
        )
        rdkit["method_source"] = source(evidence["path"], evidence["locator"])
    methods = {
        "rdkit_geometry": rdkit,
        "mopac": {"tool": "MOPAC", "version": mopac["method"]["version"],
                  **{key: mopac["pka"][key] for key in ("hamiltonian", "solvent_model", "dielectric")},
                  "partial_charge_unit": mopac["partial_charges"]["units"],
                  "source": source(mopac_path, "/method/version", "/pka/hamiltonian", "/pka/solvent_model",
                                   "/pka/dielectric", "/partial_charges/units")},
        "epi": {**{key: physical["method"][key] for key in ("tool", "version", "module")},
                "source": source(physical_path, "/target_physical_properties/method")},
    }

    for method, graph, path, prefix in (
        ("rdkit_geometry", geometry, geometry_path, ""),
        ("mopac", mopac.get("structure", {}), mopac_path, "/structure"),
    ):
        if not isinstance(graph, dict):
            continue
        identifiers = {field: graph[field] for field in ("smiles", "inchikey")
                       if isinstance(graph.get(field), str) and graph[field].strip()}
        if identifiers:
            methods[method]["input_structure"] = {
                **identifiers, "source": source(path, *(f"{prefix}/{field}" for field in identifiers)),
            }

    preparation_path = f"{SHARED_RESEARCH}/mopac/preparation.json"
    if preparation_path in inventory:
        preparation = pinned_json(preparation_path)
        selected = preparation["selected_conformer"]
        matches = [i for i, record in enumerate(preparation["mmff_results"]) if record["id"] == selected]
        require(len(matches) == 1, "Selected MOPAC preparation conformer must identify one MMFF result")
        methods["mopac"]["preparation"] = {
            "tool": "RDKit", "version": preparation["rdkit_version"], "method": "MMFF",
            "embedded": preparation["embedded"], "selected_conformer": selected,
            "source": source(preparation_path, "/rdkit_version", "/embedded", "/selected_conformer",
                             f"/mmff_results/{matches[0]}"),
        }

    rebound_physical_method = research.get("target_physical_properties", {}).get("method", {})
    if "equivalence" in rebound_physical_method:
        methods["epi"]["equivalence"] = rebound_physical_method["equivalence"]

    renderer = None
    geometry_provenance = research.get("structure_class_facts", {}).get("geometry_provenance", {})
    if (binding := geometry_provenance.get("ds_application_source")) is not None:
        path = binding["path"]
        require(path in inventory and binding["sha256"] == inventory[path]["sha256"]
                and binding.get("locator") == "/application", "Renderer application source binding mismatch")
        native = pinned_json(path)
        label = native.get("application")
        operation = native.get("geometry_operation")
        require(isinstance(label, str) and label.strip() and label == geometry_provenance.get("ds_application")
                and isinstance(operation, str) and operation.strip(), "Renderer application or method source mismatch")
        renderer = (label, operation, source(path, "/application", "/geometry_operation"))

    model_runs = {"AiZynthFinder": "route", "Parrot": "conditions", "ASKCOS v2 context recommender": "askcos",
                  "Yield-BERT (rxn_yields checkpoint)": "yield", "DRFP": "drfp"}
    versions = {run_id: [] for run_id in model_runs.values()}
    versions["drfp"].append({"value": drfp["versions"]["drfp"], "source": source(drfp_path, "/versions/drfp")})
    condition_artifacts = []
    for target, path in sorted(writer_indexes.items()):
        runs = pinned_json(path)["runs"]
        by_id = {run["run_id"]: (index, run) for index, run in enumerate(runs)}
        require(len(by_id) == len(runs), f"Duplicate model run records: {target}")
        for run_id in ("route", "conditions", "askcos", "yield"):
            index, run = by_id[run_id]
            versions[run_id].append({"target": target, "value": run["model_version"],
                                     "source": source(path, f"/runs/{index}/model_version")})
            if run_id in ("conditions", "askcos"):
                raw_path = f"targets/{target}/{safe_relative(run['source'])}"
                require(raw_path in inventory and inventory[raw_path]["sha256"] == run["sha256"],
                        f"Condition run source fingerprint mismatch: {raw_path}")
                condition_artifacts.append({"target": target, "model": run["model"],
                                            "path": raw_path, "sha256": run["sha256"]})

    repositories = research["chemical_reference"]["model_repositories"]
    require(len(repositories) == len(model_runs) and {row["model"] for row in repositories} == model_runs.keys(),
            "Expected the five declared model repositories")
    models = []
    yield_checkpoint_display = None
    for repo in repositories:
        citations = []
        for citation in repo["sources"]:
            binding = source(citation["path"], citation["locator"])
            require(binding["sha256"] == citation["sha256"], "Repository citation fingerprint mismatch")
            citations.append(binding)
        run_id = model_runs[repo["model"]]
        recorded = versions[run_id]
        require(recorded and all(isinstance(item["value"], str) and item["value"].strip() for item in recorded),
                f"Missing recorded version: {repo['model']}")
        model = {"model": repo["model"], "url": repo["url"], "repository_sources": citations,
                 "recorded_versions": recorded}
        if "checkpoint_identity" in repo:
            model["checkpoint_identity"] = repo["checkpoint_identity"]
        checkpoint = model.get("checkpoint_identity")
        if (run_id == "yield" and isinstance(checkpoint, dict)
                and {"checkpoint_directory", "checkpoint_repository_revision"} & checkpoint.keys()):
            directory = safe_relative(checkpoint.get("checkpoint_directory"))
            revision = checkpoint.get("checkpoint_repository_revision")
            require(directory == checkpoint["checkpoint_directory"]
                    and isinstance(revision, str) and re.fullmatch(r"[0-9a-f]{40}", revision),
                    "Invalid declared Yield-BERT checkpoint identity")
            protocols = []
            for entry in recorded:
                target = entry["target"]
                path = f"targets/{target}/context/raw/yield/protocol.json"
                pin = source(path, "/model", "/revision")
                protocol = pinned_json(path)
                require((protocol.get("model"), protocol.get("revision"), entry["value"])
                        == (directory, revision, revision),
                        f"{target}: Yield-BERT checkpoint protocol mismatch")
                protocols.append(pin)
            yield_checkpoint_display = {
                "table_cells": ["Yield-BERT", f"체크포인트 디렉터리 {directory} · 저장소 리비전 {revision}"],
                "sources": protocols,
            }
        models.append(model)

    measured, identities = [], []
    for target in sorted(writer_indexes):
        mp = physical[target]["literature"]["melting_point"]
        measured.append({"target": target, **{key: mp[key] for key in ("primary_url", "primary_locator", "range_c")},
                         **{key: mp[key] for key in ("method", "solid_form", "sample_description", "additional_dsc_peak_c",
                                                    "additional_dsc_conditions", "additional_dsc_locator") if key in mp},
                         "source": source(physical_path, f"/target_physical_properties/{target}/literature/melting_point")})

        entry = (targets or {}).get(target, {})
        context_path, figures_path = entry.get("context"), entry.get("figure_manifest")
        if context_path not in inventory or figures_path not in inventory:
            continue
        submitted = pinned_json(context_path)["target"]
        verified = submitted["validated"]
        figure = pinned_json(figures_path)["target"]
        inchikey = verified["inchi_key"]
        require(figure["inchikey"] == inchikey, f"Target figure structure mismatch: {target}")
        sources = {
            "identity": source(context_path, "/target/name", "/target/validated/canonical_isomeric_smiles",
                               "/target/validated/inchi_key"),
        }
        stereo = "미기록"
        if isinstance(centers := figure.get("chiral_centers"), list):
            stereo = ("; ".join(f"원자 인덱스 {index}: {label}" for index, label in centers)
                      if centers else "기록된 원자 입체중심 없음")
            sources["stereochemistry"] = source(figures_path, "/target/inchikey", "/target/chiral_centers")
        form = "미기록"
        declared_form = physical[target].get("estimated_structure_form")
        if physical[target].get("inchikey") == inchikey and isinstance(declared_form, str) and declared_form.strip():
            form = declared_form
            location = f"/target_physical_properties/{target}"
            sources["form"] = source(physical_path, f"{location}/inchikey", f"{location}/estimated_structure_form")
        identities.append({
            "target": target, "table_cells": [submitted["name"], f"`{verified['canonical_isomeric_smiles']}`",
                                             inchikey, stereo, form],
            "sources": sources,
        })

    result = {"schema_version": 1, "methods": methods, "models": models,
              "condition_artifacts": condition_artifacts, "measured_melting_points": measured}
    if yield_checkpoint_display is not None:
        result["yield_checkpoint_display"] = yield_checkpoint_display
    probe_ids = ()
    if (probe := research.get("approach_geometry", {}).get("independent_distance_probe")) is not None:
        probe_ids = [record["conformer"] for record in geometry["records"]]
        require(probe_ids and all(type(identifier) is int and identifier >= 0 for identifier in probe_ids)
                and len(set(probe_ids)) == len(probe_ids)
                and probe_ids == probe["computed_conformer_ids"]
                and len(probe_ids) == probe["computed_conformer_count"],
                "Independent geometry conformer scope does not match pinned records")
    if display := auxiliary_method_display(methods, renderer, optimizer=optimizer, probe_ids=probe_ids):
        result["auxiliary_method_display"] = display
    if measured:
        result["measured_property_display"] = measured_property_display(measured)
    if identities and len(identities) == len(writer_indexes):
        result["target_identity_display"] = {
            "headers": ["표적", "이성질체 SMILES", "InChIKey", "기록된 입체화학", "입력 구조 형태"],
            "rows": identities,
        }
    return result


def literature_table_bytes(records):
    lines = [
        "| 단계 | 원문·위치 | 기질 관계 | 조건 | 결과·측정 범위 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in records:
        cells = [row["step"], row["source_cell_display"], "", row.get("conditions_cell_display", ""),
                 literature_outcome_cell(row) or ""]
        require(all("\r" not in cell and "\n" not in cell for cell in cells),
                "Literature table cells must fit on one source line")
        lines.append("| " + " | ".join(cells) + " |")
    return ("\n".join(lines) + "\n").encode("utf-8")


def course_drafting_aid(chemical, steps, *, section_format):
    rows = []
    for step in steps:
        label = step["report_step"]
        if (explanation := chemical.get(label, {}).get("course_explanation")) is not None:
            rows.append({"step": label, "locator": f"/chemical_interpretation/{label}/course_explanation",
                         "evidence": explanation})
    if not rows:
        return None
    path = f"{RESEARCH_SECTIONS}/chemical_interpretation.json"
    payload = section_bytes("chemical_interpretation", {"chemical_interpretation": chemical},
                            section_format=section_format)
    return {"source": {"path": path, **fingerprint(payload)}, "rows": rows}


def task_source_citation(source):
    return f"`{source['path']}` (SHA-256 `{source['sha256']}`; {source['bytes']} bytes)"


def task_course_outline(aid, *, roles_in_table):
    lines = ["", "**Course evidence in route order**", f"Source: {task_source_citation(aid['source'])}.",
             "Explain the declared movements, formal charges and limits in route prose. "
             "Retain each evidence level and primary source."]
    fields = [("evidence_level", "Evidence level"), ("electron_pair_movement", "Electron-pair movement"),
              ("formal_charge_scope", "Formal charge"), ("limitations", "Limits")]
    if roles_in_table:
        lines.append("Give experimental roles only in the declared course sources table.")
    else:
        fields.append(("experimental_roles", "Experimental roles"))
    for row in aid["rows"]:
        evidence = row["evidence"]
        lines.append(f"- **{row['step']}** — `{row['locator']}`")
        for field, label in fields:
            if value := evidence.get(field):
                lines.append(f"  - {label}: {value}")
        for url in evidence.get("primary_urls", ()):
            lines.append(f"  - Primary source: {url}")
    return "\n".join(lines) + "\n\n"


def task_scope_note(scope, files, row_id, title):
    for index, row in enumerate(scope.get("rows", ())):
        if row["id"] == row_id:
            path = f"{RESEARCH_SECTIONS}/interpretation_scope.json"
            source = task_source_citation({"path": path, **files[path]})
            _, finding, limit = row["table_cells"]
            return (f"**{title}** — {source}, `/interpretation_scope/rows/{index}`\n"
                    f"- {finding}\n- {limit}\n\n")
    return ""


def figure_captions(job, targets, inventory, research, *, section_format):
    """Bind neutral caption wording to the records that identify the displayed images."""
    def source(path, *locators):
        return {"path": path, **inventory[path], "locators": list(locators)}

    def read(path):
        return json.loads(checked_read(job, path, inventory[path]))

    def sibling(path, relative):
        return (Path(path).parent / safe_relative(relative)).as_posix()

    def pointer_key(key):
        return key.replace("~", "~0").replace("/", "~1")

    def core_caption(manifest_path, figures, record, locators, subject, *sources):
        relative = record["image"]
        image = sibling(manifest_path, relative)
        require(figures["outputs"][relative] == inventory[image]["sha256"], f"Caption image mismatch: {image}")
        return {"image": image, "alt": subject, "caption": f"{subject}. 출처: {manifest_path}.",
                "sources": [source(manifest_path, *locators, f"/outputs/{pointer_key(relative)}"), *sources]}

    route = research["route_dependencies"]
    target_rows, step_rows = [], []
    for target, entry in targets.items():
        context_path, manifest_path = entry["context"], entry["figure_manifest"]
        identity, figures = read(context_path)["target"], read(manifest_path)
        require(identity["name"] == target and identity["validated"]["inchi_key"] == figures["target"]["inchikey"],
                f"Caption target identity mismatch: {target}")
        target_rows.append(core_caption(
            manifest_path, figures, figures["target"], ("/target/image", "/target/inchikey"),
            f"{TARGET_LABELS[identity['name']]} 표적 구조",
            source(context_path, "/target/name", "/target/validated/inchi_key"),
        ))
        labels = {row["step_id"]: row["report_step"] for row in route["steps"] if row["target"] == target}
        for index, record in enumerate(figures["steps"]):
            step_id = f"{target}:{record['step_id']}"
            require(step_id in labels, f"Caption step identity mismatch: {step_id}")
            prefix = f"/steps/{index}"
            step_rows.append(core_caption(manifest_path, figures, record, (f"{prefix}/image", f"{prefix}/step_id"),
                                          f"{labels[step_id]} 반응"))

    rows = target_rows + step_rows
    supplemental = research.get("additional_analysis_figures", [])
    section_path = f"{RESEARCH_SECTIONS}/additional_analysis_figures.json"
    section_pin = fingerprint(section_bytes("additional_analysis_figures", {"additional_analysis_figures": supplemental},
                                            section_format=section_format))
    for index, record in enumerate(supplemental):
        binding = research["sources"][record["source"]]
        path = binding["path"]
        native = read(path)
        image = record["image"]
        basename = Path(image).name
        image_pin = native["images"][basename]
        require(sibling(path, basename) == image
                and {key: image_pin[key] for key in ("bytes", "sha256")} == inventory[image]
                and native["source_sha256"] == inventory[sibling(path, native["source"])]["sha256"],
                f"Caption native export mismatch: {image}")
        subject = f"{record['step']} 기하 그림 ({record['display']}, 배좌 {record['shared_conformer_id']})"
        prefix = f"/additional_analysis_figures/{index}"
        rows.append({"image": image, "alt": subject, "caption": f"{subject}. 출처: {path}.", "sources": [
            source(path, f"/images/{pointer_key(basename)}/sha256", "/source", "/source_sha256"),
            {"path": section_path, **section_pin, "locators": [f"{prefix}/{key}" for key in
             ("image", "step", "display", "shared_conformer_id")]},
        ]})
    return rows


def finish_combined(job, staging, research, features, bindings, *, section_format):
    root = Snapshot(job)
    manifest_path = source_file(job, MANIFEST)
    manifest = load_object(manifest_path)
    inventory = manifest["files"]
    writer_indexes = write_facts(root, staging)
    inventory.update(root.files)
    research = rebind_research(research, bindings, inventory)
    # Keep the source descriptor in the pack, but do not repeat a redundant
    # electrophile-only count in the writer index alongside aromatic targets.
    for record in research.get("structure_class_facts", {}).get("structure_classes", []):
        if record.get("step") == "G2" and record.get("smiles") == "ClCCCN1CCOCC1":
            record.pop("carbon_carbon_double_bond_count", None)
        if record.get("step") == "L2" and record.get("product_smiles") == "Fc1cc(Br)ccc1N1CCOCC1":
            # The route evidence already scopes these positions to the L2 intermediate.
            record.pop("product_positions", None)
    supplementary = research.get("supplementary_assessment", {})
    assessment = supplementary.get("criteria", {})
    if assessment_closing_labels(supplementary) is not None:
        supplementary["closing_layout_contract"] = ASSESSMENT_CLOSING_CONTRACT
    if "selectivity" in assessment:
        project_selectivity_assessment(assessment["selectivity"], supplementary.get("sources", {}))
    if "purification_burden" in assessment:
        assessment["purification_burden"]["evidence_selection"] = "representative_not_exhaustive"
    if "model_applicability" in assessment:
        application = assessment["model_applicability"]
        # The full model outputs remain in their required result/method sections.
        # The closing assessment uses one applicability case rather than merging
        # the different condition models' output capabilities.
        if "Yield_BERT" in application.get("actual_outputs", {}):
            application["actual_outputs"] = {"Yield_BERT": application["actual_outputs"]["Yield_BERT"]}
            application["evidence_selection"] = "single_representative_applicability_case"
    require("required_model_results" not in research, "Duplicate required model result projection")
    research["required_model_results"] = required_model_results(job, writer_indexes, inventory)
    yield_input = research.get("yield_input_distinction", {})
    if "current_generic_percent" in yield_input and "yield_status_layers" in research:
        project_current_yield(job, writer_indexes, inventory, research["required_model_results"]["rows"],
                              yield_input, research["yield_status_layers"])
    if (display := order_probe_display(yield_input)) is not None:
        require({row[0] for row in display["rows"]} == {row["report_step"] for row in research["required_model_results"]["rows"]},
                "Yield order-probe percentages do not match the selected steps")
        yield_input["order_probe_display"] = display
    require("required_method_sources" not in research, "Duplicate required method and source projection")
    research["required_method_sources"] = required_method_sources(
        job, research, writer_indexes, inventory, targets=manifest.get("targets")
    )
    research["route_dependencies"] = {
        "meaning": "Each step requires the listed predecessor products. An empty list means no preceding route step. Listing order is not a linear reaction sequence.",
        "steps": [{key: row[key] for key in ("target", "step_id", "report_step", "depends_on")}
                  for row in research["required_model_results"]["rows"]],
        "sources": [{"path": path, **inventory[path], "locator": "/steps"}
                    for path in writer_indexes.values()],
    }
    if "physical_control" in research:
        control = research["physical_control"]
        control["comparison_display"] = physical_control_display(control)
    physical = research.get("target_physical_properties")
    if physical is not None:
        has_relationship = any(
            "mp_dsc_source_relationship" in physical.get(target, {}).get("literature", {}).get("melting_point", {})
            for target in writer_indexes
        )
        contract = TARGET_EPI_RELATIONSHIP_CONTRACT if has_relationship else TARGET_EPI_CONTRACT
        display = target_epi_display(physical, contract=contract, root=job, inventory=inventory)
        require(display is not None or not has_relationship, "Expected the declared MP/DSC verification statement")
        if has_relationship and target_epi_gap_cause_statement(physical, display["rows"]) is not None:
            display = target_epi_display(physical, contract=TARGET_EPI_CAUSE_CONTRACT, root=job, inventory=inventory)
            if target_epi_prediction_form_statement(physical, display["rows"], job, inventory) is not None:
                display = target_epi_display(physical, contract=TARGET_EPI_PREDICTION_FORM_CONTRACT,
                                             root=job, inventory=inventory)
        if display is not None:
            physical["estimates_display"] = display
    if "harness_comparison" in research:
        project_harness_coverage(research["harness_comparison"])
    literature = research.get("literature_crosswalk", [])
    for record in literature:
        link = f"[원문]({record['url']})"
        locator = record["locator"]
        record["source_cell"] = f"{link} {locator}"
        record["display_cell_contract"] = LITERATURE_DISPLAY_CONTRACT
        record["locator_display"] = LITERATURE_LOCATOR_DISPLAY.get(locator, locator)
        record["source_cell_display"] = f"{link} {record['locator_display']}"
        conditions = None
        if "conditions" in record:
            values = [record[key] for key in ("reaction_solvent", "conditions") if key in record]
            require(all(isinstance(value, str) and value.strip() for value in values),
                    "Expected declared literature condition text")
            record["conditions_cell_contract"] = "literal-conditions-v1"
            conditions = "; ".join(" ".join(value.split()).replace("|", r"\|") for value in values)
            record["conditions_cell"] = conditions
            record["conditions_cell_display"] = LITERATURE_CONDITIONS_DISPLAY.get(conditions, conditions)
        literature_display_values(record, conditions)
    candidate_precedent_rows(research.get("chemical_interpretation", {}), literature, research["required_model_results"])
    chemical = research.get("chemical_interpretation", {})
    if all(chemical.get(step, {}).get("course_explanation") is not None
           for step in ENRICHED_DISPLAYS["course_sources"][3]):
        require(selectivity_ratio_labels(supplementary) is not None, "Expected a bound enriched selectivity proposal")
        course_and_control_displays(job, research, inventory, section_format)
    route = research["route_dependencies"]
    if aid := course_drafting_aid(chemical, route["steps"], section_format=section_format):
        route["course_drafting_aid"] = aid
    route["figure_captions"] = figure_captions(job, manifest["targets"], inventory, research,
                                               section_format=section_format)
    if literature:
        root.write(LITERATURE_TABLE_SOURCE, literature_table_bytes(literature))
        manifest["literature_table_source"] = LITERATURE_TABLE_SOURCE
    root.write(RESEARCH_FACTS, json_bytes(research))
    research_sections = write_research_sections(root, research, section_format=section_format)
    root.write(STRUCTURE_FEATURES, json_bytes(rebind_structure_features(features, job, writer_indexes, inventory)))
    scope = research.get("interpretation_scope", {})
    stock_note = task_scope_note(scope, root.files, "route_stock_scope", "Configured-stock context for the route results")
    harness_note = task_scope_note(scope, root.files, "historical_harness_scope", "Historical harness comparison context")
    task_file = source_file(job, TASK)
    task = task_file.read_bytes()
    require(fingerprint(task) == inventory[TASK], "Combined task fingerprint mismatch")
    # The enriched indexes replace the generic brief's duplicate full-context reads.
    # Original child tasks and contexts remain declared, unchanged evidence.
    task = (
        "# Fresh combined synthesis report\n\n"
        "Use the bundled synthesis-report skill to write one fresh Korean report covering gefitinib and linezolid. "
        "Use the case names 게피티닙 (gefitinib) and 리네졸리드 (linezolid) consistently. "
        "Write only report.md in this root. Do not read earlier reports, reviews or target-local task instructions. "
        "Verify all declared input hashes with the provided verifier before drafting; stop on changed or missing inputs. "
        "The complete PDF, including references, must not exceed 20 pages.\n\n"
        "Cover target selection, the selected forward routes and dependencies, both condition models' rank-one records "
        "for all five steps, current exploratory yields and their unsupported applicability, all independent order-probe "
        "pairs and public controls, literature comparisons, MOPAC, EPI estimates and measured counterparts, "
        "independent geometry versus DS display, historical harness results, the final synthesis assessment "
        "and, as the closing section, the references. "
        "Write the eight section headings first, in order — 표적과 방법, 합성 경로, 조건, 수율과 검증, 문헌, "
        "추가 분석, 종합 평가, 참고문헌 — then fill each one. A report that stops at the assessment is incomplete. "
        "Preserve null validated yields and separate model outputs, literature observations and interpretation. "
        "Stock membership is not experimental feasibility. Reaction count and longest depth are different quantities. "
        "Use short report_step labels in tables; retain source paths and target-local locators. "
        "Use clickable primary sources with example/page references, and caption each required image. "
        "Do not add optional candidate alternatives unless needed for a concrete conclusion. "
        "Correct your own draft after checking it; never change the declared inputs.\n\n"
        f"{stock_note}"
        "## Enriched evidence indexes\n\n"
        "Read `report-facts/structure-features.json` and every research section below before drafting. "
        "The deterministic verifier checks the full manifest and every input fingerprint. "
        "Full target indexes `report-facts/gefitinib.json` and `report-facts/linezolid.json` remain available "
        "for supplementary candidates and provenance, but duplicate reading is not required. "
        "The shared research files are in `targets/gefitinib/research/`. "
        "Use published sources and locators for evidence. Historical original-source fields describe provenance. "
        "Include the seven core figures and the two additional analysis figures listed in the research index. "
        "Present ASKCOS candidates using their `report_display` fields. "
        "Before writing the condition tables, reread `report-facts/research-sections/required_model_results.json`: "
        "it projects all ten required rank-one records with exact root-relative source paths. "
        "Its table_cells are deterministic data transcriptions, not report prose: copy these cells verbatim "
        "to keep chemical strings in inline code. "
        "Use required_model_results to write one capability row per condition model. "
        "Include required_model_results.capability_score_limit in the existing interpretation-limit column. "
        "Distinguish absent output fields, unassigned component roles, and unknown amount units. "
        "Use the candidate's source row for its slots and roles. Match each component's exact token in "
        "`report-facts/research-sections/chemical_reference/condition_components.json` for its identity, "
        "and retain any unresolved identity. "
        "For a declared harness comparison contract, use all table_rows under the header 항목 | OpenCode | Pi "
        "and all coverage_rows.table_cells under 커버리지 항목 | OpenCode | Pi.\n\n"
        f"{harness_note}"
        "Use the declared required_method_sources section for calculation methods, model repository links and recorded versions, "
        "target-local raw condition paths, and the declared measured property citations. "
        "Do not renumber JSON pointers across targets or infer CSV line numbers from read-page offsets.\n"
    ).encode("utf-8")
    if "display_table" in research.get("chemical_interpretation", {}).get("candidate_precedent_comparison", {}):
        task += (
            "In Literature, copy the declared candidate–precedent matrix headers and rows from the "
            "chemical_interpretation section exactly. Keep the primary links and locators in their cells.\n"
        ).encode("utf-8")
    if "target_identity_display" in research["required_method_sources"]:
        task += (
            "Use the headers and rows of required_method_sources.target_identity_display for the target identity table.\n"
        ).encode("utf-8")
    task += (
        "Use route_dependencies.figure_captions for the declared image paths, alt text and neutral captions. "
        "Keep step chemistry in the route prose.\n"
    ).encode("utf-8")
    if aid := route.get("course_drafting_aid"):
        course_display = research.get("structure_class_facts", {}).get("course_sources_display", {})
        task += task_course_outline(aid, roles_in_table=course_display.get("schema") == COURSE_SOURCES_V2).encode("utf-8")
    if "yield_checkpoint_display" in research["required_method_sources"]:
        task += (
            "Use required_method_sources.yield_checkpoint_display for the existing Yield-BERT methods row, "
            "with the exact checkpoint directory and the separately labeled repository revision.\n"
        ).encode("utf-8")
    if "auxiliary_method_display" in research["required_method_sources"]:
        task += (
            "Use the headers and rows of required_method_sources.auxiliary_method_display for a compact auxiliary "
            "methods table. Keep calculation, coordinate preparation, and rendering roles distinct. "
            "When the geometry method cell gives the full independent-probe count and IDs, preserve that scope. "
            "The distance comparison IDs and the conformer used in the two rendered views are separate. "
            "State the recorded tool versions in the table and use the analysis sections for interpretation.\n"
        ).encode("utf-8")
    if "measured_property_display" in research["required_method_sources"]:
        task += (
            "For the measured property table, copy the headers and every row of "
            "required_method_sources.measured_property_display exactly once. Keep MP and DSC in separate rows "
            "and retain each source link and locator.\n"
        ).encode("utf-8")
    if "current_yield_display" in yield_input:
        task += (
            "Copy the headers and rows of yield_input_distinction.current_yield_display for the current yield table. "
            "Explain raw prediction classification separately in prose.\n"
        ).encode("utf-8")
    if "order_probe_display" in yield_input:
        task += (
            "Copy the headers and every row of yield_input_distinction.order_probe_display exactly once in "
            "the separate order-probe table. Keep the original, reversed and current-match columns distinct. "
            "The current-match column compares output values. For actual submitted component order, use the "
            "bound target-local context/raw/yield/input.json, not numerical agreement with a probe scenario.\n"
        ).encode("utf-8")
    if "course_sources_display" in research.get("structure_class_facts", {}):
        label, numerator, denominator, identity = selectivity_ratio_labels(supplementary)
        task += (
            "Copy the heading, headers and rows of structure_class_facts.course_sources_display near the route explanations. "
            "Use the three distinct headings, headers and rows of yield_input_distinction.current_yield_scope_display, "
            "uspto_control_display and drfp_control_display in the yield chapter. These tables carry the evidence facts. "
            "Use prose for interpretation without repeating the tables.\n"
            f"In the existing {label} prospective check cell, identify {numerator}/{denominator} ({identity}) "
            "as the direction to measure in the reaction mixture before workup.\n"
            "If the checker reports `selectivity_ratio` / `ratio_mismatch`, reread "
            f"`{RESEARCH_SECTIONS}/supplementary_assessment.json` at "
            "`/supplementary_assessment/criteria/selectivity/proposed_check`. "
            "In the existing selectivity check cell, confirm the declared numerator and denominator order, "
            "the reaction-mixture sample before workup, and an explicit proposal to measure the ratio. "
            "An isolated yield measures a different endpoint and cannot validate a product ratio.\n"
        ).encode("utf-8")
    if "physical_control" in research:
        task += (
            "In the four-column property comparison table, include both declared rows from "
            "physical_control.comparison_display, preserving the values, units, approximate markers and source links.\n"
        ).encode("utf-8")
    if "estimates_display" in research.get("target_physical_properties", {}):
        task += (
            "Use target_physical_properties.estimates_display for the four-column target EPI table. "
            "Include every target row and all verification_statements alongside the table.\n"
        ).encode("utf-8")
        limits = physical.get("interpretation_limits", {})
        contract = physical["estimates_display"]["table_contract"]
        if (contract != TARGET_EPI_PREDICTION_FORM_CONTRACT and isinstance(limits, dict)
                and limits.get("solid_form") is not None):
            form_cue = ("Beside the estimated and measured melting points, briefly explain "
                        "target_physical_properties.interpretation_limits.solid_form")
            if contract != TARGET_EPI_CAUSE_CONTRACT and limits.get("prediction_measurement_gap_cause") is not None:
                form_cue += (
                    " and prediction_measurement_gap_cause. State prediction_measurement_gap_cause.status as the "
                    "finding for its declared scope, and preserve the recorded limit on causal attribution"
                )
            task += (form_cue + ".\n").encode("utf-8")
        if contract in TARGET_EPI_RELATIONSHIP_CONTRACTS:
            task += ("Place the MP/DSC verification statement beside the measured property rows.\n").encode("utf-8")
    if "interpretation_scope" in research:
        task += (
            f"Reread `{RESEARCH_SECTIONS}/interpretation_scope.json` in full before the closing assessment. "
            "Use its advisory table as a compact summary where it helps explain the scope of the findings "
            "and the remaining checks. Keep the closing assessment table.\n"
        ).encode("utf-8")
    if literature:
        task += (
            f"\nRead `{LITERATURE_TABLE_SOURCE}` and "
            f"`{RESEARCH_SECTIONS}/literature_crosswalk.json` in full before drafting the literature table. "
            "Use all declared rows. Copy the step, linked source with its locator, and declared conditions from the "
            "Markdown table. Author the blank third cell in Korean using the JSON match field and its caveats. "
            f"Copy the fifth cell verbatim for rows declaring `{LITERATURE_OUTCOME_CONTRACT}`. "
            "For other rows, author the fifth cell from the JSON outcome evidence. Preserve yield, purity, ee, "
            "and what was measured. Keep interpretation separate from the reported measurements.\n"
        ).encode("utf-8")
    task += (
        "\nRead every research section listed below in full before drafting. "
        "If a read is truncated, resume at the next line. "
        "The sections contain the same facts as the aggregate `report-facts/research-facts.json`.\n\n"
        + "".join(f"- `{section}`\n" for section in research_sections)
    ).encode("utf-8")
    task_file.write_bytes(task)
    inventory[TASK] = fingerprint(task)
    inventory.update(root.files)
    manifest["writer_indexes"] = writer_indexes
    manifest["research_sections"] = research_sections
    manifest["reading_contract"] = "research-sections-v2"
    figures, diagnostic = required_images(job, manifest, (), include_all_supplements=True)
    require(not diagnostic and len(figures) == 9 and len(research["additional_analysis_figures"]) == 2,
            "Expected seven core and two distinct supplemental figures")
    caption_images = [row["image"] for row in route["figure_captions"]]
    require(len(caption_images) == len(figures) and set(caption_images) == set(figures),
            "Caption images do not match required figures")
    manifest_path.write_bytes(json_bytes(manifest))
    verify(job)


def assemble(examples, out, *, section_format="compact"):
    examples = checked_path(examples).resolve(strict=True)
    out = checked_path(out, allow_missing=True)
    require(not out.exists() and not out.is_relative_to(examples), "Use a new output outside the example packs")
    core = checked_path(examples / "core")
    research_pack = checked_path(examples / "research")
    core_files = core_bindings(core)
    assets, research, features, research_files = load_research_pack(research_pack, core_files)
    require(not core_files.keys() & research_files.keys(), "Duplicate fixture source locator")
    bindings = {**core_files, **research_files}

    skill = source_file(PROJECT, SKILL)
    parent = out.parent
    while not parent.exists():
        parent = parent.parent
    with TemporaryDirectory(prefix=".enriched-examples-", dir=parent) as directory:
        staging = Path(directory)
        for target in TARGETS:
            source = core / target
            child = staging / target
            prepare(source / CONTEXT, source / "figures", skill, (), child)
            verify_child_core(child, target, core_files)
            if target == TARGETS[0]:
                attach_research(child, assets)
            validate_bundle(source_file(child, EVIDENCE))
            verify(child)
        job = staging / "combined"
        combine([f"{target}={staging / target}" for target in TARGETS], job)
        finish_combined(job, staging, research, features, bindings, section_format=section_format)
        out.parent.mkdir(parents=True, exist_ok=True)
        checked_path(out, allow_missing=True)
        require(not out.exists(), "Output directory appeared during preparation")
        job.rename(out)
    return out / MANIFEST


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--examples", type=Path, default=PROJECT / "examples/enriched",
                        help="Directory containing the core and research packs")
    parser.add_argument("--out", type=Path, required=True, help="New prepared combined job directory")
    parser.add_argument("--section-format", choices=("pretty", "compact"), default="compact",
                        help="Research section JSON layout (default: compact). Use pretty for OpenCode reads.")
    args = parser.parse_args(argv)
    try:
        manifest = assemble(args.examples, args.out, section_format=args.section_format)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as error:
        parser.exit(1, f"Cannot prepare enriched examples: {error}\n")
    print(manifest)


if __name__ == "__main__":
    main()
