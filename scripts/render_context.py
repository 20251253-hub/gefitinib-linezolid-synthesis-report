"""Render generic report-context structures with RDKit, preserving branch IDs."""
import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw
from rdkit import Chem, rdBase
from rdkit.Chem import Draw, rdDepictor


def draw_reaction(reactants, product):
    options = Draw.MolDrawOptions()
    options.fixedBondLength = 36
    options.fixedFontSize = 24
    options.bondLineWidth = 2.5
    panel_size = (400, 300)
    white_panel = Image.new("RGB", panel_size, "white")

    plus = Image.new("RGB", (44, 24), "white")
    pencil = ImageDraw.Draw(plus)
    pencil.line((14, 12, 30, 12), fill="black", width=3)
    pencil.line((22, 4, 22, 20), fill="black", width=3)
    arrow = Image.new("RGB", (84, 24), "white")
    pencil = ImageDraw.Draw(arrow)
    pencil.line((15, 12, 68, 12), fill="black", width=3)
    pencil.polygon([(68, 12), (54, 5), (54, 19)], fill="black")

    # Read wrapped rows left to right, with a plus at each continuation.
    rows = [[]]
    for index, molecule in enumerate([*reactants, product]):
        if index == len(reactants):
            rows[-1].append(arrow)
        elif index:
            rows[-1].append(plus)
            if index % 3 == 0:
                rows.append([])
        rdDepictor.Compute2DCoords(molecule, forceRDKit=True)
        panel = Draw.MolToImage(molecule, size=panel_size, options=options).convert("RGB")
        bounds = ImageChops.difference(panel, white_panel).getbbox()
        rows[-1].append(panel.crop(bounds))

    margin = 24
    widths = [sum(tile.width for tile in row) for row in rows]
    heights = [max(tile.height for tile in row) for row in rows]
    image = Image.new("RGB", (max(widths) + 2 * margin, sum(heights) + (len(rows) + 1) * margin), "white")
    y = margin
    for row, height in zip(rows, heights):
        x = margin
        for tile in row:
            image.paste(tile, (x, y + (height - tile.height) // 2))
            x += tile.width
        y += height + margin
    return image


def render(context_path, out):
    context = json.loads(context_path.read_text(encoding="utf-8"))
    if context.get("format") != "solar-report-context" or context.get("schema_version") != 1:
        raise ValueError("Unsupported context format")
    if context.get("errors"):
        raise ValueError("Context contains rejected evidence")
    out.mkdir(parents=True, exist_ok=False)
    record = {"context_sha256": hashlib.sha256(context_path.read_bytes()).hexdigest(),
              "rdkit_version": rdBase.rdkitVersion, "target": None, "steps": [],
              "interpretation": "Predicted connectivity, not an experimentally verified synthesis"}
    target = (context.get("target") or {}).get("validated") or {}
    smiles = target.get("canonical_isomeric_smiles")
    if smiles:
        mol = Chem.MolFromSmiles(smiles)
        if mol is None:
            raise ValueError("Invalid target structure")
        key = Chem.MolToInchiKey(mol)
        expected_key = target.get("inchi_key")
        if expected_key and key != expected_key:
            raise ValueError("Target InChIKey mismatch")
        rdDepictor.Compute2DCoords(mol)
        with Chem.SDWriter(str(out / "target.sdf")) as writer:
            writer.write(mol)
        recovered = Chem.SDMolSupplier(str(out / "target.sdf"))[0]
        if recovered is None or Chem.MolToInchiKey(recovered) != key:
            raise ValueError("Target stereochemistry failed SDF round trip")
        Draw.MolToFile(mol, str(out / "target.png"), size=(900, 550))
        record["target"] = {"image": "target.png", "sdf": "target.sdf", "inchikey": key,
                            "chiral_centers": Chem.FindMolChiralCenters(mol, includeUnassigned=True)}
    selected = context.get("selected_route") or {}
    seen = set()
    for number, step in enumerate(selected.get("steps", []), 1):
        step_id = step["step_id"]
        if step_id in seen or not set(step["depends_on"]).issubset(seen):
            raise ValueError("Duplicate step or invalid forward dependency order")
        molecules = [Chem.MolFromSmiles(s) for s in step["reactants"] + [step["product"]]]
        if any(m is None or not m.GetNumAtoms() for m in molecules):
            raise ValueError("Invalid step structure: " + step_id)
        name = f"step-{number:02d}.png"
        draw_reaction(molecules[:-1], molecules[-1]).save(out / name)
        record["steps"].append({"step_id": step_id, "image": name,
                                "depends_on": step["depends_on"], "forward_order": number})
        seen.add(step_id)
    record["outputs"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.iterdir())}
    (out / "manifest.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return record


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--context", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    render(args.context, args.out)
