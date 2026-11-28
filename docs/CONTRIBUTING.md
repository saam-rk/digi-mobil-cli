# Contributing

## Environment

```bash
uv sync                 # creates .venv with the development dependencies
uv run digi --help
uv run pytest           # tests
uv run ruff check .     # lint
uv run ruff format .    # formatting
```

## Structure

```
src/digi_cli/
  cli.py            # Typer app and global options
  commands/         # one module per command group
  api/client.py     # HTTP, response envelope, errors
  api/endpoints.py  # allowed and blocked routes
  models.py         # normalizers → dataclasses
  output.py         # JSON vs Rich, errors
  ui.py / theme.py  # visual components and DIGI palette
  session.py        # import, save and load the session
tests/
  fixtures/         # SYNTHETIC responses
```

## Rules about personal data (mandatory)

1. **Never** commit real responses. If you capture one to debug, anonymize it first:
   numbers → `600000001`, names → `First Last`, DNI → `00000000T`, emails → `user@example.com`,
   tokens → `eyJhbGciOiJIUzI1NiJ9.e30.sig`, amounts → round values.
2. Do not commit `*.har`, `session.json` or the `captures/` folder: they are in `.gitignore`.
3. Before opening a PR, search the diff: `git diff | grep -Ei "eyJ|[0-9]{8}[A-Z]|6[0-9]{8}|@"`.

## Adding a command

1. Route in `api/endpoints.py` (if it is read-only) and a method in `DigiClient`.
2. Normalizer in `models.py`, tolerant: use `pick()` for the field aliases and do not raise `KeyError`.
3. Command in `commands/`, with output through `output.emit(data, render=...)`.
4. Synthetic fixture and a test in `tests/`.
5. Document it in `docs/COMMANDS.md`.

Write commands must follow the safeguards in `ROADMAP.md`.
