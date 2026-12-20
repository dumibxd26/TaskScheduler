"""Strict, single-document input for the user-facing subset of ts.io/v1."""

from graphlib import CycleError, TopologicalSorter
import re

import yaml


PRIORITIES = ("CRITICAL", "REAL_TIME_HIGH", "REAL_TIME_MEDIUM", "BATCH", "BEST_EFFORT")
CLASSES = ("BATCH", "INTERACTIVE", "PIPELINE", "BURST")
EDITABLE = {"priority", "paused", "weight", "deadlineSeconds"}
NAME = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
FIELD = re.compile(r"[a-z][a-z0-9_]{0,62}")


class Invalid(ValueError):
    pass


class _Loader(yaml.SafeLoader):
    depth = 0

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent) or self.depth > 12:
            raise Invalid("Aliases and deeply nested documents are not supported.")
        self.depth += 1
        node = super().compose_node(parent, index)
        self.depth -= 1
        return node

    def construct_mapping(self, node, deep=False):
        result = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node)
            if not isinstance(key, str) or key in result:
                raise Invalid(f"Duplicate or invalid key on line {key_node.start_mark.line + 1}.")
            result[key] = self.construct_object(value_node, deep=deep)
        return result


def parse(data):
    try:
        return yaml.load(data, Loader=_Loader)
    except Invalid:
        raise
    except (yaml.YAMLError, ValueError, TypeError, OverflowError, RecursionError) as error:
        mark = getattr(error, "problem_mark", None)
        location = f" on line {mark.line + 1}" if mark else ""
        raise Invalid(f"Invalid single-document YAML or JSON{location}.") from None


def _object(value, keys, path):
    if not isinstance(value, dict):
        raise Invalid(f"{path} must be an object.")
    extra = value.keys() - keys
    if extra:
        raise Invalid(f"Unknown field {path}.{sorted(extra)[0]}.")
    return value


def check_name(value, path="name"):
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise Invalid(f"{path} must be a lowercase DNS label (1–63 characters).")
    return value


def _settings(spec):
    if spec.get("priority", "BATCH") not in PRIORITIES:
        raise Invalid("Invalid priority. Choose " + ", ".join(PRIORITIES) + ".")
    for field in ("paused", "preemptable"):
        if type(spec.get(field, False)) is not bool:
            raise Invalid(f"{field} must be a boolean.")
    for field, limit in (("weight", 100), ("deadlineSeconds", 2_147_483_647)):
        number = spec.get(field, 1)
        if type(number) is not int or not 1 <= number <= limit:
            raise Invalid(f"{field} must be an integer from 1 to {limit}.")


def validate_patch(changes):
    _object(changes, EDITABLE, "changes")
    if not changes:
        raise Invalid("Supply at least one scheduling field.")
    _settings(changes)
    return changes


def validate(doc, namespace, templates):
    _object(doc, {"apiVersion", "kind", "metadata", "spec"}, "workflow")
    if doc.get("apiVersion") != "ts.io/v1" or doc.get("kind") != "Workflow":
        raise Invalid("Expected a ts.io/v1 Workflow.")
    meta = _object(doc.get("metadata"), {"name", "namespace"}, "metadata")
    check_name(meta.get("name"), "metadata.name")
    if meta.get("namespace", namespace) != namespace:
        raise Invalid("Workflow must target the configured namespace.")
    spec = _object(doc.get("spec"), EDITABLE | {"tasks", "workflowClass", "preemptable", "retryLimit"}, "spec")
    _settings(spec)
    retries = spec.get("retryLimit", 0)
    if type(retries) is not int or not 0 <= retries <= 10:
        raise Invalid("retryLimit must be an integer from 0 to 10.")
    if spec.get("workflowClass", "BATCH") not in CLASSES:
        raise Invalid("Invalid workflowClass. Choose " + ", ".join(CLASSES) + ".")
    tasks = spec.get("tasks")
    if not isinstance(tasks, list) or not 1 <= len(tasks) <= 256:
        raise Invalid("A workflow must have 1–256 tasks.")
    graph = {}
    for i, task in enumerate(tasks):
        _object(task, {"name", "template", "dependsOn"}, f"tasks[{i}]")
        name = check_name(task.get("name"), f"tasks[{i}].name")
        if name in graph:
            raise Invalid(f"Duplicate task: {name}.")
        if not isinstance(task.get("template"), str) or task["template"] not in templates:
            raise Invalid(f"Task {name}: choose an installed TaskTemplate.")
        parents = graph[name] = set()
        edges = task.get("dependsOn", [])
        if not isinstance(edges, list):
            raise Invalid(f"{name}.dependsOn must be a list.")
        for edge in edges:
            _object(edge, {"parent", "dependencyType", "dataFields"}, f"{name}.dependsOn")
            parent = check_name(edge.get("parent"), f"{name}.parent")
            if parent in parents:
                raise Invalid(f"Repeated dependency: {parent} → {name}.")
            parents.add(parent)
            kind = edge.get("dependencyType", "DATA")
            fields = edge.get("dataFields", [])
            if kind not in ("DATA", "EXECUTION") or (kind == "EXECUTION" and fields):
                raise Invalid(f"{name}: choose DATA with optional fields or EXECUTION without fields.")
            if not isinstance(fields, list) or any(
                not isinstance(f, str) or not FIELD.fullmatch(f) for f in fields
            ) or len(fields) != len(set(fields)):
                raise Invalid(f"{name}: dataFields must be unique lowercase output identifiers.")
    for name, parents in graph.items():
        missing = parents - graph.keys()
        if missing:
            raise Invalid(f"{name} depends on missing task {sorted(missing)[0]}.")
    try:
        TopologicalSorter(graph).prepare()
    except CycleError as error:
        raise Invalid("Dependency cycle: " + " → ".join(error.args[1])) from None
    return doc
