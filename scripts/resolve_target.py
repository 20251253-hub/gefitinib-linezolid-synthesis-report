"""Resolve a target without guessing its compound, components, or stereochemistry."""

import argparse
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from http.client import IncompleteRead
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


BASE = "https://pubchem.ncbi.nlm.nih.gov/rest/pug"
DOCS = "https://pubchem.ncbi.nlm.nih.gov/pcfe/docs/markdown/pug-rest.md"
REQUEST_SECONDS = 30
MAX_RESPONSE_BYTES = 1024 * 1024
MAX_PROPERTY_CIDS = 25
STEREO_FIELDS = ("DefinedAtomStereoCount", "UndefinedAtomStereoCount", "DefinedBondStereoCount", "UndefinedBondStereoCount")
PROPERTIES = ",".join(("SMILES", "InChI", "InChIKey", "MolecularFormula", "Title", *STEREO_FIELDS, "CovalentUnitCount"))
CAS_FORMAT = re.compile(r"[0-9]{2,7}-[0-9]{2}-[0-9]\Z")


class ResolutionError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


@dataclass
class HttpResponse:
    status: int
    url: str
    headers: dict
    body: bytes
    interrupted: bool = False


class PubChemRedirects(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        location = urlsplit(new_url)
        if location.scheme != "https" or location.netloc != "pubchem.ncbi.nlm.nih.gov":
            raise ResolutionError("unexpected_redirect", "PubChem redirected outside its HTTPS origin.")
        return super().redirect_request(request, fp, code, message, headers, new_url)


def now():
    return datetime.now(timezone.utc).isoformat()


def read_http(url):
    request = Request(url, headers={"Accept": "application/json", "Accept-Encoding": "identity",
                                    "User-Agent": "course-target-resolver/1.0"})
    try:
        response = build_opener(PubChemRedirects()).open(request, timeout=REQUEST_SECONDS)
    except HTTPError as error:
        response = error  # Save PubChem fault bodies as well as successful responses.
    with response:
        headers = {field: response.headers.get(field) for field in
                   ("Date", "Content-Type", "Content-Length", "Retry-After", "Ncbi-Phid", "X-Throttling-Control")}
        try:
            body = response.read(MAX_RESPONSE_BYTES + 1)
        except IncompleteRead as error:
            return HttpResponse(response.getcode(), response.geturl(), headers, error.partial, interrupted=True)
        return HttpResponse(response.getcode(), response.geturl(), headers, body)


def timed_http(url):
    # urllib's socket timeout is per operation. Bound caller wall time independently.
    outcome = Queue(1)

    def request():
        try:
            outcome.put((read_http(url), None))
        except Exception as error:
            outcome.put((None, error))

    Thread(target=request, daemon=True).start()
    try:
        response, error = outcome.get(timeout=REQUEST_SECONDS)
    except Empty as error:
        raise ResolutionError("request_timeout", f"PubChem did not finish within {REQUEST_SECONDS} seconds.") from error
    if error is not None:
        if isinstance(error, ResolutionError):
            raise error
        if isinstance(error, TimeoutError) or (isinstance(error, URLError) and isinstance(error.reason, TimeoutError)):
            raise ResolutionError("request_timeout", "The PubChem connection timed out.") from error
        raise ResolutionError("request_failed", f"PubChem request failed: {error}") from error
    return response


def pubchem_json(out, result, url):
    attempt = {"method": "GET", "request_url": url, "requested_at_utc": now(), "timeout_seconds": REQUEST_SECONDS}
    result["responses"].append(attempt)
    try:
        response = timed_http(url)
    except ResolutionError as error:
        attempt.update(finished_at_utc=now(), error_code=error.code)
        raise
    oversized = len(response.body) > MAX_RESPONSE_BYTES
    declared = response.headers.get("Content-Length")
    incomplete = response.interrupted or (isinstance(declared, str) and declared.isdecimal() and int(declared) > len(response.body))
    complete = not oversized and not incomplete
    data = response.body[:MAX_RESPONSE_BYTES]
    path = out / f"http-{len(result['responses']):02d}.body"
    path.write_bytes(data)
    attempt.update(response_url=response.url, http_status=response.status, received_at_utc=now(), headers=response.headers,
                   raw_file=path.name, body_complete=complete, bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
    if oversized:
        raise ResolutionError("response_too_large", f"PubChem response exceeded {MAX_RESPONSE_BYTES} bytes.")
    if incomplete:
        raise ResolutionError("incomplete_response", "PubChem did not deliver the complete response body.")
    if response.status == 404:
        raise ResolutionError("pubchem_not_found", "PubChem returned HTTP 404 for this query.")
    if response.status != 200:
        raise ResolutionError("pubchem_http_error", f"Expected a complete PubChem result. Received HTTP {response.status}.")
    try:
        document = json.loads(data)
    except (ValueError, UnicodeError) as error:
        raise ResolutionError("pubchem_invalid_response", "PubChem returned invalid JSON.") from error
    if not isinstance(document, dict):
        raise ResolutionError("pubchem_invalid_response", "Expected a PubChem JSON object.")
    return document


def check_structure(smiles):
    try:
        from rdkit import Chem, rdBase
        from rdkit.Chem import rdMolDescriptors
    except ImportError:
        return {"status": "unavailable"}
    details = {"status": "checked", "version": rdBase.rdkitVersion}
    options = Chem.SmilesParserParams()
    options.allowCXSMILES = False
    options.parseName = False
    molecule = Chem.MolFromSmiles(smiles, options)
    if molecule is None or not molecule.GetNumAtoms():
        return {**details, "status": "invalid_smiles"}
    stereo = [{"type": str(site.type), "centered_on": int(site.centeredOn)}
              for site in Chem.FindPotentialStereo(molecule)
              if site.specified != Chem.StereoSpecified.Specified]
    inchi = Chem.MolToInchi(molecule)
    return {
        **details, "inchi": inchi, "inchi_key": Chem.InchiToInchiKey(inchi) if inchi else "",
        "formula": rdMolDescriptors.CalcMolFormula(molecule),
        "isomeric_smiles": Chem.MolToSmiles(molecule, isomericSmiles=True),
        "component_count": len(Chem.GetMolFrags(molecule)),
        "placeholder_atom": any(atom.GetAtomicNum() == 0 for atom in molecule.GetAtoms()),
        "unassigned_stereo": stereo,
        "tetrahedral_centers": Chem.FindMolChiralCenters(molecule, includeUnassigned=True, useLegacyImplementation=False),
    }


def candidate(smiles, properties=None):
    row = properties or {}
    record = {
        "cid": row.get("CID"), "title": row.get("Title"), "isomeric_smiles": smiles,
        "inchi": row.get("InChI"), "inchi_key": row.get("InChIKey"), "formula": row.get("MolecularFormula"),
        "issues": [],
    }
    issues = record["issues"]
    if properties is not None:
        record["pubchem_structure_counts"] = {field: row.get(field) for field in (*STEREO_FIELDS, "CovalentUnitCount")}
        count = row.get("CovalentUnitCount")
        if type(count) is int and count > 1:
            issues.append("multiple_components")
        if any(type(row.get(field)) is int and row[field] > 0 for field in
               ("UndefinedAtomStereoCount", "UndefinedBondStereoCount")):
            issues.append("unassigned_stereo")
        if not all(isinstance(record[field], str) and record[field] for field in ("inchi", "inchi_key", "formula")):
            issues.append("pubchem_identity_incomplete")
    if not isinstance(smiles, str) or not smiles:
        record["isomeric_smiles"] = None
        issues.append("isomeric_smiles_missing")
        record["rdkit"] = {"status": "not_checked"}
        return record
    if any(character.isspace() for character in smiles):
        issues.append("invalid_smiles")
        record["rdkit"] = {"status": "not_checked"}
        return record
    if "." in smiles:
        issues.append("multiple_components")
    if properties is not None and (
        (type(row.get("DefinedAtomStereoCount")) is int and row["DefinedAtomStereoCount"] > 0 and "@" not in smiles)
        or (type(row.get("DefinedBondStereoCount")) is int and row["DefinedBondStereoCount"] > 0 and not ({"/", "\\"} & set(smiles)))
    ):
        issues.append("pubchem_stereo_missing_from_smiles")
    checked = record["rdkit"] = check_structure(smiles)
    if checked["status"] == "invalid_smiles":
        issues.append("invalid_smiles")
    elif checked["status"] == "unavailable":
        issues.append("rdkit_unavailable")
    else:
        if checked["component_count"] != 1:
            issues.append("multiple_components")
        if checked["placeholder_atom"]:
            issues.append("placeholder_atom")
        if checked["unassigned_stereo"]:
            issues.append("unassigned_stereo")
        if not checked["inchi_key"]:
            issues.append("inchi_key_unavailable")
        if properties is None:
            record.update(inchi=checked["inchi"], inchi_key=checked["inchi_key"], formula=checked["formula"])
        elif any(checked[field] != record[field] for field in ("inchi", "inchi_key", "formula")):
            issues.append("pubchem_rdkit_identity_mismatch")
    record["issues"] = list(dict.fromkeys(issues))
    return record


def fail(result, status, code, message):
    result.update(status=status, handoff_ready=False, failure={"source": "target_resolution", "code": code, "message": message})


def resolve(out, result):
    mode = result["query"]["mode"]
    original = result["query"]["value"]
    query = original.strip()
    if not query:
        raise ResolutionError("empty_query", "Supply a nonempty target identifier or structure.")
    if mode == "smiles":
        if len(query) > 16384:
            raise ResolutionError("query_too_long", "Direct SMILES exceeds the length limit.")
        result["candidates"] = [candidate(query)]
    else:
        if mode == "name":
            if len(query) > 1024 or any(ord(character) < 32 or ord(character) == 127 for character in query):
                raise ResolutionError("invalid_name_query", "The lookup name is too long or contains a control character.")
            if result["query"]["submitted_kind"] == "cas" and not CAS_FORMAT.fullmatch(query):
                raise ResolutionError("invalid_cas_format", "A CAS-labelled query must have the form 12345-67-8.")
            url = f"{BASE}/compound/name/{quote(query, safe='')}/cids/JSON?name_type=complete"
            identifiers = pubchem_json(out, result, url).get("IdentifierList")
            cids = identifiers.get("CID") if isinstance(identifiers, dict) else None
            if not isinstance(cids, list) or any(type(cid) is not int or cid < 1 for cid in cids):
                raise ResolutionError("pubchem_invalid_response", "The name lookup did not return a valid CID list.")
            cids = list(dict.fromkeys(cids))
            result["returned_cids"] = cids
            if not cids:
                raise ResolutionError("pubchem_not_found", "The name lookup returned no CID.")
        else:
            if not re.fullmatch(r"[0-9]{1,12}", query) or int(query) < 1:
                raise ResolutionError("invalid_cid", "Supply a positive numeric PubChem CID.")
            cids = [int(query)]
        if len(cids) > 1:
            fail(result, "ambiguous", "multiple_cids", "PubChem returned multiple CIDs. Confirm the intended structure before proceeding.")
        if len(cids) > MAX_PROPERTY_CIDS:
            result["candidate_lookup_skipped"] = f"The name returned more than {MAX_PROPERTY_CIDS} distinct CIDs."
            return
        cid_path = ",".join(map(str, cids))
        url = f"{BASE}/compound/cid/{cid_path}/property/{PROPERTIES}/JSON"
        document = pubchem_json(out, result, url)
        table = document.get("PropertyTable")
        rows = table.get("Properties") if isinstance(table, dict) else None
        if not isinstance(rows, list) or any(not isinstance(row, dict) or type(row.get("CID")) is not int for row in rows):
            raise ResolutionError("pubchem_invalid_response", "Expected a PubChem property table containing CID records.")
        result["property_response_cids"] = [row["CID"] for row in rows]
        if mode == "cid":
            result["returned_cids"] = result["property_response_cids"]
        # Contemporary PUG REST documents SMILES as including stereo and isotopes.
        # Never substitute ConnectivitySMILES, CanonicalSMILES, or a reconstructed structure.
        result["candidates"] = [candidate(row.get("SMILES"), row) for row in rows]
        if sorted(result["property_response_cids"]) != sorted(cids):
            raise ResolutionError("pubchem_cid_mismatch", "The property response CID set differs from the requested CID set.")
        if len(cids) > 1:
            return
    selected, = result["candidates"]
    issues = selected["issues"]
    if not issues:
        result.update(status="resolved", handoff_ready=True, selected=selected)
    elif set(issues) & {"invalid_smiles", "placeholder_atom"}:
        code = "invalid_smiles" if "invalid_smiles" in issues else "placeholder_atom"
        fail(result, "failed", code, "The candidate is not a parseable, concrete molecular structure.")
    elif issues == ["rdkit_unavailable"]:
        fail(result, "unverified", "rdkit_unavailable", "The candidate was preserved. Local identity and stereochemistry checks could not run.")
    else:
        fail(result, "ambiguous", issues[0], "Confirm the intended structure. Candidate checks flagged: " + ", ".join(issues) + ".")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_mutually_exclusive_group(required=True)
    for mode in ("name", "cid", "smiles"):
        commands.add_argument(f"--{mode}")
    parser.add_argument("--submitted-kind", choices=("name", "cas"), help="Optional label for a --name query")
    parser.add_argument("--out", required=True, type=Path, help="New run directory")
    args = parser.parse_args(argv)
    mode = next(key for key in ("name", "cid", "smiles") if getattr(args, key) is not None)
    query = getattr(args, mode)
    if args.submitted_kind and mode != "name":
        parser.error("--submitted-kind is only valid with --name")
    out = args.out.resolve()
    try:
        out.mkdir(parents=True, exist_ok=False)
    except OSError as error:
        parser.error(f"cannot create new output directory: {error}")
    kind = args.submitted_kind or ("cas" if mode == "name" and CAS_FORMAT.fullmatch(query.strip()) else mode)
    result = {
        "schema_version": 1, "format": "target-resolution", "status": "running", "handoff_ready": False,
        "started_at_utc": now(), "query": {"mode": mode, "submitted_kind": kind, "value": query},
        "source": "user_supplied_structure" if mode == "smiles" else "pubchem_pug_rest",
        "official_documentation": DOCS if mode != "smiles" else None,
        "responses": [], "returned_cids": [], "candidates": [], "selected": None,
        "identity_scope": "Candidate evidence only. The resolver does not establish the user's intended chemical form or identity.",
    }
    path = out / "resolution.json"
    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    try:
        resolve(out, result)
    except ResolutionError as error:
        if result["status"] == "ambiguous":
            result["candidate_lookup_error"] = {"code": error.code, "message": str(error)}
        else:
            fail(result, "failed", error.code, str(error))
    except (KeyError, TypeError, AttributeError) as error:
        fail(result, "failed", "resolution_data_error", f"Unexpected resolution data: {error}")
    except Exception as error:
        fail(result, "failed", "resolver_error", str(error))
    result["finished_at_utc"] = now()
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)
    print(f"{result['status']}: {path}")
    return 0 if result["handoff_ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
