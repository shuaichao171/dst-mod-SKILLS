#!/usr/bin/env python3
"""Summarize and audit Spriter SCML files used by Don't Starve Together."""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import struct
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Iterable, Literal


AuditMode = Literal["source", "baked"]
WINDOWS_DEVICE_NAMES = frozenset({"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}) | frozenset(
    prefix + digit for prefix in ("COM", "LPT") for digit in "123456789¹²³"
)
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


@dataclass
class FileReport:
    path: str
    entities: int = 0
    animations: int = 0
    image_files: int = 0
    missing_images: int = 0
    dimension_mismatches: int = 0
    mainline_keys: int = 0
    timeline_keys: int = 0
    object_refs: int = 0
    bone_refs: int = 0
    instant_keys: int = 0
    non_instant_keys: int = 0
    transformed_objects: int = 0
    negative_scale_objects: int = 0
    alpha_objects: int = 0
    broken_references: int = 0
    off_grid_keys: int = 0
    schema_mismatches: int = 0
    unsafe_image_paths: int = 0
    invalid_image_dimensions: int = 0
    invalid_or_duplicate_ids: int = 0
    invalid_animation_timing: int = 0
    unkeyed_mainline_slots: int = 0
    mismatched_ref_times: int = 0
    unsupported_timeline_types: int = 0
    baked_constraint_violations: int = 0
    warnings: list[str] = field(default_factory=list)

    @property
    def complexity(self) -> int:
        return self.timeline_keys + self.object_refs + self.bone_refs * 2


def iter_scml(paths: Iterable[Path]) -> list[Path]:
    found: set[Path] = set()
    for path in paths:
        if path.is_file() and path.suffix.lower() == ".scml":
            found.add(path.resolve())
        elif path.is_dir():
            found.update(p.resolve() for p in path.rglob("*.scml"))
    return sorted(found, key=lambda p: str(p).lower())


def read_png_size(path: Path) -> tuple[int, int] | None:
    try:
        with path.open("rb") as handle:
            header = handle.read(24)
    except OSError:
        return None
    if len(header) != 24 or header[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", header[16:24])


def as_float(value: str | None, default: float, name: str = "number") -> float:
    """Defaults apply only to omitted attributes, never malformed explicit values."""
    if value is None:
        return default
    if not NUMBER.fullmatch(value.strip()):
        raise ValueError(f"SCML {name} must be a finite number: {value!r}")
    try:
        parsed = float(value)
    except (ValueError, OverflowError) as exc:
        raise ValueError(f"SCML {name} must be a finite number: {value!r}") from exc
    if not math.isfinite(parsed):
        raise ValueError(f"SCML {name} must be a finite number: {value!r}")
    return parsed


def id_key(value: str | None, *, parent: bool = False) -> str | None:
    """Canonical integer ID, without float rounding or a fixed ID-size limit."""
    if value is None:
        return None
    match = re.fullmatch(r"([+-]?)([0-9]+)", value.strip())
    if not match:
        return None
    sign, digits = match.groups()
    digits = digits.lstrip("0") or "0"
    if sign == "-" and digits != "0":
        return "-1" if parent and digits == "1" else None
    return digits


def image_dimension(value: str | None) -> int | None:
    """Accept exact positive integral values, not a rounded/truncated float prefix."""
    if value is None or not NUMBER.fullmatch(value.strip()):
        return None
    try:
        parsed = Decimal(value.strip())
        if (not parsed.is_finite() or not math.isfinite(float(parsed)) or parsed <= 0
                or parsed != parsed.to_integral_value()):
            return None
        return int(parsed)
    except (InvalidOperation, ValueError, OverflowError):
        return None


def count_invalid_or_duplicate_ids(elements: Iterable[ET.Element]) -> int:
    seen: set[str] = set()
    invalid = 0
    for element in elements:
        element_id = id_key(element.get("id"))
        if element_id is None or element_id in seen:
            invalid += 1
        else:
            seen.add(element_id)
    return invalid


def is_unsafe_image_path(name: str) -> bool:
    """Require portable forward-slash relative paths, independent of the host OS."""
    if not name or any(ord(character) < 32 or character in '\\:*?"<>|' for character in name):
        return True
    posix_path = PurePosixPath(name)
    windows_path = PureWindowsPath(name)
    # Keep harmless './' and repeated interior separators compatible with existing SCML.
    # Inspect remaining raw segments so '..' and Windows aliases cannot normalize away.
    parts = [part for part in name.split("/") if part not in ("", ".")]
    return (
        posix_path.is_absolute()
        or bool(windows_path.drive or windows_path.root)
        or not parts
        or any(
            part == ".."
            or part != part.rstrip(" .")
            # Device aliases stay reserved with an extension and spaces before it.
            or part.partition(".")[0].rstrip(" ").upper() in WINDOWS_DEVICE_NAMES
            for part in parts
        )
    )


def resolve_image_path(project_root: Path, name: str) -> Path:
    """Resolve symlinks/junctions before reading; missing in-root files remain missing."""
    if is_unsafe_image_path(name):
        raise ValueError("PNG path is not a portable relative path")
    project_root = project_root.resolve(strict=True)
    image_path = project_root.joinpath(*PurePosixPath(name).parts).resolve(strict=False)
    if not image_path.is_relative_to(project_root):
        raise ValueError("PNG path resolves outside the SCML directory")
    return image_path


def read_time(value: str | None, default: int = 0) -> int | float:
    """Read finite nonnegative milliseconds without truncating fractional source keys."""
    if value is None:
        return default
    parsed = as_float(value, float(default), "time")
    if not math.isfinite(parsed) or parsed < 0:
        raise ValueError(f"SCML time must be finite and nonnegative: {value!r}")
    return int(parsed) if parsed.is_integer() else parsed


def is_on_grid(time: int | float, interval: int | float) -> bool:
    slot = time / interval
    return math.isclose(slot, round(slot), rel_tol=0.0, abs_tol=1e-9)


def validate_parents(refs: list[ET.Element], bones: list[ET.Element], report: FileReport) -> None:
    """Parents are bone_ref IDs in this mainline key, never timeline/object IDs."""
    bone_map = {key: ref for ref in bones if (key := id_key(ref.get("id"))) is not None}
    for ref in refs:
        raw_parent = ref.get("parent")
        parent = id_key(raw_parent, parent=True)
        if raw_parent is not None and parent != "-1" and (parent is None or parent not in bone_map):
            report.broken_references += 1
            report.warnings.append(
                f"{ref.tag} {ref.get('id')}: parent {raw_parent!r} is not a bone_ref in this mainline key"
            )

    # Follow parent links iteratively so deeply nested valid rigs need no recursion.
    completed: set[str] = set()
    for bone_id in bone_map:
        chain: set[str] = set()
        current: str | None = bone_id
        while current in bone_map and current not in completed:
            if current in chain:
                report.broken_references += 1
                report.warnings.append(f"bone_ref {current}: cyclic parent chain")
                break
            chain.add(current)
            current = id_key(bone_map[current].get("parent"), parent=True)
        completed.update(chain)


def analyze_file(
    path: Path, check_images: bool, mode: AuditMode = "source"
) -> tuple[FileReport, dict[str, object]]:
    report = FileReport(path=str(path))
    root = ET.parse(path).getroot()
    image_root = path.resolve(strict=True).parent if check_images else None
    if root.tag != "spriter_data" or root.get("scml_version") != "1.0":
        report.schema_mismatches += 1
    report.invalid_or_duplicate_ids += count_invalid_or_duplicate_ids(root.findall("folder"))
    report.invalid_or_duplicate_ids += count_invalid_or_duplicate_ids(root.findall("entity"))
    report.entities = len(root.findall("entity"))

    image_map: dict[tuple[str, str], ET.Element] = {}
    pivots_outside = 0
    for folder in root.findall("folder"):
        folder_id = id_key(folder.get("id"))
        images = folder.findall("file")
        report.invalid_or_duplicate_ids += count_invalid_or_duplicate_ids(images)
        for image in images:
            report.image_files += 1
            image_id = id_key(image.get("id"))
            if folder_id is not None and image_id is not None:
                image_map[(folder_id, image_id)] = image
            image_name = image.get("name", "")
            unsafe_image_path = is_unsafe_image_path(image_name)
            if unsafe_image_path:
                report.unsafe_image_paths += 1
            declared = (
                image_dimension(image.get("width")),
                image_dimension(image.get("height")),
            )
            valid_dimensions = all(value is not None for value in declared)
            if not valid_dimensions:
                report.invalid_image_dimensions += 1
                report.warnings.append(f"{image_name}: width/height must be finite positive integers")
            px = as_float(image.get("pivot_x"), 0.0, "file pivot_x")
            py = as_float(image.get("pivot_y"), 1.0, "file pivot_y")
            if not (0.0 <= px <= 1.0 and 0.0 <= py <= 1.0):
                pivots_outside += 1
            if check_images and not unsafe_image_path:
                try:
                    image_path = resolve_image_path(image_root, image_name)
                except (OSError, ValueError, RuntimeError) as exc:
                    report.unsafe_image_paths += 1
                    report.warnings.append(
                        f"{image_name}: cannot establish a PNG path inside the SCML directory "
                        f"({type(exc).__name__}); image not read"
                    )
                    continue
                actual = read_png_size(image_path)
                if actual is None:
                    report.missing_images += 1
                    report.warnings.append(f"{image_name}: missing or invalid PNG")
                else:
                    if valid_dimensions and actual != declared:
                        report.dimension_mismatches += 1
                        report.warnings.append(
                            f"{image_name}: declared {declared[0]}x{declared[1]}, "
                            f"actual {actual[0]}x{actual[1]}"
                        )

    animation_names: list[str] = []
    intervals: list[int | float] = []
    lengths: list[int | float] = []
    loop_values: Counter[str] = Counter()
    curve_types: Counter[str] = Counter()

    for entity in root.findall("entity"):
        report.invalid_or_duplicate_ids += count_invalid_or_duplicate_ids(
            entity.findall("animation")
        )

    for animation in root.findall("entity/animation"):
        report.animations += 1
        animation_names.append(animation.get("name", ""))
        length = read_time(animation.get("length"))
        interval = read_time(animation.get("interval"))
        lengths.append(length)
        intervals.append(interval)
        loop_values[animation.get("looping", "implicit")] += 1
        if interval <= 0 and (mode == "baked" or animation.get("interval") is not None):
            report.invalid_animation_timing += 1
            report.warnings.append(f"{animation.get('name', '<unnamed>')}: interval <= 0")
        elif interval > 0 and not any(
            is_on_grid(length + endpoint_offset, interval)
            for endpoint_offset in (-1, 0, 1)
        ):
            report.warnings.append(
                f"{animation.get('name', '<unnamed>')}: length {length} is off the {interval} ms grid"
            )

        timeline_elements = animation.findall("timeline")
        report.invalid_or_duplicate_ids += count_invalid_or_duplicate_ids(timeline_elements)
        timelines = {key: timeline for timeline in timeline_elements
                     if (key := id_key(timeline.get("id"))) is not None}
        timeline_keys: dict[str, dict[str, int | float]] = {}
        timeline_types = {
            timeline_id: timeline.get("object_type", "sprite")
            for timeline_id, timeline in timelines.items()
        }
        for timeline_id, timeline in timelines.items():
            object_type = timeline_types[timeline_id]
            if object_type not in ("sprite", "bone"):
                report.unsupported_timeline_types += 1
                report.warnings.append(
                    f"timeline {timeline_id}: object_type {object_type!r} is unsupported by "
                    "this analyzer (supports sprite and bone); not a claim of invalid SCML"
                )
            elif mode == "baked" and object_type == "bone":
                report.baked_constraint_violations += 1
                report.warnings.append(
                    f"timeline {timeline_id}: baked mode requires flattened sprite timelines; "
                    "audit the editable rig with --mode source"
                )
            keys = timeline.findall("key")
            report.invalid_or_duplicate_ids += count_invalid_or_duplicate_ids(keys)
            timeline_keys[timeline_id] = {
                key_id: read_time(key.get("time")) for key in keys
                if (key_id := id_key(key.get("id"))) is not None
            }
        mainline_keys = animation.findall("mainline/key")
        report.invalid_or_duplicate_ids += count_invalid_or_duplicate_ids(mainline_keys)
        report.mainline_keys += len(mainline_keys)
        mainline_times: set[int | float] = set()
        for key in mainline_keys:
            key_time = read_time(key.get("time"))
            mainline_times.add(key_time)
            if key_time > length:
                report.broken_references += 1
            if interval > 0 and not is_on_grid(key_time, interval):
                report.off_grid_keys += 1
            object_refs = key.findall("object_ref")
            bone_refs = key.findall("bone_ref")
            refs = [*object_refs, *bone_refs]
            report.invalid_or_duplicate_ids += count_invalid_or_duplicate_ids(object_refs)
            report.invalid_or_duplicate_ids += count_invalid_or_duplicate_ids(bone_refs)
            report.object_refs += len(object_refs)
            report.bone_refs += len(bone_refs)
            validate_parents(refs, bone_refs, report)
            for ref in refs:
                timeline_id = id_key(ref.get("timeline"))
                key_id = id_key(ref.get("key"))
                if timeline_id not in timeline_keys or key_id not in timeline_keys[timeline_id]:
                    report.broken_references += 1
                    report.warnings.append(
                        f"{ref.tag} {ref.get('id')}: missing timeline/key {timeline_id}/{key_id}"
                    )
                    continue
                expected_type = "bone" if ref.tag == "bone_ref" else "sprite"
                actual_type = timeline_types[timeline_id]
                if actual_type in ("sprite", "bone") and actual_type != expected_type:
                    report.schema_mismatches += 1
                    report.warnings.append(
                        f"{ref.tag} {ref.get('id')}: references {actual_type} timeline {timeline_id}"
                    )
                if mode == "baked" and timeline_keys[timeline_id][key_id] != key_time:
                    report.mismatched_ref_times += 1

        if interval > 0 and length >= 0:
            occupied_slots = {
                round(time / interval) for time in mainline_times
                if time <= length and is_on_grid(time, interval)
            }
            last_slot = round(length / interval) if is_on_grid(length, interval) else math.floor(length / interval)
            report.unkeyed_mainline_slots += last_slot + 1 - len(occupied_slots)

        for timeline_id, timeline in timelines.items():
            object_type = timeline_types[timeline_id]
            for key in timeline.findall("key"):
                report.timeline_keys += 1
                key_time = read_time(key.get("time"))
                if key_time > length:
                    report.broken_references += 1
                if interval > 0 and not is_on_grid(key_time, interval):
                    report.off_grid_keys += 1
                curve = key.get("curve_type", "linear")
                curve_types[curve] += 1
                if curve == "instant":
                    report.instant_keys += 1
                else:
                    report.non_instant_keys += 1
                if object_type not in ("sprite", "bone"):
                    continue
                payload_tag = "bone" if object_type == "bone" else "object"
                payloads = [child for child in key if child.tag in ("bone", "object")]
                if len(payloads) != 1 or payloads[0].tag != payload_tag:
                    report.schema_mismatches += 1
                    report.warnings.append(
                        f"timeline {timeline_id} key {key.get('id')}: {object_type} requires "
                        f"exactly one <{payload_tag}> payload"
                    )
                    continue
                obj = payloads[0]
                # Both sprite and bone transforms are floating-point values. Keep
                # finite negative scales / nonstandard pivots, but never hide NaN/Inf.
                for attribute in ("x", "y", "pivot_x", "pivot_y"):
                    if attribute in obj.attrib:
                        as_float(obj.get(attribute), 0.0, f"{payload_tag} {attribute}")
                sx = as_float(obj.get("scale_x"), 1.0, f"{payload_tag} scale_x")
                sy = as_float(obj.get("scale_y"), 1.0, f"{payload_tag} scale_y")
                angle = as_float(obj.get("angle"), 0.0, f"{payload_tag} angle")
                alpha = as_float(obj.get("a"), 1.0, f"{payload_tag} a")
                if object_type == "bone":
                    continue
                if (id_key(obj.get("folder")), id_key(obj.get("file"))) not in image_map:
                    report.broken_references += 1
                if sx < 0 or sy < 0:
                    report.negative_scale_objects += 1
                if alpha != 1.0:
                    report.alpha_objects += 1
                if sx != 1.0 or sy != 1.0 or angle != 0.0:
                    report.transformed_objects += 1

    if report.missing_images:
        report.warnings.append(f"{report.missing_images} referenced PNG files are missing or invalid")
    if report.dimension_mismatches:
        report.warnings.append(f"{report.dimension_mismatches} PNG dimensions differ from SCML declarations")
    if report.broken_references:
        report.warnings.append(f"{report.broken_references} SCML references are broken")
    if report.off_grid_keys:
        report.warnings.append(f"{report.off_grid_keys} keys are off the animation interval grid")
    for field_name, label in (
        ("schema_mismatches", "schema mismatches"),
        ("unsafe_image_paths", "unsafe PNG paths"),
        ("invalid_image_dimensions", "invalid PNG dimension declarations"),
        ("invalid_or_duplicate_ids", "invalid or duplicate IDs"),
        ("invalid_animation_timing", "invalid animation timing declarations"),
        ("mismatched_ref_times", "object references with mismatched times"),
        ("non_instant_keys", "non-instant timeline keys"),
        ("unsupported_timeline_types", "timeline types unsupported by this analyzer"),
        ("baked_constraint_violations", "baked-profile violations (not SCML schema errors)"),
    ):
        count = getattr(report, field_name)
        if count:
            report.warnings.append(f"{count} {label}")

    details: dict[str, object] = {
        "generator": root.get("generator", "unknown"),
        "generator_version": root.get("generator_version", "unknown"),
        "animation_names": animation_names,
        "intervals": intervals,
        "lengths": lengths,
        "loop_values": loop_values,
        "curve_types": curve_types,
        "pivots_outside": pivots_outside,
    }
    return report, details


def median(values: list[int | float]) -> float:
    return statistics.median(values) if values else 0.0


def summarize(
    files: list[Path], check_images: bool, mode: AuditMode = "source"
) -> dict[str, object]:
    reports: list[FileReport] = []
    errors: list[dict[str, str]] = []
    animation_names: Counter[str] = Counter()
    intervals: Counter[int | float] = Counter()
    lengths: list[int | float] = []
    generators: Counter[str] = Counter()
    loop_values: Counter[str] = Counter()
    curve_types: Counter[str] = Counter()
    pivots_outside = 0

    for path in files:
        try:
            report, details = analyze_file(path, check_images, mode)
        except (ET.ParseError, OSError, ValueError, OverflowError) as exc:
            errors.append({"path": str(path), "error": str(exc)})
            continue
        reports.append(report)
        animation_names.update(details["animation_names"])
        intervals.update(details["intervals"])
        lengths.extend(details["lengths"])
        generators[f"{details['generator']} {details['generator_version']}"] += 1
        loop_values.update(details["loop_values"])
        curve_types.update(details["curve_types"])
        pivots_outside += int(details["pivots_outside"])

    totals = {
        key: sum(getattr(report, key) for report in reports)
        for key in (
            "entities",
            "animations",
            "image_files",
            "missing_images",
            "dimension_mismatches",
            "mainline_keys",
            "timeline_keys",
            "object_refs",
            "bone_refs",
            "instant_keys",
            "non_instant_keys",
            "transformed_objects",
            "negative_scale_objects",
            "alpha_objects",
            "broken_references",
            "off_grid_keys",
            "schema_mismatches",
            "unsafe_image_paths",
            "invalid_image_dimensions",
            "invalid_or_duplicate_ids",
            "invalid_animation_timing",
            "unkeyed_mainline_slots",
            "mismatched_ref_times",
            "unsupported_timeline_types",
            "baked_constraint_violations",
        )
    }
    totals["pivots_outside"] = pivots_outside
    totals["validation_issues"] = sum(
        totals[key]
        for key in (
            "missing_images",
            "dimension_mismatches",
            "broken_references",
            "schema_mismatches",
            "unsafe_image_paths",
            "invalid_image_dimensions",
            "invalid_or_duplicate_ids",
            "invalid_animation_timing",
            "mismatched_ref_times",
            "unsupported_timeline_types",
            "baked_constraint_violations",
        )
    )
    if mode == "baked":
        totals["validation_issues"] += totals["off_grid_keys"] + totals["non_instant_keys"]
    return {
        "mode": mode,
        "image_checks": check_images,
        "files_found": len(files),
        "files_parsed": len(reports),
        "parse_errors": errors,
        "totals": totals,
        "median_animation_length_ms": median(lengths),
        "top_intervals_ms": intervals.most_common(12),
        "top_animation_names": animation_names.most_common(30),
        "generators": generators.most_common(),
        "looping_values": loop_values.most_common(),
        "curve_types": curve_types.most_common(),
        "most_complex": [
            asdict(report)
            for report in sorted(reports, key=lambda item: item.complexity, reverse=True)[:10]
        ],
        "files_with_warnings": [asdict(report) for report in reports if report.warnings][:50],
    }


def render_markdown(summary: dict[str, object]) -> str:
    totals = summary["totals"]
    assert isinstance(totals, dict)
    lines = [
        "# SCML audit",
        "",
        f"- Mode: {summary['mode']}",
        f"- Files: {summary['files_parsed']} parsed / {summary['files_found']} found",
        f"- Entities: {totals['entities']}",
        f"- Animations: {totals['animations']}",
        f"- Declared PNGs: {totals['image_files']}",
        f"- Mainline/timeline keys: {totals['mainline_keys']} / {totals['timeline_keys']}",
        f"- Object/bone refs: {totals['object_refs']} / {totals['bone_refs']}",
        f"- Instant timeline keys: {totals['instant_keys']}",
        f"- Non-instant timeline keys: {totals['non_instant_keys']}",
        f"- Negative-scale objects: {totals['negative_scale_objects']}",
        f"- Non-opaque object keys: {totals['alpha_objects']}",
        f"- Broken SCML references: {totals['broken_references']}",
        f"- Off-grid keys: {totals['off_grid_keys']}",
        f"- Schema mismatches: {totals['schema_mismatches']}",
        f"- Unsafe PNG paths: {totals['unsafe_image_paths']}",
        f"- Invalid PNG dimensions: {totals['invalid_image_dimensions']}",
        f"- Invalid/duplicate IDs: {totals['invalid_or_duplicate_ids']}",
        f"- Invalid animation timing: {totals['invalid_animation_timing']}",
        f"- Unkeyed mainline grid slots: {totals['unkeyed_mainline_slots']}",
        f"- Ref/key time mismatches: {totals['mismatched_ref_times']}",
        f"- Unsupported timeline types: {totals['unsupported_timeline_types']}",
        f"- Baked-profile violations: {totals['baked_constraint_violations']}",
        f"- Validation issues: {totals['validation_issues']}",
        f"- Pivots outside 0..1: {totals['pivots_outside']}",
        f"- Median animation length: {summary['median_animation_length_ms']} ms",
        "",
        "## Common intervals",
        "",
    ]
    if summary["image_checks"]:
        lines[-4:-4] = [
            f"- Missing PNGs: {totals['missing_images']}",
            f"- PNG dimension mismatches: {totals['dimension_mismatches']}",
        ]
    else:
        lines[-4:-4] = ["- PNG checks: skipped"]
    lines.extend(f"- {value} ms: {count}" for value, count in summary["top_intervals_ms"])
    lines.extend(["", "## Common animation names", ""])
    lines.extend(f"- `{name}`: {count}" for name, count in summary["top_animation_names"])
    lines.extend(["", "## Generator, looping, and curves", ""])
    lines.extend(f"- Generator `{name}`: {count}" for name, count in summary["generators"])
    lines.extend(f"- Looping `{name}`: {count}" for name, count in summary["looping_values"])
    lines.extend(f"- Curve `{name}`: {count}" for name, count in summary["curve_types"])
    lines.extend(["", "## Most complex files", ""])
    for item in summary["most_complex"]:
        lines.append(
            f"- `{item['path']}`: {item['animations']} animations, "
            f"{item['timeline_keys']} timeline keys, {item['bone_refs']} bone refs"
        )
    if summary["files_with_warnings"]:
        lines.extend(["", "## Files with warnings", ""])
        for item in summary["files_with_warnings"]:
            lines.append(f"- `{item['path']}`: {'; '.join(item['warnings'])}")
    if summary["parse_errors"]:
        lines.extend(["", "## Parse errors", ""])
        lines.extend(f"- `{item['path']}`: {item['error']}" for item in summary["parse_errors"])
    return "\n".join(lines) + "\n"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", type=Path, help="SCML files or directories")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of Markdown")
    parser.add_argument(
        "--mode", choices=("source", "baked"), default="source",
        help="source: editable sprite/bone rigs (default); baked: flat instant keys on the interval grid",
    )
    parser.add_argument(
        "--skip-image-checks",
        action="store_true",
        help="skip PNG existence and dimension checks for faster corpus summaries",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    files = iter_scml(args.paths)
    if not files:
        print("No SCML files found.", file=sys.stderr)
        return 2
    summary = summarize(files, check_images=not args.skip_image_checks, mode=args.mode)
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(render_markdown(summary), end="")
    totals = summary["totals"]
    assert isinstance(totals, dict)
    return 1 if summary["parse_errors"] or totals["validation_issues"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
