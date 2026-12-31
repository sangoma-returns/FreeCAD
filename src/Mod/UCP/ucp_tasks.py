# SPDX-License-Identifier: LGPL-2.1-or-later
"""Snapshot FreeCAD objects on the GUI thread. Only wire_arguments leaves this machine."""

import json
import math
from collections import deque
from graphlib import TopologicalSorter

ORDER = "build-order"
VOLUME = "statistics"
INSPECT = "cad-inspect"


def snapshot(workload, selection):
    if not selection:
        raise ValueError("selection")
    if workload == ORDER:
        return _dependencies(selection)
    if workload == INSPECT:
        if len(selection) > 32:
            raise ValueError("too many parts")
        meshes = []
        size = 4
        for obj in selection:
            # Reject ambiguous instance coordinates instead of testing the wrong placement.
            if (
                obj.Document != selection[0].Document
                or obj.getParentGeoFeatureGroup() is not None
                or obj.isDerivedFrom("App::Link")
                or not obj.isValid()
                or "Touched" in obj.State
                or not hasattr(obj, "Shape")
                or len(obj.Shape.Solids) != 1
                or not obj.Shape.isValid()
            ):
                raise ValueError("select top-level solids")
            vertices, faces = obj.Shape.copy().tessellate(0.05)
            size += 8 + len(vertices) * 24 + len(faces) * 12
            if size > 1048576:
                raise ValueError("geometry too large")
            meshes.append(([(p.x, p.y, p.z) for p in vertices], faces))
        return dict(workload=INSPECT, meshes=meshes, names=[o.Name for o in selection])
    if workload != VOLUME or len(selection) > 1000:
        raise ValueError("workload or size")

    volumes = []
    for obj in selection:
        shape = getattr(obj, "Shape", None)
        if (
            shape is None
            or shape.isNull()
            or not shape.Solids
            or not obj.isValid()
            or "Touched" in obj.State
        ):
            raise ValueError("solid required")
        value = shape.Volume
        if not math.isfinite(value) or value <= 0:
            raise ValueError("volume")
        volumes.append(value)

    # The statistics package accepts integers up to 1,000,000. Use a common
    # decimal step in mm³ and never silently round a small solid down to zero.
    step = 10.0 ** (math.ceil(math.log10(max(volumes))) - 6)
    values = [round(v / step) for v in volumes]
    if not all(1 <= v <= 1_000_000 for v in values):
        raise ValueError("volume range")
    return dict(workload=VOLUME, values=values, step=step)


def _dependencies(selection):
    # Traverse OutList because the wire graph needs direct edges, not just
    # the transitive closure. Use opaque IDs so names stay local.
    pending = deque(selection)
    document = selection[0].Document
    identifiers, labels, graph = {}, {}, {}

    def identify(obj):
        if obj.Document != document:
            raise ValueError("external reference")
        return identifiers.setdefault(obj.Name, str(len(identifiers)))

    edges = 0
    while pending:
        obj = pending.popleft()
        node = identify(obj)
        if node in graph:
            continue
        dependencies = obj.OutList
        edges += len(dependencies)
        if len(graph) >= 5000 or edges > 50000:
            raise ValueError("graph size")
        labels[node] = obj.Name
        graph[node] = list(dict.fromkeys(identify(dep) for dep in dependencies))
        pending.extend(dependencies)
    TopologicalSorter(graph).prepare()  # Reject cycles before making a paid request.
    return dict(workload=ORDER, graph=graph, labels=labels)


def wire_arguments(task):
    if task["workload"] == INSPECT:
        from ucp_v03.geometry import encode

        return dict(
            inputs={},
            files={"parts.bin": encode(task["meshes"])},
            outputFiles=["inspection.json"],
            runtimeLimitMs=60000,
        )
    if task["workload"] == ORDER:
        data = json.dumps(task["graph"], separators=(",", ":")).encode()
        return dict(inputs={}, files={"graph.json": data}, outputFiles=["order.json"])
    if task["workload"] == VOLUME:
        return dict(inputs={"values": task["values"]}, outputFiles=["stats.json"])
    raise ValueError("unknown workload")


def verify(task, reply):
    """Check the worker artifact after DeviceClient validates the receipt and charge."""
    name = "inspection.json" if task["workload"] == INSPECT else wire_arguments(task)["outputFiles"][0]
    data = reply["files"][name]
    size = reply["output"]["bytes"]
    if set(reply["files"]) != {name} or type(size) is not int or size != len(data):
        raise ValueError("attachment")
    if task["workload"] == INSPECT:
        from ucp_v03.geometry import inspection

        return dict(inspection(data, len(task["names"])), names=task["names"])
    result = json.loads(data)
    if task["workload"] == ORDER:
        graph = task["graph"]
        if not isinstance(result, list) or len(result) != len(graph) or set(result) != set(graph):
            raise ValueError("incomplete order")
        seen = set()
        for node in result:
            if not seen.issuperset(graph[node]):
                raise ValueError("dependency order")
            seen.add(node)
        return [task["labels"][node] for node in result]

    values = task["values"]
    expected = dict(count=len(values), total=sum(values), minimum=min(values), maximum=max(values))
    if result != expected or any(type(v) is not int for v in result.values()):
        raise ValueError("invalid statistics")
    return result
