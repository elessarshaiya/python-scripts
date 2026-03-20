#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Shaiya data.sah / data.saf extractor v10

What's new:
- Uses archive_id to resolve sibling SAF files:
    archive_id=0 -> base SAF
    archive_id=1 -> Data1.saf (or stem1.saf)
    archive_id=2 -> Data2.saf
    ...
  with safe fallbacks if sibling SAF files do not exist.
- Adds extraction progress with percentage and remaining count.
- Adds DDS validation report:
    * validates that extracted .dds starts with b'DDS '
    * writes suspicious files to dds_validation.csv
- Keeps the structural len+nul + quad_u32 parser from v9.

Target family:
- root starts at offset 51
- root/folder = name(len+nul) + raw_count(u32) + files... + subfolder_count(u32) + child folders...
- file entry    = name(len+nul) + u32 offset + u32 archive_id + u32 length + u32 unknown
"""

from __future__ import annotations

import argparse
import csv
import json
import struct
import sys
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Tuple


class ParseError(Exception):
    pass


def read_u32(data: bytes, off: int) -> int:
    if off + 4 > len(data):
        raise ParseError(f"u32 out of range at {off}")
    return struct.unpack_from("<I", data, off)[0]


def read_len_nul_name(data: bytes, off: int, allow_empty: bool = False) -> Tuple[str, int]:
    n = read_u32(data, off)
    off += 4
    if n == 0 and allow_empty:
        return "", off
    if not (1 <= n <= 260 and off + n <= len(data)):
        raise ParseError(f"Invalid string length {n} at {off - 4}")
    raw = data[off:off + n]
    if not raw.endswith(b"\x00"):
        raise ParseError(f"Name at {off - 4} is not NUL-terminated")
    name = raw[:-1].decode("latin1", errors="ignore")
    return name, off + n


def looks_like_file_name(name: str) -> bool:
    return "." in name and not name.endswith(".")


def sanitize_component(name: str) -> str:
    cleaned = "".join("_" if ch in '<>:"|?*\\/' or ord(ch) < 32 else ch for ch in name)
    cleaned = cleaned.strip()
    return cleaned or "_"


def join_rel(parent: str, child: str) -> str:
    if not parent:
        return child
    if not child:
        return parent
    return f"{parent}/{child}"


@dataclass
class FileEntry:
    name: str
    relative_path: str
    offset: int
    archive_id: int
    length: int
    unknown: int


@dataclass
class FolderEntry:
    name: str
    relative_path: str
    raw_count: int
    inferred_file_count: int
    subfolder_count: int
    files: List["FileEntry"] = field(default_factory=list)
    folders: List["FolderEntry"] = field(default_factory=list)


def walk_files(node: FolderEntry):
    for f in node.files:
        yield f
    for sub in node.folders:
        yield from walk_files(sub)


def walk_folders(node: FolderEntry):
    yield node
    for sub in node.folders:
        yield from walk_folders(sub)


def count_tree(node: FolderEntry) -> Tuple[int, int]:
    return sum(1 for _ in walk_files(node)), sum(1 for _ in walk_folders(node))


def write_tree(node: FolderEntry, path: Path) -> None:
    lines: List[str] = []

    def rec(cur: FolderEntry, depth: int):
        label = cur.name if cur.name else "<root>"
        lines.append("  " * depth + f"[D] {label} raw={cur.raw_count} files={len(cur.files)} folders={len(cur.folders)}")
        for f in cur.files:
            lines.append(
                "  " * (depth + 1)
                + f"[F] {f.name} off={f.offset} arch={f.archive_id} len={f.length} unk={f.unknown}"
            )
        for sub in cur.folders:
            rec(sub, depth + 1)

    rec(node, 0)
    path.write_text("\n".join(lines), encoding="utf-8", errors="ignore")


def write_manifest(node: FolderEntry, path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as fp:
        w = csv.writer(fp)
        w.writerow(["path", "offset", "archive_id", "length", "unknown"])
        for f in walk_files(node):
            w.writerow([f.relative_path, f.offset, f.archive_id, f.length, f.unknown])


class StructuralQuadParser:
    def __init__(self, data: bytes, root_offset: int = 51, max_depth: int = 128, max_subfolders: int = 4096, max_files: int = 65535):
        self.data = data
        self.root_offset = root_offset
        self.max_depth = max_depth
        self.max_subfolders = max_subfolders
        self.max_files = max_files

    def looks_name(self, off: int, allow_empty: bool = False) -> bool:
        try:
            n = read_u32(self.data, off)
            if n == 0 and allow_empty:
                return True
            if not (1 <= n <= 260 and off + 4 + n <= len(self.data)):
                return False
            raw = self.data[off + 4:off + 4 + n]
            return raw.endswith(b"\x00")
        except Exception:
            return False

    def read_name(self, off: int, allow_empty: bool = False) -> Tuple[str, int]:
        return read_len_nul_name(self.data, off, allow_empty=allow_empty)

    def read_file(self, off: int, parent_rel: str) -> Tuple[FileEntry, int]:
        name, off = self.read_name(off, allow_empty=False)
        if not looks_like_file_name(name):
            raise ParseError(f"Expected file entry at {off}, got {name!r}")

        if off + 16 > len(self.data):
            raise ParseError(f"File metadata out of range at {off}")

        file_off, archive_id, length, unknown = struct.unpack_from("<IIII", self.data, off)
        off += 16

        if length > 128 * 1024 * 1024:
            raise ParseError(f"Unreasonable length for {name}: {length}")

        return FileEntry(
            name=name,
            relative_path=join_rel(parent_rel, name),
            offset=int(file_off),
            archive_id=int(archive_id),
            length=int(length),
            unknown=int(unknown),
        ), off

    @lru_cache(maxsize=None)
    def parse_folder_cached(self, pos: int, parent_rel: str, depth: int):
        if depth > self.max_depth:
            raise ParseError("Max depth exceeded")

        name, cur = self.read_name(pos, allow_empty=True)
        if name and looks_like_file_name(name):
            raise ParseError(f"Expected folder entry at {pos}, got file-like {name!r}")

        raw_count = read_u32(self.data, cur)
        cur += 4

        file_prefixes = [(0, cur, [])]
        walk = cur
        files: List[FileEntry] = []
        for i in range(self.max_files):
            try:
                fe, walk = self.read_file(walk, join_rel(parent_rel, name) if name else parent_rel)
                files.append(fe)
                file_prefixes.append((i + 1, walk, list(files)))
            except ParseError:
                break

        best = None
        for inferred_count, after_files, file_list in file_prefixes:
            if after_files + 4 > len(self.data):
                continue

            subfolder_count = read_u32(self.data, after_files)
            if subfolder_count > self.max_subfolders:
                continue

            if subfolder_count > 0 and not self.looks_name(after_files + 4, allow_empty=True):
                continue

            walk2 = after_files + 4
            subs = []
            ok = True
            try:
                child_parent = join_rel(parent_rel, name) if name else parent_rel
                for _ in range(subfolder_count):
                    sub, walk2 = self.parse_folder_cached(walk2, child_parent, depth + 1)
                    subs.append(sub)
            except ParseError:
                ok = False

            if not ok:
                continue

            rel = join_rel(parent_rel, name) if name else parent_rel
            node = FolderEntry(
                name=name,
                relative_path=rel,
                raw_count=int(raw_count),
                inferred_file_count=inferred_count,
                subfolder_count=int(subfolder_count),
                files=file_list,
                folders=subs,
            )

            score = inferred_count * 10 + subfolder_count * 20
            if best is None or score > best[0]:
                best = (score, node, walk2)

        if best is None:
            raise ParseError(f"No folder candidate at {pos}")

        return best[1], best[2]

    def parse(self) -> Tuple[FolderEntry, int]:
        root_name, cur = self.read_name(self.root_offset, allow_empty=True)
        raw_count = read_u32(self.data, cur)
        cur += 4

        file_prefixes = [(0, cur, [])]
        walk = cur
        files: List[FileEntry] = []
        for i in range(self.max_files):
            try:
                fe, walk = self.read_file(walk, root_name if root_name else "")
                files.append(fe)
                file_prefixes.append((i + 1, walk, list(files)))
            except ParseError:
                break

        best = None
        for inferred_count, after_files, file_list in file_prefixes:
            if after_files + 4 > len(self.data):
                continue

            subfolder_count = read_u32(self.data, after_files)
            if subfolder_count > self.max_subfolders:
                continue

            if subfolder_count > 0 and not self.looks_name(after_files + 4, allow_empty=True):
                continue

            walk2 = after_files + 4
            subs = []
            ok = True
            try:
                child_parent = root_name if root_name else ""
                for _ in range(subfolder_count):
                    sub, walk2 = self.parse_folder_cached(walk2, child_parent, 1)
                    subs.append(sub)
            except ParseError:
                ok = False

            if not ok:
                continue

            root_rel = root_name if root_name else ""
            node = FolderEntry(
                name=root_name,
                relative_path=root_rel,
                raw_count=int(raw_count),
                inferred_file_count=inferred_count,
                subfolder_count=int(subfolder_count),
                files=file_list,
                folders=subs,
            )

            score = inferred_count * 10 + subfolder_count * 20
            if best is None or score > best[0]:
                best = (score, node, walk2)

        if best is None:
            raise ParseError("No root candidate succeeded")

        return best[1], best[2]


def fingerprint(data: bytes) -> dict:
    sig = data[:3]
    try:
        sig_ascii = sig.decode("ascii")
    except Exception:
        sig_ascii = "".join(chr(b) if 32 <= b < 127 else "." for b in sig)

    root51_name = None
    root51_after = None
    root51_raw = None
    try:
        root51_name, root51_after = read_len_nul_name(data, 51, allow_empty=True)
        root51_raw = read_u32(data, root51_after)
    except Exception:
        pass

    return {
        "sig_ascii": sig_ascii,
        "sig_hex": sig.hex(),
        "size": len(data),
        "root51_name": root51_name,
        "root51_after_name": root51_after,
        "root51_raw_count": root51_raw,
    }


def resolve_saf_map(base_saf: Path) -> Dict[int, Path]:
    """
    archive_id 0 -> base SAF
    archive_id 1 -> sibling stem1.saf
    archive_id 2 -> sibling stem2.saf
    ...
    if sibling file does not exist, caller can fall back to base SAF
    """
    mapping: Dict[int, Path] = {}
    if base_saf and base_saf.exists():
        mapping[0] = base_saf

        stem = base_saf.stem
        suffix = base_saf.suffix
        parent = base_saf.parent

        for i in range(1, 16):
            cand = parent / f"{stem}{i}{suffix}"
            if cand.exists():
                mapping[i] = cand
    return mapping


def choose_saf_for_entry(file_entry: FileEntry, saf_map: Dict[int, Path]) -> Tuple[Path | None, str]:
    if file_entry.archive_id in saf_map:
        return saf_map[file_entry.archive_id], "by_archive_id"
    if 0 in saf_map:
        return saf_map[0], "fallback_base"
    return None, "missing"


def validate_dds(path: Path) -> Tuple[bool, str]:
    try:
        with path.open("rb") as f:
            magic = f.read(4)
        if magic == b"DDS ":
            return True, "ok"
        return False, f"bad_magic:{magic.hex()}"
    except Exception as exc:
        return False, f"read_error:{exc}"


def print_progress(done: int, total: int, extracted: int, failed: int, start_time: float) -> None:
    percent = (done / total * 100.0) if total else 100.0
    remaining = total - done
    elapsed = max(0.001, time.time() - start_time)
    rate = done / elapsed
    eta = remaining / rate if rate > 0 else 0.0
    sys.stdout.write(
        f"\r[progress] {done}/{total}  {percent:6.2f}%  remaining={remaining}  ok={extracted}  failed={failed}  eta={eta:6.1f}s"
    )
    sys.stdout.flush()


def extract_files(node: FolderEntry, saf_path: Path, out_dir: Path) -> Tuple[int, int, Dict[str, str]]:
    files = list(walk_files(node))
    if not saf_path.exists():
        return 0, len(files), {"status": "missing_base_saf"}

    saf_map = resolve_saf_map(saf_path)
    dds_rows: List[Tuple[str, int, str, str]] = []

    extracted = 0
    failed = 0
    start_time = time.time()

    saf_sizes = {k: p.stat().st_size for k, p in saf_map.items() if p.exists()}

    total = len(files)
    for idx, f in enumerate(files, 1):
        chosen_saf, saf_reason = choose_saf_for_entry(f, saf_map)

        if chosen_saf is None or not chosen_saf.exists():
            failed += 1
            if idx == 1 or idx % 100 == 0 or idx == total:
                print_progress(idx, total, extracted, failed, start_time)
            continue

        saf_size = saf_sizes.get(f.archive_id, saf_sizes.get(0, 0))
        if f.offset < 0 or f.length < 0 or f.offset + f.length > saf_size:
            failed += 1
            if idx == 1 or idx % 100 == 0 or idx == total:
                print_progress(idx, total, extracted, failed, start_time)
            continue

        target = out_dir / "files"
        for part in Path(f.relative_path).parts:
            target = target / sanitize_component(part)

        target.parent.mkdir(parents=True, exist_ok=True)
        with chosen_saf.open("rb") as saf:
            saf.seek(f.offset)
            blob = saf.read(f.length)

        if len(blob) != f.length:
            failed += 1
            if idx == 1 or idx % 100 == 0 or idx == total:
                print_progress(idx, total, extracted, failed, start_time)
            continue

        target.write_bytes(blob)
        extracted += 1

        if target.suffix.lower() == ".dds":
            ok, msg = validate_dds(target)
            if not ok:
                dds_rows.append((f.relative_path, f.archive_id, str(chosen_saf.name), msg))

        if idx == 1 or idx % 100 == 0 or idx == total:
            print_progress(idx, total, extracted, failed, start_time)

    sys.stdout.write("\n")
    sys.stdout.flush()

    dds_report = out_dir / "dds_validation.csv"
    with dds_report.open("w", newline="", encoding="utf-8") as fp:
        w = csv.writer(fp)
        w.writerow(["path", "archive_id", "saf_file", "status"])
        for row in dds_rows:
            w.writerow(row)

    info = {
        "status": "ok",
        "saf_map": {str(k): str(v) for k, v in saf_map.items()},
        "dds_report": str(dds_report),
        "dds_bad_count": str(len(dds_rows)),
    }
    return extracted, failed, info


def write_analysis(out_dir: Path, sah_path: Path, saf_path: Path, data: bytes, fp: dict, root: FolderEntry | None, end_off: int | None, err: str | None, extra: dict | None = None) -> None:
    analysis = {
        "sah": str(sah_path),
        "saf": str(saf_path),
        "size": len(data),
        "header_hex_64": " ".join(f"{b:02X}" for b in data[:64]),
        "header_ascii_64": "".join(chr(b) if 32 <= b < 127 else "." for b in data[:64]),
        "fingerprint": fp,
        "best": None,
        "error": err,
        "extra": extra or {},
    }

    if root is not None and end_off is not None:
        total_files, total_folders = count_tree(root)
        analysis["best"] = {
            "parser": "structural_quad_v10",
            "root_name": root.name,
            "raw_count": root.raw_count,
            "inferred_root_file_count": root.inferred_file_count,
            "root_subfolder_count": root.subfolder_count,
            "total_files": total_files,
            "total_folders": total_folders,
            "end_offset": end_off,
            "trailing_bytes": len(data) - end_off,
        }

    (out_dir / "analysis.json").write_text(json.dumps(analysis, indent=2), encoding="utf-8")

    lines = [
        f"SAH: {sah_path}",
        f"SAF: {saf_path}",
        f"Size: {len(data)} bytes",
        f"Header hex(64): {analysis['header_hex_64']}",
        f"Header ascii(64): {analysis['header_ascii_64']}",
        f"Fingerprint: {json.dumps(fp)}",
        f"Extra: {json.dumps(analysis['extra'])}",
        "",
    ]
    if analysis["best"] is None:
        lines.append(f"Parse failed: {err}")
    else:
        lines.append("Best parser:")
        lines.append(json.dumps(analysis["best"], indent=2))

    (out_dir / "analysis.txt").write_text("\n".join(lines), encoding="utf-8", errors="ignore")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sah", required=True)
    ap.add_argument("--saf", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--mode", choices=["analyze", "tree", "extract"], default="extract")
    args = ap.parse_args()

    sah_path = Path(args.sah)
    saf_path = Path(args.saf) if args.saf else Path("")
    out_dir = Path(args.out) if args.out else sah_path.parent / "extracted_data"
    out_dir.mkdir(parents=True, exist_ok=True)

    data = sah_path.read_bytes()
    fp = fingerprint(data)

    root = None
    end_off = None
    err = None
    extra = {}

    try:
        parser = StructuralQuadParser(data, root_offset=51)
        root, end_off = parser.parse()
    except Exception as exc:
        err = str(exc)

    if root is not None:
        extra["archive_ids_seen"] = sorted({f.archive_id for f in walk_files(root)})

    write_analysis(out_dir, sah_path, saf_path, data, fp, root, end_off, err, extra)

    print(f"[info] SAH: {sah_path}")
    print(f"[info] SAF: {saf_path}")
    print(f"[info] Analysis written: {out_dir / 'analysis.txt'}")
    print(f"[info] Analysis JSON written: {out_dir / 'analysis.json'}")

    if root is None:
        print("[error] No parser succeeded. Check analysis.txt for details.")
        return 3

    write_tree(root, out_dir / "tree.txt")
    write_manifest(root, out_dir / "manifest.csv")
    total_files, total_folders = count_tree(root)
    print(f"[info] Tree written: {out_dir / 'tree.txt'}")
    print(f"[info] Manifest written: {out_dir / 'manifest.csv'}")
    print(f"[info] Parsed files={total_files} folders={total_folders}")
    print(f"[info] End offset={end_off} trailing={len(data) - end_off} bytes")

    if args.mode == "extract":
        extracted, failed, extract_info = extract_files(root, saf_path, out_dir)
        print(f"[info] Extracted: {extracted}")
        print(f"[info] Failed/skipped: {failed}")
        print(f"[info] DDS report: {extract_info.get('dds_report', '')}")
        print(f"[info] DDS suspicious count: {extract_info.get('dds_bad_count', '0')}")

        # update analysis with extraction info
        write_analysis(out_dir, sah_path, saf_path, data, fp, root, end_off, err, {**extra, **extract_info})

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
