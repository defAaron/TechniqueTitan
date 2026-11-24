"""Build the directed Graphify network from the experiment's milestone table."""

import re
import subprocess
from pathlib import Path

import networkx as nx
from graphify.analyze import god_nodes, surprising_connections
from graphify.build import build_from_json
from graphify.cluster import cluster, score_all
from graphify.export import to_json
from graphify.report import generate

DOCS = Path(__file__).resolve().parent
ROOT = DOCS.parents[1]
PLAN = DOCS / "README.md"
OUTPUT = ROOT / "graphify-out" / "qwen-4b"


def build():
    nodes, edges = {}, []
    plan_path = PLAN.relative_to(ROOT).as_posix()
    for line_number, line in enumerate(PLAN.read_text().splitlines(), 1):
        if not re.match(r"^\| M\d+ \|", line):
            continue
        milestone, title, prerequisites, status, evidence = (
            value.strip() for value in line.strip("|").split("|")
        )
        location = {"source_file": plan_path, "source_location": f"L{line_number}"}
        node_id = milestone.lower()
        if node_id in nodes:
            raise ValueError(f"Duplicate milestone {milestone}")
        nodes[node_id] = dict(id=node_id, label=title, status=status,
                              file_type="concept", **location)
        for prerequisite in prerequisites.split(",") if prerequisites != "—" else ():
            edges.append(dict(source=prerequisite.strip().lower(), target=node_id,
                              relation="unlocks", **location))

        link = re.fullmatch(r"\[([^\]]+)\]\(([^)#]+)(?:#[^)]+)?\)", evidence)
        if not link:
            raise ValueError(f"{milestone} needs a Markdown evidence link")
        evidence_path = (DOCS / link[2]).resolve()
        if not evidence_path.is_file():
            raise FileNotFoundError(evidence_path)
        relative_path = evidence_path.relative_to(ROOT).as_posix()
        evidence_id = f"doc_{relative_path}"
        evidence_title = link[1]
        if evidence_path.suffix.lower() == ".md":
            with evidence_path.open() as document:
                heading = document.readline().strip()
            if heading.startswith("# "):
                evidence_title = heading.removeprefix("# ")
        nodes[evidence_id] = dict(id=evidence_id, label=evidence_title, file_type="document",
                                  source_file=relative_path)
        edges.append(dict(source=node_id, target=evidence_id, relation="references", **location))

    if not nodes:
        raise ValueError("The milestone table is empty")
    for edge in edges:
        if edge["source"] not in nodes or edge["target"] not in nodes:
            raise ValueError(f"Unknown milestone in {edge}")
        edge.update(confidence="EXTRACTED", confidence_score=1.0, weight=1.0)

    graph = build_from_json({"nodes": list(nodes.values()), "edges": edges}, directed=True, root=ROOT)
    if graph.number_of_edges() != len(edges) or not nx.is_directed_acyclic_graph(graph):
        raise ValueError("Milestone dependencies must be preserved and acyclic")

    communities = cluster(graph)
    labels = {key: graph.nodes[group[0]]["label"] for key, group in communities.items()}
    OUTPUT.mkdir(parents=True, exist_ok=True)
    graph_path = OUTPUT / "graph.json"
    # The plan table is authoritative when a milestone is intentionally removed.
    if not to_json(graph, communities, str(graph_path), force=True, community_labels=labels):
        raise RuntimeError(f"Graphify could not write {graph_path}")
    report = generate(
        graph, communities, score_all(graph, communities), labels, god_nodes(graph),
        surprising_connections(graph, communities),
        {"total_files": len({node["source_file"] for node in nodes.values()}), "total_words": 0},
        {"input": 0, "output": 0}, str(ROOT), min_community_size=1,
    )
    (OUTPUT / "GRAPH_REPORT.md").write_text(report)
    subprocess.run(["graphify", "export", "html", "--graph", str(graph_path)], cwd=OUTPUT, check=True)
    print(f"{graph.number_of_nodes()} nodes and {graph.number_of_edges()} edges in {OUTPUT}")


if __name__ == "__main__":
    build()
