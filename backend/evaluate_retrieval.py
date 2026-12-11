"""Evaluate retrieval with fictional fixtures and a uniquely named temporary collection."""
import argparse
import json
import os
import sys
import tempfile
import uuid
from pathlib import Path

from backend import retrieval, sources

ROOT = Path(__file__).resolve().parent.parent


def evaluate(cases, search):
    rows = []
    for case in cases:
        hits = search(case["question"])
        filenames = [hit["filename"] for hit in hits]
        rows.append({"question": case["question"], "expected_filename": case["expected_filename"],
                     "returned": filenames, "top1": bool(filenames and filenames[0] == case["expected_filename"]),
                     "top3": case["expected_filename"] in filenames[:3]})
    return {"queries": len(rows), "top1_correct": sum(row["top1"] for row in rows),
            "top3_correct": sum(row["top3"] for row in rows), "results": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=ROOT / "data/evaluation/retrieval.json")
    args = parser.parse_args()
    original_collection = retrieval.COLLECTION
    original_db = os.environ.get("EDI_SQLITE_PATH")
    collection = "edi_eval_" + uuid.uuid4().hex
    created = False
    try:
        cases = json.loads(args.cases.read_text(encoding="utf-8"))
        existing = retrieval.qdrant("/collections")["result"]["collections"]
        if any(item["name"] == collection for item in existing):
            raise RuntimeError("Temporary collection already exists; evaluation stopped")
        with tempfile.TemporaryDirectory(prefix="edi-retrieval-eval.") as directory:
            os.environ["EDI_SQLITE_PATH"] = str(Path(directory) / "evaluation.sqlite3")
            retrieval.COLLECTION = collection
            for path in sorted((ROOT / "data/demo/initial").iterdir()):
                sources.ingest("Atlas", "evaluation:" + path.name, path.name, path.read_bytes())
            dimension = len(retrieval.embed(["temporary evaluation passage"])[0])
            # Create explicitly so cleanup only removes a collection this run created.
            retrieval.qdrant(f"/collections/{collection}", "PUT", {"vectors": {"size": dimension, "distance": "Cosine"}})
            created = True
            retrieval.index_project("Atlas")
            report = evaluate(cases, lambda question: retrieval.search("Atlas", question, 3))
            print(json.dumps(report, indent=2, ensure_ascii=False))
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        parser.exit(1, f"Retrieval evaluation failed: {exc}\n")
    finally:
        retrieval.COLLECTION = original_collection
        if original_db is None:
            os.environ.pop("EDI_SQLITE_PATH", None)
        else:
            os.environ["EDI_SQLITE_PATH"] = original_db
        if created:
            try:
                names = [item["name"] for item in retrieval.qdrant("/collections")["result"]["collections"]]
                if collection in names:
                    retrieval.qdrant(f"/collections/{collection}", "DELETE")
            except (RuntimeError, KeyError):
                print(f"Could not remove temporary evaluation collection {collection}; see Qdrant status.", file=sys.stderr)


if __name__ == "__main__":
    main()
