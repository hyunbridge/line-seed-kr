#!/usr/bin/env python3
"""Build LINE Seed KR subset buckets from the source fonts' actual cmap data."""

from __future__ import annotations

import argparse
import copy
import base64
import hashlib
import json
import shutil
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Set

try:
    from fontTools import subset
    from fontTools.ttLib import TTFont
except ModuleNotFoundError as exc:  # pragma: no cover - import-time guard
    raise SystemExit(
        "Missing Python dependency: fontTools. Install the build requirements "
        "with `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`."
    ) from exc


REPO_ROOT = Path(__file__).resolve().parent
DEFAULT_SOURCE_DIR = REPO_ROOT / "source" / "woff2"
DEFAULT_OUTPUT_DIR = REPO_ROOT / "dist"
DEFAULT_TEMPLATE_FILE = REPO_ROOT / "source" / "google-fonts-korean-unicode-ranges.txt"
OUTPUT_FAMILY_NAME = "LINE Seed sans KR"

WEIGHTS = (
    {
        "name": "Thin",
        "font_weight": 100,
        "source_stem": "LINESeedKR-Th",
        "file_tag": "t",
    },
    {
        "name": "Regular",
        "font_weight": 400,
        "source_stem": "LINESeedKR-Rg",
        "file_tag": "r",
    },
    {
        "name": "Bold",
        "font_weight": 700,
        "source_stem": "LINESeedKR-Bd",
        "file_tag": "b",
    },
)


@dataclass(frozen=True)
class TemplateBucket:
    template_index: int
    bucket_name: str
    source_template_ranges: List[str]
    template_codepoints: Set[int]


@dataclass(frozen=True)
class WeightSubsetResult:
    bucket_name: str
    weight_name: str
    font_weight: int
    filename: str
    codepoints: List[int]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Build deterministic LINE Seed KR WOFF2 subset buckets from the "
            "actual cmap contents of the Thin, Regular, and Bold source fonts."
        )
    )
    parser.add_argument(
        "--source-dir",
        type=Path,
        default=DEFAULT_SOURCE_DIR,
        help="Directory containing LINESeedKR-Th.woff2, LINESeedKR-Rg.woff2, and LINESeedKR-Bd.woff2.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Directory that will receive the generated CSS and WOFF2 subsets.",
    )
    parser.add_argument(
        "--template-file",
        type=Path,
        default=DEFAULT_TEMPLATE_FILE,
        help="Google Fonts Korean unicode-range bucket templates.",
    )
    parser.add_argument(
        "--coverage-strategy",
        choices=("intersection", "regular", "union"),
        default="intersection",
        help=(
            "How to derive the bucket codepoints from the weight cmaps. "
            "Default: intersection."
        ),
    )
    parser.add_argument(
        "--emit-manifest",
        action="store_true",
        help="Also write a subset-manifest.json file alongside the CSS and WOFF2 files.",
    )
    return parser.parse_args()


def parse_hex_range(token: str) -> Set[int]:
    if "-" in token:
        start_hex, end_hex = token.split("-", 1)
        start = int(start_hex, 16)
        end = int(end_hex, 16)
        if end < start:
            raise ValueError(f"Invalid unicode range '{token}': end precedes start")
        return set(range(start, end + 1))
    return {int(token, 16)}


def load_template_buckets(template_file: Path) -> List[TemplateBucket]:
    if not template_file.exists():
        raise FileNotFoundError(
            f"Template file not found: {template_file}\n"
            "The Google Fonts Korean bucket templates must be present to build subsets."
        )

    buckets: List[TemplateBucket] = []
    template_index = 0
    for line in template_file.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        template_index += 1
        source_ranges = [part.strip() for part in stripped.split(",") if part.strip()]
        codepoints: Set[int] = set()
        for token in source_ranges:
            codepoints.update(parse_hex_range(token))

        buckets.append(
            TemplateBucket(
                template_index=template_index,
                bucket_name=f"bucket-{template_index:03d}",
                source_template_ranges=source_ranges,
                template_codepoints=codepoints,
            )
        )

    return buckets


def format_codepoint(cp: int) -> str:
    return f"U+{cp:04X}"


def format_codepoint_ranges(codepoints: Iterable[int]) -> List[str]:
    cps = sorted(set(codepoints))
    if not cps:
        return []

    ranges: List[str] = []
    start = prev = cps[0]
    for cp in cps[1:]:
        if cp == prev + 1:
            prev = cp
            continue
        ranges.append(
            format_codepoint(start)
            if start == prev
            else f"{format_codepoint(start)}-{prev:04X}"
        )
        start = prev = cp

    ranges.append(
        format_codepoint(start) if start == prev else f"{format_codepoint(start)}-{prev:04X}"
    )
    return ranges


def format_unicode_range(codepoints: Iterable[int]) -> str:
    return ",".join(format_codepoint_ranges(codepoints))


def build_subset_options() -> subset.Options:
    options = subset.Options()
    options.flavor = "woff2"
    options.glyph_names = True
    options.symbol_cmap = True
    options.legacy_cmap = True
    options.notdef_glyph = True
    options.notdef_outline = True
    options.recommended_glyphs = True
    options.name_legacy = True
    options.name_IDs = "*"
    options.name_languages = "*"
    return options


def load_source_font(font_path: Path, options: subset.Options) -> TTFont:
    return subset.load_font(str(font_path), options)


def collect_unicode_codepoints(font: TTFont) -> Set[int]:
    codepoints: Set[int] = set()
    for table in font["cmap"].tables:
        if table.isUnicode():
            codepoints.update(table.cmap.keys())
    return codepoints


def build_subset_font(
    source_font: TTFont,
    codepoints: Sequence[int],
    output_path: Path,
    options: subset.Options,
) -> List[int]:
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=codepoints)
    with copy.deepcopy(source_font) as subsetfont:
        subsetter.subset(subsetfont)
        actual_codepoints = sorted(collect_unicode_codepoints(subsetfont))
        subset.save_font(subsetfont, str(output_path), options)
    return actual_codepoints


def build_weight_subsets(
    weight: dict,
    source_path: Path,
    source_codepoints: Set[int],
    reference_codepoints: Set[int],
    template_buckets: Sequence[TemplateBucket],
    output_dir: Path,
) -> List[WeightSubsetResult]:
    subset_options = build_subset_options()
    source_font = load_source_font(source_path, subset_options)

    try:
        results: List[WeightSubsetResult] = []
        for bucket in template_buckets:
            bucket_codepoints = sorted(
                bucket.template_codepoints & reference_codepoints & source_codepoints
            )
            if not bucket_codepoints:
                continue

            filename = f"{weight['file_tag']}{bucket.template_index:03d}.woff2"
            output_path = output_dir / "w" / filename
            actual_codepoints = build_subset_font(
                source_font,
                bucket_codepoints,
                output_path,
                subset_options,
            )
            results.append(
                WeightSubsetResult(
                    bucket_name=bucket.bucket_name,
                    weight_name=weight["name"],
                    font_weight=weight["font_weight"],
                    filename=filename,
                    codepoints=actual_codepoints,
                )
            )
        return results
    finally:
        source_font.close()


def validate_source_fonts(source_dir: Path) -> Dict[str, Path]:
    missing = []
    source_paths: Dict[str, Path] = {}
    for weight in WEIGHTS:
        path = source_dir / f"{weight['source_stem']}.woff2"
        source_paths[weight["name"]] = path
        if not path.exists():
            missing.append(path)

    if missing:
        details = "\n".join(f"  - {path}" for path in missing)
        raise FileNotFoundError(
            "Missing LINE Seed KR source font file(s):\n"
            f"{details}\n"
            f"Expected all source fonts under: {source_dir}"
        )

    return source_paths


def compute_strategy_reference_sets(
    source_codepoints: Dict[str, Set[int]],
    strategy: str,
) -> Set[int]:
    ordered_sets = [source_codepoints[weight["name"]] for weight in WEIGHTS]
    if strategy == "intersection":
        return set.intersection(*[set(codepoints) for codepoints in ordered_sets])
    if strategy == "regular":
        return set(source_codepoints["Regular"])
    if strategy == "union":
        return set.union(*[set(codepoints) for codepoints in ordered_sets])
    raise ValueError(f"Unsupported coverage strategy: {strategy}")


def write_css(
    css_path: Path,
    family_name: str,
    bucket_rules: List[dict],
) -> None:
    parts = []
    for rule in bucket_rules:
        parts.append(
            "@font-face{"
            f"font-family:'{family_name}';"
            "font-style:normal;"
            f"font-weight:{rule['font_weight']};"
            "font-display:swap;"
            f"src:url('./w/{rule['filename']}') format('woff2');"
            f"unicode-range:{rule['unicode_range']};"
            "}"
        )

    css_path.write_text("".join(parts) + "\n", encoding="utf-8")


def write_css_pin(css_path: Path, css_text: str) -> Path:
    digest = hashlib.sha256(css_text.encode("utf-8")).digest()
    sri = "sha256-" + base64.b64encode(digest).decode("ascii")
    pin_path = css_path.with_suffix(css_path.suffix + ".sha256")
    pin_path.write_text(sri + "\n", encoding="utf-8")
    return pin_path


def build(args: argparse.Namespace) -> Path:
    source_dir = args.source_dir.resolve()
    output_dir = args.output_dir.resolve()
    template_file = args.template_file.resolve()

    source_paths = validate_source_fonts(source_dir)
    template_buckets = load_template_buckets(template_file)
    source_fonts: Dict[str, TTFont] = {}

    try:
        source_fonts = {
            weight["name"]: TTFont(str(source_paths[weight["name"]]))
            for weight in WEIGHTS
        }
        source_codepoints = {
            weight["name"]: collect_unicode_codepoints(source_fonts[weight["name"]])
            for weight in WEIGHTS
        }
        reference_codepoints = compute_strategy_reference_sets(
            source_codepoints,
            args.coverage_strategy,
        )

        if output_dir.exists():
            shutil.rmtree(output_dir)
        (output_dir / "w").mkdir(parents=True, exist_ok=True)

        emitted_results_by_weight: Dict[str, List[WeightSubsetResult]] = {}
        with ProcessPoolExecutor(max_workers=len(WEIGHTS)) as executor:
            future_to_weight = {
                executor.submit(
                    build_weight_subsets,
                    weight,
                    source_paths[weight["name"]],
                    source_codepoints[weight["name"]],
                    reference_codepoints,
                    template_buckets,
                    output_dir,
                ): weight["name"]
                for weight in WEIGHTS
            }
            for future in as_completed(future_to_weight):
                weight_name = future_to_weight[future]
                emitted_results_by_weight[weight_name] = future.result()

        bucket_results: Dict[str, Dict[str, WeightSubsetResult]] = {
            bucket.bucket_name: {} for bucket in template_buckets
        }
        for weight_results in emitted_results_by_weight.values():
            for result in weight_results:
                bucket_results[result.bucket_name][result.weight_name] = result

        manifest_buckets = []
        css_rules = []
        emitted_bucket_count = 0
        emitted_file_count = 0

        for bucket in template_buckets:
            weight_results = bucket_results[bucket.bucket_name]
            if not weight_results:
                continue

            actual_by_weight: Dict[str, List[int]] = {}
            output_filenames_by_weight: Dict[str, str] = {}

            for weight in WEIGHTS:
                result = weight_results.get(weight["name"])
                if result is None:
                    continue

                emitted_file_count += 1
                output_filenames_by_weight[result.weight_name] = f"w/{result.filename}"
                actual_by_weight[result.weight_name] = result.codepoints
                css_rules.append(
                    {
                        "bucket_name": bucket.bucket_name,
                        "weight_name": result.weight_name,
                        "font_weight": result.font_weight,
                        "filename": result.filename,
                        "unicode_range": format_unicode_range(result.codepoints),
                    }
                )

            if not actual_by_weight:
                continue

            emitted_bucket_count += 1
            emitted_union = sorted(set().union(*[set(cps) for cps in actual_by_weight.values()]))
            manifest_buckets.append(
                {
                    "bucketName": bucket.bucket_name,
                    "sourceTemplateRanges": bucket.source_template_ranges,
                    "actualEmittedRanges": format_codepoint_ranges(emitted_union),
                    "actualEmittedRangesByWeight": {
                        weight_name: format_codepoint_ranges(cps)
                        for weight_name, cps in actual_by_weight.items()
                    },
                    "codepointCount": len(emitted_union),
                    "codepointCountsByWeight": {
                        weight_name: len(cps) for weight_name, cps in actual_by_weight.items()
                    },
                    "outputFilenamesByWeight": output_filenames_by_weight,
                }
            )

        family_name = OUTPUT_FAMILY_NAME
        css_path = output_dir / "style.min.css"
        manifest_path = output_dir / "subset-manifest.json"

        write_css(css_path, family_name, css_rules)
        css_text = css_path.read_text(encoding="utf-8")
        pin_path = write_css_pin(css_path, css_text)

        if args.emit_manifest:
            manifest = {
                "family": family_name,
                "coverageStrategy": args.coverage_strategy,
                "sourceDir": str(source_dir),
                "templateFile": str(template_file),
                "weights": [
                    {
                        "name": weight["name"],
                        "fontWeight": weight["font_weight"],
                        "sourceFile": str(source_paths[weight["name"]]),
                        "outputStem": weight["source_stem"],
                        "fileTag": weight["file_tag"],
                    }
                    for weight in WEIGHTS
                ],
                "buckets": manifest_buckets,
            }
            manifest_path.write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )

        summary = (
            f"Generated {emitted_bucket_count} buckets, {emitted_file_count} WOFF2 files, "
            f"{css_path.name}, and {pin_path.name} in {output_dir}"
        )
        if args.emit_manifest:
            summary += f" with {manifest_path.name}"
        print(summary)
        return output_dir
    finally:
        for font in source_fonts.values():
            font.close()


def main() -> int:
    args = parse_args()
    build(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
