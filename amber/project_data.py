"""Load a project's data folder into the shared schemas (docs/DATA.md).

Never loads ground_truth/ (CLAUDE.md rule); only the eval scorer reads that.
"""
import csv
import json
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from amber import config
from amber.schemas import (Activity, Email, LineItem, Person, Project, PurchaseOrderRow,
                           SimEvent, SubmittalRow, Vendor)

_NAME = re.compile(r"^[a-z0-9_]+$")


def project_dir(project: str) -> Path:
    if not _NAME.match(project):  # blocks path traversal via the project name (SECURITY.md §4)
        raise ValueError(f"invalid project name: {project!r}")
    d = config.ROOT / "data" / project
    if not d.is_dir():
        raise FileNotFoundError(f"no data folder for project {project!r}")
    return d


@dataclass
class ProjectData:
    root: Path
    project: Project
    people: list[Person]
    vendors: list[Vendor]
    items: list[LineItem]
    submittals: list[SubmittalRow]
    purchase_orders: list[PurchaseOrderRow]
    activities: list[Activity]
    mailbox: list[Email]

    def documents(self) -> list[Path]:
        return sorted(p for sub in ("specs", "bids", "submittals") for p in (self.root / sub).glob("*.pdf"))


def _json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as f:
        return [{k: (v if v != "" else None) for k, v in row.items()} for row in csv.DictReader(f)]


def load(project: str) -> ProjectData:
    d = project_dir(project)
    activities = []
    for row in _csv(d / "schedule.csv"):
        row["predecessors"] = (row["predecessors"] or "").split(";") if row["predecessors"] else []
        activities.append(Activity(**row))
    return ProjectData(
        root=d,
        project=Project(**_json(d / "project.json")),
        people=[Person(**x) for x in _json(d / "people.json")],
        vendors=[Vendor(**x) for x in _json(d / "vendors.json")],
        items=[LineItem(**x) for x in _json(d / "items.json")],
        submittals=[SubmittalRow(**r) for r in _csv(d / "submittal_log.csv")],
        purchase_orders=[PurchaseOrderRow(**r) for r in _csv(d / "purchase_orders.csv")],
        activities=activities,
        mailbox=[Email(**x) for x in _json(d / "mailbox.json")],
    )


def load_events(project: str, stream: str) -> list[SimEvent]:
    if not _NAME.match(stream.removesuffix(".yaml")):
        raise ValueError(f"invalid event stream name: {stream!r}")
    path = project_dir(project) / "events" / (stream if stream.endswith(".yaml") else stream + ".yaml")
    return [SimEvent(**e) for e in (yaml.safe_load(path.read_text(encoding="utf-8")) or [])]
