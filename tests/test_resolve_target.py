import hashlib
import io
import json
import os
from email.message import Message
from importlib.util import find_spec
from pathlib import Path
import tempfile
from threading import Event
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from scripts import resolve_target


HAS_RDKIT = find_spec("rdkit") is not None
LINEZOLID = {
    "CID": 441401,
    "Title": "Linezolid",
    "SMILES": "CC(=O)NC[C@H]1CN(C(=O)O1)C2=CC(=C(C=C2)N3CCOCC3)F",
    "InChIKey": "TYZROVQLWOKYKF-ZDUSSCGKSA-N",
    "InChI": "InChI=1S/C16H20FN3O4/c1-11(21)18-9-13-10-20(16(22)24-13)12-2-3-15(14(17)8-12)19-4-6-23-7-5-19/h2-3,8,13H,4-7,9-10H2,1H3,(H,18,21)/t13-/m0/s1",
    "MolecularFormula": "C16H20FN3O4",
    "DefinedAtomStereoCount": 1,
    "UndefinedAtomStereoCount": 0,
    "DefinedBondStereoCount": 0,
    "UndefinedBondStereoCount": 0,
    "CovalentUnitCount": 1,
}


def properties(*rows):
    return {"PropertyTable": {"Properties": list(rows)}}


def fixture(request_url, body):
    return resolve_target.HttpResponse(200, request_url, {"Content-Type": "application/json"}, json.dumps(body).encode())


class TargetResolutionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.out = Path(temporary.name) / "run"

    def run_cli(self, *args):
        code = resolve_target.main([*args, "--out", str(self.out)])
        return code, json.loads((self.out / "resolution.json").read_bytes())

    def test_404_preserves_fault_body(self):
        body = b'{"Fault":{"Code":"PUGREST.NotFound","Message":"No CID found"}}'
        url = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/example%2Fname/cids/JSON?name_type=complete"
        headers = Message()
        headers["Content-Type"] = "application/json"
        fault = HTTPError(url, 404, "Not Found", headers, io.BytesIO(body))
        with patch.object(resolve_target, "build_opener") as opener:
            transport = opener.return_value.open
            transport.side_effect = fault
            code, record = self.run_cli("--name", "example/name")
        self.assertEqual(code, 1)
        self.assertEqual(transport.call_args.kwargs["timeout"], 30)
        self.assertEqual(transport.call_args.args[0].full_url, url)
        self.assertEqual(record["failure"]["code"], "pubchem_not_found")
        captured, = record["responses"]
        self.assertEqual((captured["http_status"], captured["request_url"]), (404, url))
        self.assertEqual(captured["sha256"], hashlib.sha256(body).hexdigest())
        self.assertEqual((self.out / captured["raw_file"]).read_bytes(), body)
        self.assertIsNone(record["selected"])

    def test_multiple_cids_remain_ambiguous_even_if_one_candidate_is_valid(self):
        def transport(url):
            if "/name/" in url:
                return fixture(url, {"IdentifierList": {"CID": [441401, 9, 441401]}})
            return fixture(url, properties(LINEZOLID, {"CID": 9}))

        with patch.object(resolve_target, "timed_http", side_effect=transport) as fetch:
            code, record = self.run_cli("--name", "ambiguous name")
        self.assertEqual(fetch.call_count, 2)
        self.assertIn("/cid/441401,9/property/", fetch.call_args.args[0])
        self.assertEqual(code, 1)
        self.assertEqual((record["status"], record["failure"]["code"]), ("ambiguous", "multiple_cids"))
        self.assertEqual(record["returned_cids"], [441401, 9])
        self.assertEqual([row["cid"] for row in record["candidates"]], [441401, 9])
        self.assertFalse(record["handoff_ready"])
        self.assertIsNone(record["selected"])

    def test_connectivity_smiles_is_never_used(self):
        row = {key: value for key, value in LINEZOLID.items() if key != "SMILES"}
        row["ConnectivitySMILES"] = "CC(=O)NCC1CN(C(=O)O1)C2=CC(=C(C=C2)N3CCOCC3)F"
        with patch.object(resolve_target, "timed_http", side_effect=lambda url: fixture(url, properties(row))):
            code, record = self.run_cli("--cid", "441401")
        self.assertEqual((code, record["status"], record["failure"]["code"]), (1, "ambiguous", "isomeric_smiles_missing"))
        self.assertIsNone(record["candidates"][0]["isomeric_smiles"])
        self.assertIsNone(record["selected"])

    @unittest.skipUnless(HAS_RDKIT, "RDKit is required for local stereo validation")
    def test_stereoloss_even_in_smiles_property_blocks_handoff(self):
        without_stereo = dict(LINEZOLID, SMILES=LINEZOLID["SMILES"].replace("[C@H]", "C"))
        with patch.object(resolve_target, "timed_http", side_effect=lambda url: fixture(url, properties(without_stereo))):
            code, record = self.run_cli("--cid", "441401")
        self.assertEqual((code, record["status"]), (1, "ambiguous"))
        self.assertIn("pubchem_stereo_missing_from_smiles", record["candidates"][0]["issues"])
        self.assertIn("pubchem_rdkit_identity_mismatch", record["candidates"][0]["issues"])
        self.assertIsNone(record["selected"])

    @unittest.skipUnless(HAS_RDKIT, "RDKit is required for local stereo validation")
    def test_direct_isomeric_smiles_resolves_without_network(self):
        with patch.object(resolve_target, "timed_http") as fetch:
            code, record = self.run_cli("--smiles", LINEZOLID["SMILES"])
        fetch.assert_not_called()
        self.assertEqual((code, record["status"]), (0, "resolved"))
        self.assertEqual(record["selected"]["inchi_key"], "TYZROVQLWOKYKF-ZDUSSCGKSA-N")
        self.assertEqual(record["selected"]["rdkit"]["tetrahedral_centers"][0][1], "S")
        self.assertEqual(record["responses"], [])
        self.assertIsNone(record["selected"]["cid"])

    @unittest.skipUnless(HAS_RDKIT, "RDKit is required for local stereo validation")
    def test_direct_unassigned_stereo_blocks_handoff(self):
        code, record = self.run_cli("--smiles", "CC(O)F")
        self.assertEqual((code, record["status"], record["failure"]["code"]), (1, "ambiguous", "unassigned_stereo"))
        self.assertIsNone(record["selected"])

    def test_disconnected_direct_structure_is_ambiguous(self):
        code, record = self.run_cli("--smiles", "C[NH3+].[Cl-]")
        self.assertEqual((code, record["status"], record["failure"]["code"]), (1, "ambiguous", "multiple_components"))
        self.assertEqual(record["responses"], [])

    def test_missing_rdkit_preserves_candidate_without_handoff(self):
        with patch.object(resolve_target, "check_structure", return_value={"status": "unavailable"}):
            code, record = self.run_cli("--smiles", "CCO")
        self.assertEqual((code, record["status"], record["failure"]["code"]), (1, "unverified", "rdkit_unavailable"))
        self.assertEqual(record["candidates"][0]["isomeric_smiles"], "CCO")

    def test_oversized_body_is_capped_and_never_parsed(self):
        def transport(url):
            return resolve_target.HttpResponse(200, url, {}, b"x" * 65)

        with patch.object(resolve_target, "MAX_RESPONSE_BYTES", 64), patch.object(resolve_target, "timed_http", side_effect=transport):
            code, record = self.run_cli("--cid", "1")
        self.assertEqual((code, record["failure"]["code"]), (1, "response_too_large"))
        capture, = record["responses"]
        self.assertFalse(capture["body_complete"])
        self.assertEqual((self.out / capture["raw_file"]).stat().st_size, 64)

    def test_incomplete_http_body_is_preserved_without_handoff(self):
        data = b'{"PropertyTable":'
        with patch.object(resolve_target, "timed_http", side_effect=lambda url: resolve_target.HttpResponse(
                200, url, {"Content-Length": "200"}, data)):
            code, record = self.run_cli("--cid", "441401")
        self.assertEqual((code, record["failure"]["code"]), (1, "incomplete_response"))
        capture, = record["responses"]
        self.assertFalse(capture["body_complete"])
        self.assertEqual((self.out / capture["raw_file"]).read_bytes(), data)
        self.assertIsNone(record["selected"])

    def test_wall_clock_timeout_records_attempt_even_without_response(self):
        release = Event()

        def pending(url):
            release.wait(timeout=2)
            return fixture(url, properties(LINEZOLID))

        try:
            with patch.object(resolve_target, "REQUEST_SECONDS", 0.02), patch.object(resolve_target, "read_http", side_effect=pending):
                code, record = self.run_cli("--cid", "441401")
        finally:
            release.set()
        self.assertEqual((code, record["failure"]["code"]), (1, "request_timeout"))
        attempt, = record["responses"]
        self.assertIn("/cid/441401/", attempt["request_url"])
        self.assertNotIn("raw_file", attempt)
        self.assertFalse(record["handoff_ready"])

    @unittest.skipUnless(HAS_RDKIT and os.environ.get("RESOLVE_TARGET_LIVE") == "1", "Enable the public PubChem smoke test explicitly")
    def test_pubchem_live_gefitinib_name_linezolid_cid_and_cas(self):
        cases = [
            (("--name", "Gefitinib"), 123631, "XGALLCVXEZPNRQ-UHFFFAOYSA-N", "name"),
            (("--cid", "441401"), 441401, "TYZROVQLWOKYKF-ZDUSSCGKSA-N", "cid"),
            (("--name", "165800-03-3", "--submitted-kind", "cas"), 441401, "TYZROVQLWOKYKF-ZDUSSCGKSA-N", "cas"),
        ]
        for i, (args, cid, key, kind) in enumerate(cases):
            with self.subTest(args=args):
                self.out = self.out.parent / f"live-{i}"
                code, record = self.run_cli(*args)
                self.assertEqual(code, 0, record)
                self.assertEqual(record["query"]["submitted_kind"], kind)
                self.assertEqual(record["returned_cids"], [cid])
                self.assertEqual(record["selected"]["inchi_key"], key)
                if cid == 441401:
                    self.assertIn("@", record["selected"]["isomeric_smiles"])
                    self.assertEqual(record["selected"]["rdkit"]["tetrahedral_centers"][0][1], "S")
                for capture in record["responses"]:
                    raw = (self.out / capture["raw_file"]).read_bytes()
                    self.assertEqual(capture["sha256"], hashlib.sha256(raw).hexdigest())
