from scripts.explain_pipeline import main as explain_pipeline
from scripts.validate_config import main as validate_config
from engine.exceptions import EngineError as PipelineError
from scripts.run_pipeline import main as run_pipeline
from pathlib import Path
import argparse
import sys


def _existing_file(path: str) -> Path:
    p = Path(path)
    if not p.exists():
        raise argparse.ArgumentTypeError(f"File not found: {path}")
    return p


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="excel-engine",
        description="Configuration-driven Excel transformation engine",
    )
    subparsers = parser.add_subparsers(dest="command", required=True, help="Available commands")

    run_parser = subparsers.add_parser("run", help="Execute a pipeline and generate output")
    run_parser.add_argument("config", type=_existing_file, help="Pipeline YAML configuration file")
    run_parser.add_argument("--dry-run", action="store_true", help="Validate and explain without writing output")

    validate_parser = subparsers.add_parser("validate", help="Validate pipeline configuration only")
    validate_parser.add_argument("config", type=_existing_file, help="Pipeline YAML configuration file")
    validate_parser.add_argument("--semantic-only", action="store_true", help="Run semantic validation only")

    explain_parser = subparsers.add_parser("explain", help="Print execution plan for a pipeline")
    explain_parser.add_argument("config", type=_existing_file, help="Pipeline YAML configuration file")
    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "run":
            run_pipeline(config_path=str(args.config), dry_run=args.dry_run)
        elif args.command == "validate":
            validate_config(config_path=str(args.config), semantic_only=args.semantic_only)
        elif args.command == "explain":
            explain_pipeline(config_path=str(args.config))
        else:
            parser.error(f"Unknown command: {args.command}")
    except PipelineError as exc:
        print(f"[PIPELINE ERROR] {exc}", file=sys.stderr)
        sys.exit(2)
    except Exception as exc:
        print(f"[UNEXPECTED ERROR] {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()