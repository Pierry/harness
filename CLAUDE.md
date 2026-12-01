# Working on harness

- Scripts use the Python standard library only. No new runtime dependencies.
- Before a commit: `uvx ruff check scripts tests && uvx ruff format --check scripts tests`,
  `uv run --no-project --with pytest python -m pytest -q`, and
  `claude plugin validate . --strict`.
- Skills stay under 150 lines and their description says "Use when".
- Every third-party action, image and plugin is pinned to a commit SHA with a version comment.
  `tests/test_package.py` enforces it.
- `templates/security.yml` and `.github/workflows/security.yml` are the same file. Edit both.
- After changing `scripts/callgraph.sc`, regenerate `tests/fixtures/shop.jsonl` (command in
  `tests/test_graph.py`).
- Bump the version in `.claude-plugin/plugin.json` and `pyproject.toml` together, and add a
  `CHANGELOG.md` entry.
