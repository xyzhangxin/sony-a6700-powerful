"""Run from the directory containing the pblook package."""

import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from . import DEFAULT_DESCRIPTION, Converter
from .cube import identity
from .format import validate_fields


def plan(args):
    source = args.source
    if source.is_dir():
        if args.name or args.label:
            raise ValueError("--name and --label require a single input file")
        paths = sorted(
            (p for p in source.iterdir() if p.is_file() and p.suffix.lower() == ".cube"),
            key=lambda p: (p.name.casefold(), p.name),
        )
    elif source.is_file() and source.suffix.lower() == ".cube":
        paths = [source]
    else:
        raise ValueError("expected a .cube file or a directory")
    if not 1 <= len(paths) <= 999:
        raise ValueError("expected 1 to 999 .cube inputs")
    prefix = "T" if args.toe else "L"
    for index, path in enumerate(paths, 1):
        label = args.label or f"{prefix}{index:03d}"
        title = "暗部" if args.toe else "外观"
        name = args.name or f"{title} {path.stem}"
        try:
            validate_fields(name, label, args.description)
        except ValueError as error:
            raise ValueError(f"{path.name}: {error}") from error
        yield path, name, label


def convert(args):
    converter = Converter(args.base)
    jobs = list(plan(args))
    output = args.output
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"choose a new output directory: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    report = {"model": "ILCE-6700 2.00", "metric": "predicted CIEDE2000", "files": []}
    # An invalid later input must not publish a partially converted batch.
    with TemporaryDirectory(dir=output.parent) as tmp:
        staging = Path(tmp) / "converted"
        staging.mkdir()
        for path, name, label in jobs:
            try:
                data, record = converter.convert(
                    path, name=name, label=label, description=args.description, toe=args.toe
                )
            except (ValueError, RuntimeError) as error:
                raise ValueError(f"{path.name}: {error}") from error
            filename = f"PBL_{label}.pblook"
            (staging / filename).write_bytes(data)
            report["files"].append({**record, "output": filename})
            median = record["predicted"]["rgb"]["median"]
            print(f"{path.name} -> {filename}   predicted median {median:.4f}")
        (staging / "report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        staging.rename(output)
    print(f"Saved {len(jobs)} look(s) and report.json in {output}")


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m pblook", description="Local CUBE to PBLook v2 conversion (ILCE-6700 2.00)"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("identity", help="generate a 17³ reference for export in PowerBox")
    create.add_argument("path", type=Path)
    run = commands.add_parser("convert", help="fit one file or a directory of full-range RGB CUBEs")
    run.add_argument("source", type=Path)
    run.add_argument("--base", required=True, type=Path, help="identity .pblook exported from PowerBox")
    run.add_argument("-o", "--output", required=True, type=Path, help="new directory")
    run.add_argument("--name", help="display name containing Chinese, up to 63 bytes (single file)")
    run.add_argument("--label", help="one to four characters, e.g. C01 (single file)")
    run.add_argument("--description", default=DEFAULT_DESCRIPTION)
    run.add_argument("--toe", action="store_true", help="experimental shadow curve and neutral-axis fit")
    args = parser.parse_args(argv)
    try:
        if args.command == "identity":
            if args.path.suffix.lower() != ".cube":
                raise ValueError("use a .cube extension")
            with args.path.open("x", encoding="ascii", newline="\n") as out:
                out.write(identity())
            print(f"Export {args.path} as a v2 .pblook in PowerBox, then supply it with --base.")
        else:
            convert(args)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"pblook: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
