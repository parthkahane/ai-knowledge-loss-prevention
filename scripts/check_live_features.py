"""Run opt-in live checks in separate temporary Qdrant/Neo4j namespaces."""
import os
import subprocess
import sys
import uuid

from backend import graph, retrieval

CASES = [
    ("Retrieval and source replacement", "EDI_REAL_RETRIEVAL_TEST", "tests.test_retrieval_live"),
    ("RAG answer and citation", "EDI_REAL_ASSISTANT_TEST", "tests.test_assistant_live"),
    ("Graph evidence retirement", "EDI_REAL_GRAPH_TEST", "tests.test_graph_live"),
    ("Automatic graph updates", "EDI_REAL_AUTO_GRAPH_TEST", "tests.test_auto_graph_sync_live"),
    ("Automatic browser uploads", "EDI_REAL_UPLOAD_TEST", "tests.test_upload_processing_live"),
    ("Continuous folder watcher", "EDI_REAL_WATCHER_TEST", "tests.test_auto_watcher_live"),
    ("Atlas examiner workflow", "EDI_REAL_EXAM_TEST", "tests.test_exam_live"),
    ("Topic graph and review", "EDI_TEST_NEO4J", "tests.test_context_graph_integration"),
]


def main():
    failures = []
    for label, flag, module in CASES:
        suffix = uuid.uuid4().hex
        collection = "edi_feature_check_" + suffix
        namespace = "edi_feature_check_" + suffix
        names = [item["name"] for item in retrieval.qdrant("/collections")["result"]["collections"]]
        if collection in names:
            raise RuntimeError("Temporary collection already exists")
        size = len(retrieval.embed(["temporary test passage"])[0])
        retrieval.qdrant(f"/collections/{collection}", "PUT", {"vectors": {"size": size, "distance": "Cosine"}})
        print(f"\n=== {label} ===", flush=True)
        try:
            env = {**os.environ, "EDI_QDRANT_COLLECTION": collection, "EDI_GRAPH_NAMESPACE": namespace, flag: "1"}
            result = subprocess.run([sys.executable, "-m", "unittest", "-v", module], env=env, timeout=600)
            if result.returncode:
                failures.append(label)
        except subprocess.TimeoutExpired:
            failures.append(label + " (timeout)")
        finally:
            graph.execute([{"statement": "MATCH (n {namespace:$ns}) DETACH DELETE n", "parameters": {"ns": namespace}}])
            retrieval.qdrant(f"/collections/{collection}", "DELETE")
    print("\nFailed checks: " + (", ".join(failures) if failures else "none"), flush=True)
    return bool(failures)


if __name__ == "__main__":
    sys.exit(main())
