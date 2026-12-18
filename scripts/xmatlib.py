"""Inspect XMAT packages and make scoped changes using the export's own schema."""

import argparse
import copy
import hashlib
import json
from pathlib import Path
import uuid
import xml.etree.ElementTree as ET
import zipfile

KINDS = {
    "StructMetaObject": "CurrentStructTypeInfo",
    "UnionMetaObject": "CurrentUnionTypeInfo",
    "EnumMetaObject": "CurrentEnumTypeInfo",
    "FBMetaObject": "CurrentPOUFbTypeInfo",
}
HIDE = "attribute 'hide'"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def dump(e):
    return ET.tostring(e, encoding="utf-8")


class Library:
    def __init__(self, path):
        self.path = Path(path)
        self.archive = zipfile.is_zipfile(path)
        if self.archive:
            with zipfile.ZipFile(path) as z:
                check(
                    len(set(z.namelist())) == len(z.namelist()), "duplicate ZIP names"
                )
                check(z.testzip() is None, "ZIP checksum failure")
                self.raw = z.read("library.data")
        else:
            self.raw = self.path.read_bytes()
        check(b"<!DOCTYPE" not in self.raw.upper(), "DTD unsupported")
        self.root = ET.fromstring(self.raw)
        self.classes = {}
        self.fields = {}
        for a in self.root.find("types"):
            i = a.get("id")
            self.classes[i] = a.get("name", "").split(".")[-1]
            self.fields[i] = {
                p.get("name"): p.get("id") for p in a.findall("fields/item")
            }
        self.project = self.root.find("b")
        check(self.kind(self.project) == "ProjectLibraryMateObject", "unexpected root")
        self.nodes = {}
        self.folders = {}
        self.unknown = []

        def walk(e, folder):
            k = self.kind(e)
            name = self.get(e, "Name", "")
            if k in KINDS:
                check(
                    name and name.casefold() not in {n.casefold() for n in self.nodes},
                    f"ambiguous type {name}",
                )
                self.nodes[name] = (folder, e)
                return
            children = self.obj(e, "Children")
            if children is not None:
                if e is not self.project:
                    folder = folder + (name,)
                    check(folder not in self.folders, f"ambiguous folder {folder}")
                    self.folders[folder] = e
                for child in children:
                    walk(child, folder)
            elif k not in (
                "LibraryManagerMateObject",
                "LibraryExternalSoFileMateObject",
            ):
                self.unknown.append([k, name])

        walk(self.project, ())
        self.original = {e: dump(e) for _, e in self.nodes.values()}

    def kind(self, e):
        return self.classes[e.get("t")]

    def prop(self, e, key):
        i = self.fields[e.get("t")].get(key)
        return None if i is None else e.find(f'p[@f="{i}"]')

    def obj(self, e, key):
        p = self.prop(e, key)
        return p[0] if p is not None and len(p) else None

    def count(self, e, key):
        obj = self.obj(e, key)
        return 0 if obj is None else len(obj)

    def get(self, e, key, default=None):
        p = self.prop(e, key)
        if p is None:
            return default
        if len(p) and p[0].tag == "a":
            p = p[0]
        return p.get("v", default)

    def put(self, e, key, value):
        p = self.prop(e, key)
        check(p is not None, f"unknown field {key}")
        if len(p) and p[0].tag == "a":
            p = p[0]
        check(not len(p) and isinstance(value, (str, int)), f"not scalar {key}")
        if p.get("t") == "d":
            p.set("t", "y")
        p.set("v", str(value))

    def info(self, e):
        return self.obj(e, KINDS[self.kind(e)])

    def collection(self, e):
        return self.obj(self.info(e), "_memberCollection")

    def members(self, e):
        return self.obj(self.collection(e), "_members")

    def describe(self, name):
        folder, e = self.nodes[name]
        info = self.info(e)
        c = self.collection(e)

        def read(a, keys):
            return {
                k: self.get(a, k) for k in keys.split() if self.prop(a, k) is not None
            }

        data = dict(
            path="/".join(folder),
            kind=self.kind(e).removesuffix("MetaObject"),
            Id=self.get(e, "Id"),
        )
        data.update(
            read(
                info,
                "TypeName Namespace InternalTypeId UnderlyingTypeName TypeAttribute TypeComment ExternalSoFilePath ExternalSoFunctionName IsExternalSoRuntimeProvided",
            )
        )
        data.update(read(c, "ParentID IsError ErrorMessage"))
        data["implicit_count"] = self.count(c, "_implicitMembers")
        source = self.obj(info, "SourceObject")
        if source is not None:
            data["source"] = dict(
                kind=self.kind(source), **read(source, "Title TextSource")
            )
        rows = []
        for m in self.members(e):
            row = read(
                m,
                "MemberName MemberTypeName MemberCategory Value InitialValue Address MemberId MemberTypeId UIMemberIndex Comment Attribute IsMustAssignedValue Keep Constant NetworkState IsImplicit",
            )
            attr = self.obj(m, "AttributeObject")
            if attr is not None:
                row.update(read(attr, "IsHidden RawText"))
            row["cached"] = self.count(m, "CurrentTypeMembers")
            rows.append(row)
        data["members"] = sorted(rows, key=lambda m: int(m["UIMemberIndex"]))
        return data

    def report(self):
        files = {}
        if self.archive:
            with zipfile.ZipFile(self.path) as z:
                for n in z.namelist():
                    files[n] = hashlib.sha256(z.read(n)).hexdigest()
        return dict(
            project={
                k: self.get(self.project, k)
                for k in "Name Id Version LibraryKind DefaultNamespace Description".split()
            },
            files=files,
            other_nodes=self.unknown,
            types={n: self.describe(n) for n in self.nodes},
        )

    def save(self, out, changes):
        """changes maps a disjoint set of old XML byte sequences to new elements."""
        out = Path(out)
        raw = self.raw
        for before, e in changes.items():
            check(
                raw.count(before) == 1, "cannot isolate node losslessly, use IDE export"
            )
            raw = raw.replace(before, dump(e), 1)
        check(
            dump(ET.fromstring(raw)) == dump(self.root),
            "untracked edits or overlapping replacements",
        )
        check(raw != self.raw, "no changes")
        if self.archive:
            with zipfile.ZipFile(self.path) as z, zipfile.ZipFile(out, "x") as dest:
                dest.comment = z.comment
                for f in z.infolist():
                    dest.writestr(
                        copy.copy(f), raw if f.filename == "library.data" else z.read(f)
                    )
        else:
            with out.open("xb") as dest:
                dest.write(raw)

    def edit(self, actions, out):
        check(isinstance(actions, list) and actions, "expected nonempty JSON list")
        for a in actions:
            name = a["type"]
            _, node = self.nodes[name]
            info = self.info(node)
            key = a["field"]
            value = a["value"]
            check(isinstance(value, str), "use strings including for IEC literals")
            if "member" not in a:
                check(
                    key
                    in (
                        "TypeComment",
                        "TypeAttribute",
                        "ExternalSoFilePath",
                        "ExternalSoFunctionName",
                    ),
                    key,
                )
                if key == "TypeAttribute":
                    check(
                        value in ("", HIDE)
                        and self.get(info, key, "") in ("", HIDE, "{" + HIDE + "}"),
                        "compound attribute",
                    )
                self.put(info, key, value)
                continue
            items = [
                m
                for m in self.members(node)
                if self.get(m, "MemberName") == a["member"]
            ]
            check(len(items) == 1, f"unknown/ambiguous member {a['member']}")
            m = items[0]
            mid = self.get(m, "MemberId")
            check(mid and key in ("Comment", "InitialValue", "Attribute"), key)
            # IDE caches can have fresh member IDs even for the same declaration.
            targets = [m]
            for owner in self.project.iter("b"):
                if self.get(owner, "MemberTypeName") != name:
                    continue
                cache = self.obj(owner, "CurrentTypeMembers")
                if cache is None or not len(cache):
                    continue
                check(
                    self.get(owner, "MemberTypeId")
                    in (None, "", self.get(info, "InternalTypeId")),
                    "conflicting type reference",
                )
                matches = [
                    child
                    for child in cache
                    if self.get(child, "MemberName") == a["member"]
                ]
                check(len(matches) == 1, "stale cached fields")
                check(
                    self.get(matches[0], key, "") == self.get(m, key, ""),
                    "cached override differs, review in IDE",
                )
                targets.extend(matches)
            for ref in targets:
                if key == "Attribute":
                    check(
                        value in ("", HIDE)
                        and self.get(ref, key, "") in ("", HIDE, "{" + HIDE + "}"),
                        "compound attribute",
                    )
                    att = self.obj(ref, "AttributeObject")
                    self.put(att, "RawText", value)
                    self.put(att, "IsHidden", bool(value))
                self.put(ref, key, value)
        self.save(out, {old: e for e, old in self.original.items() if old != dump(e)})


def append_private(lib, fb, field, example, comment):
    """Append a scalar private VAR to one FB using a scalar FBMemberInfo exemplar."""
    _, e = lib.nodes[fb]
    rows = lib.members(e)
    check(
        lib.kind(e) == "FBMetaObject"
        and all(lib.get(m, "MemberName").casefold() != field.casefold() for m in rows),
        "not FB or duplicate",
    )
    check(
        lib.kind(example) == "FBMemberInfo"
        and lib.get(example, "MemberTypeId").isdigit()
        and not lib.count(example, "CurrentTypeMembers"),
        "need built-in scalar",
    )
    check(
        not lib.get(example, "InitialValue") and not lib.get(example, "Address"),
        "select a blank scalar",
    )
    check(
        not any(
            lib.get(x, "MemberTypeId") == lib.get(lib.info(e), "InternalTypeId")
            for x in lib.project.iter("b")
        ),
        "FB has cached users",
    )
    m = copy.deepcopy(example)
    for k, v in dict(
        MemberId=uuid.uuid4().hex,
        MemberName=field,
        MemberCategory="VAR",
        UIMemberIndex=1
        + max((int(lib.get(i, "UIMemberIndex")) for i in rows), default=-1),
        IsMustAssignedValue=False,
        Constant=False,
        Keep=False,
        IsImplicit=False,
        Comment=comment,
        Attribute=HIDE,
    ).items():
        lib.put(m, k, v)
    attr = lib.obj(m, "AttributeObject")
    lib.put(attr, "RawText", HIDE)
    lib.put(attr, "IsHidden", True)
    rows.append(m)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package")
    parser.add_argument("--type", help="show a single data type or FB")
    parser.add_argument("--edit", help="JSON list of scalar edits")
    parser.add_argument("--out", help="new package path, must not exist")
    args = parser.parse_args()
    lib = Library(args.package)
    if args.edit or args.out:
        check(args.edit and args.out and not args.type, "use --edit and --out together")
        lib.edit(json.loads(Path(args.edit).read_text(encoding="utf-8")), args.out)
        lib = Library(args.out)
    print(
        json.dumps(
            lib.describe(args.type) if args.type else lib.report(),
            ensure_ascii=False,
            indent=2,
        )
    )
