#!/usr/bin/env python3
"""Inspect and patch Soda Dungeon 2 (.NET NRBF BinaryFormatter) save files."""

from __future__ import annotations

import argparse
import pathlib
import shutil
import struct
import sys
from typing import Any

DEFAULT_MACOS_SAVE = (
    pathlib.Path.home()
    / "Library/Application Support/com.armorgames.sodadungeon2/soda_dungeon_2_save_data.dat"
)

# MS-NRBF PrimitiveTypeEnum -> (struct format, display name)
PRIM_FMT: dict[int, tuple[str, str]] = {
    1: ("<?", "bool"),
    2: ("<B", "byte"),
    6: ("<d", "double"),
    7: ("<h", "int16"),
    8: ("<i", "int32"),
    9: ("<q", "int64"),
    10: ("<b", "sbyte"),
    11: ("<f", "single"),
    13: ("<q", "DateTime"),
    14: ("<H", "uint16"),
    15: ("<I", "uint32"),
    16: ("<Q", "uint64"),
}


def read_7bit_int(buf: bytes | bytearray, pos: int) -> tuple[int, int]:
    val = 0
    shift = 0
    while True:
        b = buf[pos]
        pos += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, pos
        shift += 7


def read_str(buf: bytes | bytearray, pos: int) -> tuple[str, int]:
    n, pos = read_7bit_int(buf, pos)
    return buf[pos : pos + n].decode("utf-8"), pos + n


def find_savefile_start(buf: bytes | bytearray) -> int:
    """Locate the ClassWithMembersAndTypes (0x05) record for SaveFile."""
    needle = b"\x08SaveFile"
    idx = buf.find(needle)
    while idx != -1:
        if idx >= 5 and buf[idx - 5] == 5:
            return idx - 5
        idx = buf.find(needle, idx + 1)
    raise ValueError("Could not find SaveFile ClassWithMembersAndTypes record")


def parse_save_slots(buf: bytes | bytearray, num_slots: int = 3) -> list[dict[str, dict[str, Any]]]:
    """Parse SaveFile instances starting from the first SaveFile record."""
    schemas: dict[int, tuple[str, list[str], list[int], list[Any]]] = {}

    def parse_class(pos: int) -> tuple[int, dict[str, dict[str, Any]]]:
        rt = buf[pos]
        pos += 1
        obj_id = struct.unpack_from("<i", buf, pos)[0]
        pos += 4

        if rt in (4, 5):
            name, pos = read_str(buf, pos)
            mc = struct.unpack_from("<i", buf, pos)[0]
            pos += 4
            members = []
            for _ in range(mc):
                m, pos = read_str(buf, pos)
                members.append(m)
            btypes = list(buf[pos : pos + mc])
            pos += mc
            add_infos: list[Any] = []
            for bt in btypes:
                if bt == 0:  # Primitive
                    add_infos.append(buf[pos])
                    pos += 1
                elif bt in (1, 2, 5, 6):  # String, Object, ObjectArray, StringArray
                    add_infos.append(None)
                elif bt == 3:  # SystemClass
                    s, pos = read_str(buf, pos)
                    add_infos.append(s)
                elif bt == 4:  # Class
                    s, pos = read_str(buf, pos)
                    lib_id = struct.unpack_from("<i", buf, pos)[0]
                    pos += 4
                    add_infos.append((s, lib_id))
                elif bt == 7:  # PrimitiveArray
                    add_infos.append(buf[pos])
                    pos += 1
                else:
                    raise ValueError(f"Unsupported BinaryTypeEnum {bt} at {pos:#x}")
            if rt == 5:
                pos += 4  # libraryId
            schemas[obj_id] = (name, members, btypes, add_infos)
        elif rt == 1:
            meta_id = struct.unpack_from("<i", buf, pos)[0]
            pos += 4
            name, members, btypes, add_infos = schemas[meta_id]
        else:
            raise ValueError(f"Unexpected record type {rt} at {pos - 5:#x}")

        fields: dict[str, dict[str, Any]] = {}
        i = 0
        while i < len(members):
            m, bt, ai = members[i], btypes[i], add_infos[i]
            start = pos
            if bt == 0:
                fmt, tname = PRIM_FMT[ai]
                val = struct.unpack_from(fmt, buf, pos)[0]
                pos += struct.calcsize(fmt)
                fields[m] = {"offset": start, "type": tname, "fmt": fmt, "value": val}
                i += 1
            else:
                crt = buf[pos]
                if crt == 9:  # MemberReference
                    ref_id = struct.unpack_from("<i", buf, pos + 1)[0]
                    pos += 5
                    fields[m] = {"offset": start, "type": "ref", "value": ref_id}
                    i += 1
                elif crt == 10:  # ObjectNull
                    pos += 1
                    fields[m] = {"offset": start, "type": "null", "value": None}
                    i += 1
                elif crt == 6:  # BinaryObjectString
                    s, pos = read_str(buf, pos + 5)
                    fields[m] = {"offset": start, "type": "string", "value": s}
                    i += 1
                elif crt == 13:  # ObjectNullMultiple256
                    cnt = buf[pos + 1]
                    pos += 2
                    for k in range(cnt):
                        fields[members[i + k]] = {"offset": start, "type": "null", "value": None}
                    i += cnt
                elif crt in (1, 4, 5):  # Inline struct/class
                    pos, _ = parse_class(pos)
                    fields[m] = {"offset": start, "type": "inline", "value": None}
                    i += 1
                else:
                    raise ValueError(f"Unhandled record type {crt} at {pos:#x} for field {m}")
        return pos, fields

    pos = find_savefile_start(buf)
    slots = []
    for _ in range(num_slots):
        pos, fields = parse_class(pos)
        slots.append(fields)
    return slots


def coerce_value(tname: str, raw: str) -> Any:
    if tname == "bool":
        low = raw.lower()
        if low in ("true", "1", "yes"):
            return True
        if low in ("false", "0", "no"):
            return False
        raise ValueError(f"Invalid bool value: {raw!r}")
    if tname in ("single", "double"):
        return float(raw)
    return int(raw, 0)


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect and patch Soda Dungeon 2 save files.")
    parser.add_argument("--file", type=pathlib.Path, default=DEFAULT_MACOS_SAVE, help="Path to soda_dungeon_2_save_data.dat")
    parser.add_argument("--inspect", action="store_true", help="Print save slots and primitive field values")
    parser.add_argument("--slot", type=int, default=1, choices=(1, 2, 3), help="Save slot to patch (1-3, default: 1)")
    parser.add_argument("--set", dest="sets", action="append", default=[], metavar="FIELD=VALUE", help="Patch a primitive SaveFile field (repeatable)")
    parser.add_argument("--no-backup", action="store_true", help="Skip creating a .bak copy before patching")
    args = parser.parse_args()

    if not args.file.exists():
        print(f"Save file not found: {args.file}", file=sys.stderr)
        return 1

    data = bytearray(args.file.read_bytes())
    slots = parse_save_slots(data)

    if args.inspect or not args.sets:
        for idx, slot in enumerate(slots, start=1):
            print(f"=== Slot {idx} (id={slot['id']['value']}, isNew={slot['isNew']['value']}, dim={slot['curDimension']['value']}) ===")
            for k, info in slot.items():
                if "fmt" in info or info["type"] == "string":
                    print(f"  {info['offset']:#08x}  {k} ({info['type']}) = {info['value']!r}")
        if not args.sets:
            return 0

    target = slots[args.slot - 1]
    patches: list[tuple[str, int, str, Any, Any]] = []
    for expr in args.sets:
        if "=" not in expr:
            parser.error(f"Expected FIELD=VALUE, got {expr!r}")
        field, raw_val = expr.split("=", 1)
        if field not in target:
            parser.error(f"Unknown SaveFile field: {field!r}")
        info = target[field]
        if "fmt" not in info:
            parser.error(f"Field {field!r} has non-primitive type {info['type']!r}; cannot patch in-place")
        new_val = coerce_value(info["type"], raw_val)
        patches.append((field, info["offset"], info["fmt"], info["value"], new_val))

    if not args.no_backup:
        backup = args.file.with_name(args.file.name + ".bak")
        shutil.copy2(args.file, backup)
        print(f"Backup written: {backup}")

    for field, offset, fmt, old_val, new_val in patches:
        struct.pack_into(fmt, data, offset, new_val)
        print(f"Slot {args.slot}: {field} @ {offset:#x}: {old_val} -> {new_val}")

    args.file.write_bytes(data)

    # Verify round-trip parse
    verify_slots = parse_save_slots(args.file.read_bytes())
    for field, _, _, _, new_val in patches:
        actual = verify_slots[args.slot - 1][field]["value"]
        assert actual == new_val, f"Verification failed for {field}: expected {new_val}, got {actual}"
    print("Verification passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
