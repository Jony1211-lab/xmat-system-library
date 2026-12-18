"""Compare XMAT natural 64-bit layouts against DWARF without loading the library."""

import argparse
from functools import lru_cache
import io
import json
from pathlib import Path
import re
import zipfile
from elftools.elf.elffile import ELFFile
from xmatlib import HIDE, Library, check

WIDTH = {
    t: w
    for w, ts in [
        (1, "BOOL BYTE USINT SINT"),
        (2, "INT UINT WORD"),
        (4, "DINT UDINT DWORD REAL"),
        (8, "ULINT LINT LWORD LREAL"),
    ]
    for t in ts.split()
}


def align(n, a):
    return (n + a - 1) // a * a


def layout_for(types, p):
    @lru_cache(None)
    def layout(name):
        if name in WIDTH:
            return WIDTH[name], WIDTH[name], []
        if name.startswith("POINTER TO "):
            return 8, 8, []
        if name in p.get("special", {}):
            return (*p["special"][name], [])
        m = re.fullmatch(r"ARRAY\s*\[(-?\d+)\.\.(-?\d+)\]\s+OF\s+(.+)", name)
        if m:
            count = int(m[2]) - int(m[1]) + 1
            check(count > 0, name)
            w, a, _ = layout(m[3])
            return w * count, a, []
        d = types[name]
        if d["kind"] == "Enum":
            return layout(d["UnderlyingTypeName"])
        parent = d.get("ParentID")
        fields = list(p["bases"][parent]) if parent else []
        for row in d["members"]:
            t = row["MemberTypeName"]
            if row.get("MemberCategory") == "VAR_IN_OUT":
                t = "POINTER TO " + t
            fields.append((row["MemberName"], t))
        size, alignment = 0, 1
        slots = []
        for field, t in fields:
            w, a, _ = layout(t)
            off = 0 if d["kind"] == "Union" else align(size, a)
            size = max(size, off + w)
            alignment = max(alignment, a)
            slots.append((p.get("fields", {}).get(name, {}).get(field, field), off, w))
        return align(size, alignment), alignment, slots

    return layout


def attr(d, k, default=None):
    a = d.attributes.get("DW_AT_" + k)
    if a is None:
        return default
    return a.value.decode() if isinstance(a.value, bytes) else a.value


def base(d):
    return d.get_DIE_from_attribute("DW_AT_type")


def bare(d):
    while d.tag in (
        "DW_TAG_typedef",
        "DW_TAG_const_type",
        "DW_TAG_volatile_type",
        "DW_TAG_restrict_type",
    ):
        d = base(d)
    return d


def width(d):
    d = bare(d)
    if d.tag == "DW_TAG_pointer_type":
        return d.cu["address_size"]
    if d.tag == "DW_TAG_array_type":
        w = width(base(d))
        for sub in d.iter_children():
            if sub.tag != "DW_TAG_subrange_type":
                continue
            count = attr(sub, "count")
            if count is None:
                count = attr(sub, "upper_bound") - attr(sub, "lower_bound", 0) + 1
            w *= count
        return w
    return attr(d, "byte_size")


def describe(d, parts):
    d = bare(d)
    for part in parts:
        m = next(
            m
            for m in d.iter_children()
            if m.tag == "DW_TAG_member" and attr(m, "name") == part
        )
        d = bare(base(m))
    slots = []
    for m in d.iter_children():
        if m.tag == "DW_TAG_enumerator":
            slots.append((attr(m, "name"), attr(m, "const_value")))
        if m.tag == "DW_TAG_member":
            check(attr(m, "bit_size") is None, "bit fields unsupported")
            slots.append(
                (attr(m, "name"), attr(m, "data_member_location", 0), width(base(m)))
            )
    return d.tag, width(d), slots


def expected(name, d, p, layout):
    size, _, slots = layout(name)
    if d["kind"] == "Enum":
        prefix = p.get("enum_prefix", {}).get(name, "")
        slots = []
        for m in d["members"]:
            k = m["MemberName"]
            k = p.get("fields", {}).get(name, {}).get(k, k)
            slots.append((prefix + k, int(m["Value"])))
        slots.sort()
    return (
        {"Enum": "DW_TAG_enumeration_type", "Union": "DW_TAG_union_type"}.get(
            d["kind"], "DW_TAG_structure_type"
        ),
        size,
        slots,
    )


def verify_elf(data, path, p, types, layout, check_symbols):
    elf = ELFFile(io.BytesIO(data))
    check(
        elf.elfclass == 64 and elf.little_endian, "only 64-bit little endian supported"
    )
    arch = elf["e_machine"]
    print(path, arch)
    problems = []
    for tag, machine in {"Linux_X64": "EM_X86_64", "Linux_Arm64": "EM_AARCH64"}.items():
        if tag in path and machine != arch:
            problems.append(f"wrong platform {tag}")
    if check_symbols:
        tab = elf.get_section_by_name(".dynsym")
        exports = (
            {
                s.name
                for s in tab.iter_symbols()
                if s["st_shndx"] != "SHN_UNDEF"
                and s["st_info"]["type"] == "STT_FUNC"
                and s["st_info"]["bind"] in ("STB_GLOBAL", "STB_WEAK")
                and s["st_other"]["visibility"] in ("STV_DEFAULT", "STV_PROTECTED")
            }
            if tab
            else set()
        )
        for fb, symbol in p.get("symbols", {}).items():
            if symbol not in exports:
                problems.append(f"{fb}: absent export {symbol}")
    if not (
        elf.get_section_by_name(".debug_info")
        or elf.get_section_by_name(".zdebug_info")
    ):
        return problems + ["missing DWARF, use matching debug ELF or probe object"]
    wanted = {v.split(".")[0] for v in p["types"].values()}
    dies = {}
    for cu in elf.get_dwarf_info().iter_CUs():
        for die in cu.iter_DIEs():
            if die.tag not in (
                "DW_TAG_typedef",
                "DW_TAG_structure_type",
                "DW_TAG_union_type",
                "DW_TAG_enumeration_type",
            ):
                continue
            n = attr(die, "name")
            if n in wanted and attr(bare(die), "byte_size"):
                dies.setdefault(n, []).append(die)
    for n, selector in p["types"].items():
        if n not in types:
            continue
        head, *parts = selector.split(".")
        if head not in dies:
            problems.append(f"{n}: missing DWARF type {head}")
            continue
        try:
            kind, size, slots = expected(n, types[n], p, layout)
            for die in dies[head]:
                ckind, csize, cslots = describe(die, parts)
                if ckind == "DW_TAG_enumeration_type":
                    cslots.sort()
                if (kind, size, slots) != (ckind, csize, cslots):
                    i = next(
                        (
                            i
                            for i in range(min(len(slots), len(cslots)))
                            if slots[i] != cslots[i]
                        ),
                        min(len(slots), len(cslots)),
                    )
                    problems.append(
                        f"{n}: IEC {kind} {size} vs C {ckind} {csize}, first differing row {i}: {slots[i : i + 1]} vs {cslots[i : i + 1]}"
                    )
                    break
        except (ValueError, StopIteration, KeyError, TypeError, RecursionError) as ex:
            problems.append(f"{n}: incomplete or unsupported type {ex!r}")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package")
    parser.add_argument("profile")
    parser.add_argument(
        "--object", help="use one debug .o in place of bundled SOs, skip export lookup"
    )
    parser.add_argument("--so", help="only check this exact ZIP member")
    args = parser.parse_args()
    check(not (args.so and args.object), "choose one target")
    p = json.loads(Path(args.profile).read_text())
    lib = Library(args.package)
    report = lib.report()
    types = report["types"]
    check(report["project"]["Name"] == p["library"] and p["types"], "profile mismatch")
    layout = layout_for(types, p)
    errors = []
    print(f"{len(p['types'])} profile types, {len(types)} package types")
    for n in sorted(set(p["types"]) - set(types)):
        errors.append("missing definition " + n)
    extra = set(types) - set(p["types"])
    if extra:
        print("unverified types:", ", ".join(sorted(extra)))
    binaries = {Path(f).name for f in report["files"] if f.endswith(".so")}
    for n in p.get("symbols", {}):
        if n not in p["types"]:
            errors.append(f"{n}: missing FB type mapping")
        if n in types and binaries and not args.object:
            file = (types[n].get("ExternalSoFilePath") or "").replace(chr(92), "/")
            if Path(file).name not in binaries:
                errors.append(f"{n}: SO file not found {file}")
    ids = set()
    for n in sorted(p["types"].keys() & types.keys()):
        d = types[n]
        if d.get("IsError") == "True" or d["implicit_count"] or d["TypeName"] != n:
            errors.append(f"{n}: inspect name/error/implicit members")
        if (
            p.get("hidden_folder") in d["path"].split("/")
            and d["TypeAttribute"] != HIDE
        ):
            errors.append(f"{n}: hide")
        if (
            n in p.get("symbols", {})
            and d.get("ExternalSoFunctionName") != p["symbols"][n]
        ):
            errors.append(f"{n}: binding mismatch")
        for uid in [d["Id"], d["InternalTypeId"]] + [
            r["MemberId"] for r in d["members"]
        ]:
            if not uid or uid in ids:
                errors.append(f"{n}: duplicate/missing ID {uid}")
            ids.add(uid)
        for j, r in enumerate(d["members"]):
            if int(r["UIMemberIndex"]) != j:
                errors.append(f"{n}: check UIMemberIndex at {j}")
            ref = types.get(r["MemberTypeName"])
            if ref and r["MemberTypeId"] != ref["InternalTypeId"]:
                errors.append(f"{n}.{r['MemberName']}: wrong type ID")
    if args.object:
        errors += verify_elf(
            Path(args.object).read_bytes(), args.object, p, types, layout, False
        )
    else:
        with zipfile.ZipFile(args.package) as z:
            files = (
                [args.so] if args.so else [s for s in z.namelist() if s.endswith(".so")]
            )
            check(files, "no SO in archive")
            for path in files:
                for issue in verify_elf(z.read(path), path, p, types, layout, True):
                    errors.append(f"{path}: {issue}")
    for error in errors:
        print("FAIL", error)
    if errors:
        raise SystemExit(1)
    print("PASS selected layout checks")


if __name__ == "__main__":
    main()
