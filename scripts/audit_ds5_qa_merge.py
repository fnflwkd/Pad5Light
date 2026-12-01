"""Read-only three-source evidence for the DS5Light QA134 integration.

The QA repository has a separate imported root. Public HEAD is a *content
comparison reference*, never a fabricated Git merge base. Raw bytes and CRLF/LF
equivalence are recorded separately. Run after integration to refresh current
fingerprints; the pre-edit ZIP and its manifest are never overwritten here.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = "da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd"
QA = "64b77a57030bb89b42beb09fd3260bfd6acd7a8b"
QA_IMPORT = "b5eb353ab71e4e6c45ca3c367482b499e53fb50f"


def digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def normalized(data):
    if data is None:
        return None
    # Some vendor C headers are not UTF-8. CRLF equivalence is byte-based and
    # does not convert their encoding. Binary data with NUL remains exact.
    return data.replace(b"\r\n", b"\n") if b"\0" not in data else data


def git(root, *args, required=True):
    result = subprocess.run(["git", *args], cwd=root, capture_output=True)
    if required and result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace"))
    return result


def tree(root, revision):
    """Read raw Git blobs in one batch; archive can apply checkout filters."""
    listing = git(root, "ls-tree", "-rz", revision).stdout
    entries = []
    for entry in listing.rstrip(b"\0").split(b"\0"):
        metadata, name = entry.split(b"\t", 1)
        mode, kind, oid = metadata.split()
        if kind == b"blob":
            entries.append((name.decode(), oid))
    result = subprocess.run(["git", "cat-file", "--batch"], cwd=root,
                            input=b"".join(oid + b"\n" for _, oid in entries),
                            capture_output=True, check=True)
    stream = io.BytesIO(result.stdout)
    files = {}
    for name, oid in entries:
        actual, kind, size = stream.readline().split()
        if actual != oid or kind != b"blob":
            raise RuntimeError("Unexpected Git batch object")
        files[name] = stream.read(int(size))
        if stream.read(1) != b"\n":
            raise RuntimeError("Malformed Git batch separator")
    return files


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--qa-root", type=Path,
                        default=Path("E:/work/DS5Light-1.3.4-qa-20261201/source"))
    parser.add_argument("--report", type=Path,
                        default=ROOT / "reports/ds5-qa-integration/comparison.json")
    args = parser.parse_args()
    source = args.qa_root.resolve()
    reports = ROOT / "reports/ds5-qa-integration"
    before = load(reports / "integrated-before.json")
    before_zip = reports / "integrated-before.zip"
    if digest(before_zip.read_bytes()) != before["archive_sha256"]:
        raise RuntimeError("Pre-edit archive fingerprint changed")
    manifest_path = source / "reports/qa-134-final/final-source-manifest.json"
    receipt_path = source / "reports/qa-134-final/build-verification.json"
    delivery = load(source / "reports/qa-134-final/delivery.json")
    manifest = load(manifest_path)
    receipt = load(receipt_path)
    failures = []
    for name, expected in (("source_manifest", manifest_path), ("build_receipt", receipt_path)):
        if digest(expected.read_bytes()) != delivery[name]["sha256"]:
            failures.append(f"QA delivery reference: {name}")
    for name in ("exe", "portable", "source"):
        if digest((source / delivery[name]["path"]).read_bytes()) != delivery[name]["sha256"]:
            failures.append(f"QA artifact: {name}")
    for category, files in (("tracked", manifest["files"]), ("inventory", receipt["source_sha256"])):
        for path, expected in files.items():
            candidate = source / path
            if not candidate.is_file() or digest(candidate.read_bytes()) != expected:
                failures.append(f"QA {category}: {path}")
    inventory_sha = digest(json.dumps(receipt["source_sha256"], sort_keys=True,
                                      separators=(",", ":")).encode())
    if inventory_sha != delivery["source_inventory_sha256"]:
        failures.append("QA inventory aggregate")
    qa_head = git(source, "rev-parse", "HEAD").stdout.decode().strip()
    roots = git(source, "rev-list", "--max-parents=0", "HEAD").stdout.decode().splitlines()
    public_exists_in_qa = git(source, "cat-file", "-e", PUBLIC + "^{commit}", required=False).returncode == 0
    if qa_head != QA or manifest["commit"] != QA or delivery["source_commit"] != QA:
        failures.append("QA final commit")
    tracked = set(git(source, "ls-files", "-z").stdout.decode().rstrip("\0").split("\0"))
    if tracked != set(manifest["files"]):
        failures.append("QA tracked inventory membership")
    public_files = tree(ROOT, PUBLIC)
    imported_files = tree(source, QA_IMPORT)
    rows = []
    with zipfile.ZipFile(before_zip) as archive:
        for path in sorted(set(public_files) | set(manifest["files"]) | set(before["files"])):
            public = public_files.get(path)
            qa = (source / path).read_bytes() if path in manifest["files"] else None
            integrated = archive.read(path) if path in before["files"] else None
            current = (ROOT / path).read_bytes() if (ROOT / path).is_file() else None
            if integrated is not None and digest(integrated) != before["files"][path]:
                failures.append("Before archive entry: " + path)
            imported = imported_files.get(path)
            qa_delta = normalized(qa) != normalized(public)
            local_delta = normalized(integrated) != normalized(public)
            if qa is None and public is None:
                relation = "integration_only"
            elif not qa_delta and not local_delta:
                relation = "unchanged_content"
            elif not qa_delta:
                relation = "integration_delta_only"
            elif not local_delta:
                relation = "qa_delta_only"
            elif normalized(qa) == normalized(integrated):
                relation = "same_content_delta"
            else:
                relation = "both_changed_review_required"
            rows.append({"path": path, "relation": relation,
                         "public_sha256": digest(public), "qa_import_sha256": digest(imported),
                         "qa_final_sha256": digest(qa), "integrated_before_sha256": digest(integrated),
                         "qa_delivered_inventory_sha256": receipt["source_sha256"].get(path),
                         "integrated_current_sha256": digest(current),
                         "qa_vs_public_content_changed": qa_delta,
                         "qa_vs_import_content_changed": normalized(qa) != normalized(imported),
                         "integrated_vs_public_content_changed": local_delta,
                         "current_equals_qa_raw": current is not None and current == qa,
                         "current_equals_qa_content": current is not None and normalized(current) == normalized(qa)})
    result = {"passed": not failures, "failures": failures,
              "ancestry": {"public_content_reference": PUBLIC, "qa_final_commit": qa_head,
                           "qa_roots": roots, "public_commit_present_in_qa_repository": public_exists_in_qa,
                           "genuine_common_git_ancestor_established": False,
                           "method": "Preserved public content / QA imported baseline and final / pre-edit integrated raw bytes; no synthetic ancestry"},
              "verified": {"qa_tracked_files": len(manifest["files"]),
                           "qa_source_inventory_files": len(receipt["source_sha256"]),
                           "qa_source_inventory_sha256": inventory_sha,
                           "qa_delivery_sha256": digest((source / "reports/qa-134-final/delivery.json").read_bytes()),
                           "integrated_before_files": len(before["files"]),
                           "integrated_before_archive_sha256": before["archive_sha256"]},
              "counts": {relation: sum(row["relation"] == relation for row in rows)
                         for relation in sorted({row["relation"] for row in rows})},
              "files": rows}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: result[key] for key in ("passed", "failures", "ancestry", "verified", "counts")}, indent=2))
    raise SystemExit(0 if not failures else 1)


if __name__ == "__main__":
    main()
