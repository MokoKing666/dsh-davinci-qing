"""Allow ``python -m cli_anything.davinci_resolve`` execution."""

from .davinci_resolve_cli import main

if __name__ == "__main__":
    raise SystemExit(main())
