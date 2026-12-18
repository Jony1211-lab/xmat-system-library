"""Export a configuration subtree as JSON, or populate it from a reviewed JSON file."""

import argparse
from copy import deepcopy
import json
from pathlib import Path
import re
import uuid
import xml.etree.ElementTree as ET
from xmatlib import Library, HIDE, check, dump


def guid():
    return str(uuid.uuid4())


def folder(lib, name):
    matches = [path for path in lib.folders if path[-1] == name]
    check(len(matches) == 1, "need unique existing configuration folder")
    return matches[0]


def export(lib, path):
    result = {}
    for n, (where, e) in lib.nodes.items():
        if where[: len(path)] != path:
            continue
        d = lib.describe(n)
        check(
            len(where) == len(path) + 1 and d["kind"] in ("Enum", "Struct", "Union"),
            "need one subgroup per data type",
        )
        check(d["TypeAttribute"] == HIDE and not d["implicit_count"], n)
        rows = []
        for m in d["members"]:
            check(
                not m.get("Address")
                and not m.get("Attribute")
                and m.get("IsImplicit") != "True",
                n,
            )
            rows.append(
                [
                    m["MemberName"],
                    m.get("Value", m["MemberTypeName"]),
                    m["Comment"],
                    m.get("InitialValue"),
                ]
            )
        result[n] = dict(
            group=where[-1],
            kind=d["kind"],
            base=d.get("ParentID") or d.get("UnderlyingTypeName") or "",
            comment=d["TypeComment"],
            rows=rows,
        )
    return dict(library=lib.get(lib.project, "Name"), folder=path[-1], types=result)


def array(lib, dest, field, upper, prototype, previous):
    check(
        prototype is not None and 0 <= upper < 65536,
        "need fixed BYTE array sample or smaller array",
    )
    aid = guid()
    if previous is not None and len(previous):
        aid = lib.get(lib.obj(previous[0], "ParentTypeInfo"), "InternalTypeId")
    for j in range(upper + 1):
        present = previous is not None and j < len(previous)
        a = deepcopy(previous[j] if present else prototype)
        parent = lib.obj(a, "ParentTypeInfo")
        dim = lib.obj(parent, "Dimensions")
        check(len(dim) == 1, "multidimensional array unsupported")
        lib.put(dim[0], "LowerBound", 0)
        lib.put(dim[0], "UpperBound", upper)
        lib.put(parent, "InternalTypeId", aid)
        if not present:
            lib.put(a, "MemberId", uuid.uuid4().hex)
            lib.put(a, "MemberTypeId", guid())
        lib.put(a, "MemberName", f"{field}[{j}]")
        dest.append(a)


def apply(lib, spec, out):
    check(spec["library"] == lib.get(lib.project, "Name"), "wrong library")
    path = folder(lib, spec["folder"])
    root = lib.folders[path]
    old = dump(root)
    types = spec["types"]
    check(
        types and len({n.casefold() for n in types}) == len(types),
        "empty or duplicate types",
    )
    known = {n: e for n, (where, e) in lib.nodes.items() if where[: len(path)] == path}
    check(known.keys() <= types.keys(), "keep existing types, no implicit deletion")
    for n, (where, e) in lib.nodes.items():
        if n not in known:
            check(n.casefold() not in {x.casefold() for x in types}, "conflicting name")
            for m in e.iter("b"):
                check(
                    lib.get(m, "MemberTypeName") not in known,
                    "external cached dependency, refresh via IDE",
                )
    groups = {p[-1]: e for p, e in lib.folders.items() if p[:-1] == path}
    check(
        groups and len(groups) == len(lib.obj(root, "Children")),
        "need existing subgroup sample",
    )
    templates = {}
    members = {}
    bases = set()
    for n, e in known.items():
        d = lib.describe(n)
        kind = d["kind"]
        check(
            kind in ("Struct", "Union", "Enum")
            and not d["implicit_count"]
            and d["TypeAttribute"] == HIDE
            and d["IsError"] != "True",
            n,
        )
        templates[kind] = e
        if kind == "Struct":
            bases.add(d["ParentID"])
        for m in lib.members(e):
            check(
                not lib.get(m, "Address")
                and not lib.get(m, "Attribute")
                and lib.get(m, "IsImplicit") != "True",
                "special member metadata",
            )
            members.setdefault(kind, m)
    primitive = {}
    proto = None
    for m in lib.project.iter("b"):
        ref = lib.get(m, "MemberTypeId", "")
        t = lib.get(m, "MemberTypeName")
        if ref.isdigit():
            check(primitive.setdefault(t, ref) == ref, f"inconsistent type id {t}")
        if (
            lib.kind(m) == "ArrayElementMemberInfo"
            and t == "BYTE"
            and not lib.get(m, "InitialValue")
            and not lib.get(m, "Comment")
        ):
            proto = m
    objs = {}
    typeids = {}
    for n, d in types.items():
        kind = d["kind"]
        check(
            kind in members and n not in primitive,
            f"{n}: need a populated {kind} sample",
        )
        e = deepcopy(known.get(n, templates[kind]))
        check(lib.kind(e) == kind + "MetaObject", n)
        info = lib.info(e)
        if n not in known:
            lib.put(e, "Id", guid())
            lib.put(info, "InternalTypeId", guid())
        lib.put(e, "Name", n)
        lib.put(info, "TypeName", n)
        lib.put(info, "TypeComment", d["comment"] or "")
        lib.put(info, "TypeAttribute", HIDE)
        if kind == "Struct":
            check(d["base"] in bases, "missing base sample")
            lib.put(lib.collection(e), "ParentID", d["base"])
        if kind == "Enum":
            check(d["base"] in primitive, "unknown enum base")
            lib.put(info, "UnderlyingTypeName", d["base"])
        objs[n] = e
        typeids[n] = lib.get(info, "InternalTypeId")
        del lib.members(e)[:]

    done = set()
    pending = set()

    def fill(n):
        if n in done:
            return
        check(n not in pending, "recursive value type")
        pending.add(n)
        d = types[n]
        kind = d["kind"]
        oldrows = (
            {lib.get(m, "MemberName"): m for m in lib.members(known[n])}
            if n in known
            else {}
        )
        fields = [r[0] for r in d["rows"]]
        check(
            fields
            and len(fields) == len({s.casefold() for s in fields})
            and oldrows.keys() <= set(fields),
            f"{n}: duplicate, empty or removed member",
        )
        for i, (field, t, comment, initial) in enumerate(d["rows"]):
            check(
                isinstance(t, str) and field.casefold() != "diagsourceid",
                "inherit diagnostic ID, use strings",
            )
            m = deepcopy(oldrows.get(field, members[kind]))
            if field not in oldrows:
                lib.put(m, "MemberId", uuid.uuid4().hex)
            lib.put(m, "MemberName", field)
            lib.put(m, "UIMemberIndex", i)
            lib.put(m, "Comment", comment or "")
            if kind == "Enum":
                lib.put(m, "Value", int(t))
            else:
                if kind == "Struct":
                    if initial is None:
                        a = lib.prop(m, "InitialValue")
                        a.attrib.pop("v", None)
                        a.set("t", "d")
                    else:
                        lib.put(m, "InitialValue", initial)
                dest = lib.obj(m, "CurrentTypeMembers")
                check(dest is not None, "need member with cached list")
                prev = (
                    deepcopy(dest)
                    if field in oldrows and t == lib.get(m, "MemberTypeName")
                    else None
                )
                del dest[:]
                ref = primitive.get(t, typeids.get(t))
                if t in types:
                    fill(t)
                    for child in lib.members(objs[t]):
                        cached = deepcopy(child)
                        if (
                            types[t]["kind"] == "Enum"
                            and lib.obj(cached, "CurrentTypeMembers") is None
                        ):
                            p = lib.prop(cached, "CurrentTypeMembers")
                            p.attrib.pop("t", None)
                            ET.SubElement(p, "e", t=dest.get("t"))
                        dest.append(cached)
                elif not ref:
                    match = re.fullmatch(r"ARRAY\[0\.\.(\d+)\] OF BYTE", t)
                    if match:
                        array(lib, dest, field, int(match[1]), proto, prev)
                    else:
                        check(
                            t.startswith("POINTER TO ")
                            and t[11:] in (set(types) | set(primitive)),
                            f"unsupported {t}",
                        )
                    ref = lib.get(m, "MemberTypeId") if prev is not None else guid()
                lib.put(m, "MemberTypeName", t)
                lib.put(m, "MemberTypeId", ref)
            lib.members(objs[n]).append(m)
        pending.remove(n)
        done.add(n)

    for n in types:
        fill(n)
    for group in groups.values():
        children = lib.obj(group, "Children")
        check(
            all(lib.get(e, "Name") in known for e in children), "unknown folder content"
        )
        del children[:]
    for n, d in types.items():
        group = d["group"]
        if group not in groups:
            g = deepcopy(next(iter(groups.values())))
            del lib.obj(g, "Children")[:]
            lib.put(g, "Id", guid())
            lib.put(g, "Name", group)
            groups[group] = g
            lib.obj(root, "Children").append(g)
        lib.obj(groups[group], "Children").append(objs[n])
    lib.save(out, {old: root})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package")
    parser.add_argument("--folder", default="Config")
    parser.add_argument("--apply", help="reviewed complete JSON spec")
    parser.add_argument("--out", help="new archive")
    args = parser.parse_args()
    lib = Library(args.package)
    if args.apply or args.out:
        check(args.apply and args.out, "use --apply with --out")
        apply(lib, json.loads(Path(args.apply).read_text(encoding="utf-8")), args.out)
    else:
        print(
            json.dumps(
                export(lib, folder(lib, args.folder)), ensure_ascii=False, indent=2
            )
        )
