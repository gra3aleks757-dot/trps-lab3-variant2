"""Normalize a documented subset of UML class diagrams and emit source stubs."""

import keyword
import re
from dataclasses import dataclass, field
from xml.etree import ElementTree

IDENTIFIER = r"[A-Za-z][A-Za-z0-9_]*"
CLASS = re.compile(rf"class\s+({IDENTIFIER})(?:\s*\{{)?")
INHERITANCE = re.compile(rf"({IDENTIFIER})\s*<\|--\s*({IDENTIFIER})")
MEMBER = re.compile(rf"[+\-#~]?\s*({IDENTIFIER})(\(\))?\s*:\s*({IDENTIFIER})")
PRIMITIVES = {
    "String": ("str", "String"),
    "Integer": ("int", "int"),
    "Boolean": ("bool", "boolean"),
    "Real": ("float", "double"),
    "void": ("None", "void"),
}
JAVA_OBJECT_METHODS = {
    "getClass",
    "hashCode",
    "toString",
    "clone",
    "finalize",
    "notify",
    "notifyAll",
    "wait",
}
RESERVED_CLASSES = {
    *PRIMITIVES,
    "Object",
    "Class",
    "UnsupportedOperationException",
    "NotImplementedError",
    "str",
    "int",
    "bool",
    "float",
}
JAVA_RESERVED = set(
    "abstract assert boolean break byte case catch char class const continue default do double "
    "else enum extends final finally float for goto if implements import instanceof int interface "
    "long native new package private protected public return short static strictfp super switch "
    "synchronized this throw throws transient try void volatile while true false null var record "
    "sealed permits yield".split()
)


@dataclass
class Member:
    name: str
    type: str
    method: bool


@dataclass
class UmlClass:
    name: str
    members: list[Member] = field(default_factory=list)
    parents: list[str] = field(default_factory=list)


def parse_plantuml(source: str) -> list[UmlClass]:
    classes = []
    inheritance = []
    current = None
    for number, line in enumerate(source.splitlines(), start=1):
        line = line.strip()
        if not line or line in {"@startuml", "@enduml"} or line.startswith("'"):
            continue
        if current is not None:
            if line == "}":
                current = None
                continue
            match = MEMBER.fullmatch(line)
            if match:
                name, method, kind = match.groups()
                current.members.append(Member(name, kind, bool(method)))
                continue
        else:
            match = CLASS.fullmatch(line)
            if match:
                node = UmlClass(match[1])
                classes.append(node)
                if line.endswith("{"):
                    current = node
                continue
            match = INHERITANCE.fullmatch(line)
            if match:
                inheritance.append(match.groups())
                continue
        raise ValueError(f"PlantUML: unsupported declaration at line {number}")
    if current is not None:
        raise ValueError("PlantUML: unclosed class block")
    by_name = {item.name: item for item in classes}
    for parent, child in inheritance:
        if child not in by_name:
            raise ValueError(f"Unknown subclass: {child}")
        by_name[child].parents.append(parent)
    return classes


def local_name(name: str) -> str:
    return name.rsplit("}", 1)[-1]


def xmi_attribute(node: ElementTree.Element, name: str) -> str:
    return next(
        (
            value
            for key, value in node.attrib.items()
            if key.startswith("{") and local_name(key) == name
        ),
        "",
    )


def parse_xmi(source: str) -> list[UmlClass]:
    if re.search(r"<!\s*(DOCTYPE|ENTITY)", source, re.I):
        raise ValueError("XMI: document type and entity declarations are unsupported")
    try:
        root = ElementTree.fromstring(source)
    except ElementTree.ParseError as error:
        raise ValueError(f"Invalid XML: {error}") from error
    elements = list(root.iter())
    ids = {
        xmi_attribute(node, "id"): node.get("name", "")
        for node in elements
        if xmi_attribute(node, "id")
    }

    def member_type(node: ElementTree.Element) -> str:
        value = node.get("type")
        if not value:
            child = next(
                (item for item in node if local_name(item.tag) == "type"), None
            )
            value = (
                child.get("href", "").rsplit("#", 1)[-1] if child is not None else ""
            )
        return ids.get(value, value)

    result = []
    for node in elements:
        if (
            local_name(node.tag) != "Class"
            and xmi_attribute(node, "type") != "uml:Class"
        ):
            continue
        item = UmlClass(node.get("name", ""))
        for child in node:
            tag = local_name(child.tag)
            if tag == "ownedAttribute":
                item.members.append(
                    Member(child.get("name", ""), member_type(child), False)
                )
            elif tag == "ownedOperation":
                params = [p for p in child if local_name(p.tag) == "ownedParameter"]
                if len(params) > 1 or any(
                    p.get("direction") != "return" for p in params
                ):
                    raise ValueError("XMI: only parameterless methods are supported")
                item.members.append(
                    Member(
                        child.get("name", ""),
                        member_type(params[0]) if params else "void",
                        True,
                    )
                )
            elif tag == "generalization":
                parent = child.get("general", "")
                item.parents.append(ids.get(parent, parent))
        result.append(item)
    return result


def import_model(source: str, source_format: str) -> list[UmlClass]:
    classes = parse_xmi(source) if source_format == "xmi" else parse_plantuml(source)
    if not 1 <= len(classes) <= 100:
        raise ValueError("Model must contain between 1 and 100 classes")
    return classes


def identifier(value: str) -> bool:
    return bool(re.fullmatch(IDENTIFIER, value)) and not (
        keyword.iskeyword(value) or value in JAVA_RESERVED
    )


def validate(classes: list[UmlClass]) -> list[str]:
    issues = []
    names = {node.name for node in classes}
    if len({name.casefold() for name in names}) != len(classes):
        issues.append("Duplicate class names, including case-insensitive duplicates")
    by_name = {node.name: node for node in classes}
    for node in classes:
        if not identifier(node.name) or node.name in RESERVED_CLASSES:
            issues.append(f"Invalid or reserved class name: {node.name}")
        if len(node.parents) > 1:
            issues.append(f"{node.name}: only single inheritance is supported")
        for parent in node.parents:
            if parent not in names:
                issues.append(f"{node.name}: unknown superclass {parent}")
        used = set()
        for member in node.members:
            if not identifier(member.name) or member.name in used:
                issues.append(f"{node.name}: invalid or duplicate member {member.name}")
            used.add(member.name)
            if member.type not in names and member.type not in PRIMITIVES:
                issues.append(f"{node.name}.{member.name}: unknown type {member.type}")
            if member.type == "void" and not member.method:
                issues.append(f"{node.name}.{member.name}: field cannot have type void")
        seen = {node.name}
        current = node
        methods = {member.name: member.type for member in node.members if member.method}
        for name in sorted(methods.keys() & JAVA_OBJECT_METHODS):
            issues.append(f"{node.name}.{name}: reserved Java Object method")
        while current.parents and current.parents[0] in by_name:
            name = current.parents[0]
            if name in seen:
                issues.append(f"{node.name}: inheritance cycle")
                break
            seen.add(name)
            current = by_name[name]
            for member in current.members:
                if (
                    member.method
                    and member.name in methods
                    and methods[member.name] != member.type
                ):
                    issues.append(
                        f"{node.name}.{member.name}: return type differs from superclass"
                    )
    return issues


def generate(classes: list[UmlClass], language: str) -> dict[str, str]:
    issues = validate(classes)
    if issues:
        raise ValueError("; ".join(issues))

    if language == "python":
        lines = ["from __future__ import annotations", ""]
        pending = list(classes)
        emitted: set[str] = set()
        while pending:
            node = next(item for item in pending if set(item.parents) <= emitted)
            pending.remove(node)
            emitted.add(node.name)
            bases = f"({node.parents[0]})" if node.parents else ""
            lines.extend(["", f"class {node.name}{bases}:"])
            if not node.members:
                lines.append("    pass")
            for member in node.members:
                mapped = PRIMITIVES.get(member.type, (member.type, member.type))[0]
                if member.method:
                    lines.extend(
                        [
                            f"    def {member.name}(self) -> {mapped}:",
                            "        raise NotImplementedError()",
                        ]
                    )
                else:
                    lines.append(f"    {member.name}: {mapped}")
        return {"model.py": "\n".join(lines) + "\n"}

    files = {}
    for node in classes:
        extends = f" extends {node.parents[0]}" if node.parents else ""
        lines = [f"public class {node.name}{extends} {{"]
        for member in node.members:
            mapped = PRIMITIVES.get(member.type, (member.type, member.type))[1]
            if member.method:
                lines.extend(
                    [
                        f"    public {mapped} {member.name}() {{",
                        "        throw new UnsupportedOperationException();",
                        "    }",
                    ]
                )
            else:
                lines.append(f"    public {mapped} {member.name};")
        files[f"{node.name}.java"] = "\n".join([*lines, "}"]) + "\n"
    return files
