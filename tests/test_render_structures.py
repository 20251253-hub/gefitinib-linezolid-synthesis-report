import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from rdkit import Chem

from scripts.render_structures import forward_steps


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "render_structures.py"
FIXTURE_SMILES = "C[C@@H](O)F"
FIXTURE_INCHIKEY = "OGBOTYGRYZDLMG-UWTATZPHSA-N"


def route_molecule(smiles, *reactions, **fields):
    return {"type": "mol", "smiles": smiles, "children": list(reactions), **fields}


def route_reaction(*reactants):
    return {"type": "reaction", "children": list(reactants)}


def branched_route():
    left = route_molecule(
        "CCO", route_reaction(route_molecule("CO", in_stock=True), route_molecule("C", in_stock=True)),
        in_stock=False,
    )
    right = route_molecule("CCN", route_reaction(route_molecule("CN", in_stock=True)))
    return route_molecule(FIXTURE_SMILES, route_reaction(left, right))


class RenderStructuresTests(unittest.TestCase):
    def test_forward_steps_preserve_both_branches_at_depth_two(self):
        steps = forward_steps(branched_route())
        left, right, root = "root.r0.m0.r0", "root.r0.m1.r0", "root.r0"
        self.assertEqual([step["step_id"] for step in steps], [left, right, root])
        self.assertEqual([step["depends_on"] for step in steps], [[], [], [left, right]])
        self.assertEqual([step["product"] for step in steps], ["CCO", "CCN", FIXTURE_SMILES])
        self.assertEqual(
            [step["reactants"] for step in steps], [["CO", "C"], ["CN"], ["CCO", "CCN"]],
        )

        depths = {}
        for step in steps:
            depths[step["step_id"]] = 1 + max(
                (depths[dependency] for dependency in step["depends_on"]), default=0,
            )
        self.assertEqual(max(depths.values()), 2)

    def test_rejects_alternative_reactions_at_root_and_inside_branch(self):
        for nested in (False, True):
            with self.subTest(nested=nested):
                route = branched_route()
                node = route["children"][0]["children"][1] if nested else route
                node["children"].append(route_reaction(route_molecule("N")))
                with self.assertRaisesRegex(ValueError, "selected route, not alternative reactions"):
                    forward_steps(route)

    def test_render_cli_preserves_stock_and_stereo_and_writes_each_step(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        base = Path(directory.name)
        run = base / "run"
        out = base / "out"
        # The renderer dispatches on known CIDs. The structure here is a synthetic fixture.
        name = "linezolid"
        route_directory = run / name
        route_directory.mkdir(parents=True)
        pubchem = run / "pubchem-response.json"
        pubchem.write_text(json.dumps({"PropertyTable": {"Properties": [{
            "CID": 441401,
            "SMILES": FIXTURE_SMILES,
            "InChIKey": FIXTURE_INCHIKEY,
            "MolecularFormula": "C2H5FO",
        }]}}), encoding="utf-8")
        routes = [
            {"route": route_molecule(FIXTURE_SMILES, in_stock=True), "is_solved": True},
            # All terminal precursors have a true flag, but this run records unsolved.
            {"route": branched_route(), "is_solved": False},
        ]
        routes_file = route_directory / "routes.json"
        routes_file.write_text(json.dumps(routes), encoding="utf-8")

        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--run", str(run), "--out", str(out),
             "--route-index", "1"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        document = json.loads((out / f"{name}-forward.json").read_text(encoding="utf-8"))
        self.assertEqual(document["route_index"], 1)
        self.assertIs(document["stock_solved"], False)
        self.assertEqual(document["reaction_count"], 3)
        self.assertEqual(document["source_routes_sha256"],
                         hashlib.sha256(routes_file.read_bytes()).hexdigest())
        steps = document["steps"]
        self.assertEqual([step["forward_order"] for step in steps], [1, 2, 3])
        self.assertEqual(steps[-1]["depends_on"], [step["step_id"] for step in steps[:2]])
        for step, flags in zip(steps, ([True, True], [True], [False, None]), strict=True):
            self.assertEqual(len(step["reactants_stock_flags"]), len(flags))
            for actual, expected in zip(step["reactants_stock_flags"], flags, strict=True):
                self.assertIs(actual, expected)

        manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        record, = manifest["records"]
        self.assertIs(record["sdf_roundtrip_match"], True)
        self.assertEqual(record["chiral_centers"], [[1, "S"]])
        sdf = out / f"{name}-2d.sdf"
        mol, = Chem.SDMolSupplier(str(sdf))
        self.assertIsNotNone(mol)
        self.assertEqual(Chem.MolToInchiKey(mol), FIXTURE_INCHIKEY)
        self.assertEqual(Chem.FindMolChiralCenters(mol, includeUnassigned=True), [(1, "S")])
        self.assertFalse(mol.GetConformer().Is3D())

        expected_names = [f"{name}-step-{index:02d}.png" for index in range(1, 4)]
        self.assertEqual(sorted(path.name for path in out.glob(f"{name}-step-*.png")),
                         expected_names)
        hashes = []
        for filename in expected_names:
            content = (out / filename).read_bytes()
            self.assertTrue(content.startswith(b"\x89PNG\r\n\x1a\n"), filename)
            digest = hashlib.sha256(content).hexdigest()
            self.assertEqual(manifest["outputs"][filename], digest)
            hashes.append(digest)
        self.assertEqual(len(set(hashes)), 3)
