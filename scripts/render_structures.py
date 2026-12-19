"""Render checked PubChem targets and an AiZynth route in forward dependency order.

No chemistry mechanism or feasibility is inferred by this renderer.
"""
import argparse
import hashlib
import json
from pathlib import Path

from rdkit import Chem, rdBase
from rdkit.Chem import Draw, rdDepictor, rdMolDescriptors


def molecule(smiles):
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        raise ValueError(f"Invalid SMILES: {smiles}")
    return mol


def forward_steps(node, location="root", ancestors=None):
    ancestors = set() if ancestors is None else ancestors
    if id(node) in ancestors:
        raise ValueError("Cyclic route")
    if node.get("type") != "mol":
        raise ValueError("Expected molecule node")
    ancestors = ancestors | {id(node)}
    reactions = node.get("children", [])
    if len(reactions) > 1:
        raise ValueError("Expected a selected route, not alternative reactions")
    steps = []
    for j, rxn in enumerate(reactions):
        if rxn.get("type") != "reaction" or not rxn.get("children"):
            raise ValueError("Invalid reaction node")
        reactants = rxn["children"]
        dependencies = []
        for k, child in enumerate(reactants):
            branch = forward_steps(child, f"{location}.r{j}.m{k}", ancestors)
            steps.extend(branch)
            if branch:
                dependencies.append(branch[-1]["step_id"])
        steps.append({
            "step_id": f"{location}.r{j}",
            "depends_on": dependencies,
            "reactants": [x["smiles"] for x in reactants],
            "product": node["smiles"],
            "reactants_stock_flags": [x.get("in_stock") for x in reactants],
            "template_metadata": rxn.get("metadata", {}),
        })
    return steps


def render(run, out, route_index=0):
    out.mkdir(parents=True, exist_ok=True)
    pubchem = run / "pubchem-response.json"
    props = json.loads(pubchem.read_text(encoding="utf-8"))["PropertyTable"]["Properties"]
    records = []
    for prop in props:
        name = {123631: "gefitinib", 441401: "linezolid"}[prop["CID"]]
        mol = molecule(prop["SMILES"])
        if Chem.MolToInchiKey(mol) != prop["InChIKey"]:
            raise ValueError(f"InChIKey mismatch: {name}")
        if rdMolDescriptors.CalcMolFormula(mol) != prop["MolecularFormula"]:
            raise ValueError(f"Formula mismatch: {name}")
        rdDepictor.Compute2DCoords(mol)
        mol.SetProp("_Name", name)
        mol.SetProp("PubChem_CID", str(prop["CID"]))
        mol.SetProp("InChIKey", prop["InChIKey"])
        with Chem.SDWriter(str(out / f"{name}-2d.sdf")) as writer:
            writer.write(mol)
        roundtrip = Chem.SDMolSupplier(str(out / f"{name}-2d.sdf"))[0]
        if roundtrip is None or Chem.MolToInchiKey(roundtrip) != prop["InChIKey"]:
            raise ValueError("SDF stereochemical roundtrip mismatch")
        Draw.MolToFile(mol, str(out / f"{name}.png"), size=(900, 550), legend=name)
        routes_file = run / name / "routes.json"
        routes = json.loads(routes_file.read_text(encoding="utf-8"))
        selected = routes[route_index]
        steps = forward_steps(selected["route"])
        for index, step in enumerate(steps, 1):
            step["forward_order"] = index
            smiles = step["reactants"] + [step["product"]]
            labels = [f"reactant {k + 1}" for k in range(len(smiles) - 1)] + ["PRODUCT"]
            grid = Draw.MolsToGridImage([molecule(s) for s in smiles],
                                       molsPerRow=len(smiles), subImgSize=(400, 300),
                                       legends=labels)
            grid.save(str(out / f"{name}-step-{index:02d}.png"))
        document = {"target": name, "route_index": route_index,
                    "source_routes_sha256": hashlib.sha256(routes_file.read_bytes()).hexdigest(),
                    "stock_solved": selected["is_solved"], "reaction_count": len(steps),
                    "interpretation": "Predicted connectivity, not validated synthesis",
                    "steps": steps}
        (out / f"{name}-forward.json").write_text(json.dumps(document, indent=2), encoding="utf-8")
        records.append({"name": name, "cid": prop["CID"], "inchikey": prop["InChIKey"],
                        "chiral_centers": Chem.FindMolChiralCenters(mol, includeUnassigned=True),
                        "sdf_roundtrip_match": True, "reaction_count": len(steps)})
    manifest = {"rdkit_version": rdBase.rdkitVersion,
                "pubchem_sha256": hashlib.sha256(pubchem.read_bytes()).hexdigest(),
                "records": records, "outputs": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in out.iterdir() if p.is_file() and p.name != "manifest.json"}}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(records, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--route-index", type=int, default=0)
    args = parser.parse_args()
    render(args.run, args.out, args.route_index)
