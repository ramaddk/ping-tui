# ping-tui

A terminal UI for monitoring ping/latency to multiple hosts simultaneously.

## Tech Stack

- Language: Python 3.11+
- TUI framework: Textual
- Package manager: uv
- Async: asyncio (for concurrent, non-blocking pings)

## Project Structure

- `ping_tui/app.py` - Main Textual app and entry point
- `ping_tui/__init__.py` - Python package marker
- `pyproject.toml` - Project config and dependencies
- `.venv/` - Managed by uv, do not edit manually

## Architecture

- Use `textual` for the TUI — reactive components, CSS-based layout
- Use `asyncio.create_subprocess_exec` for non-blocking system ping calls
- Each host runs in its own async worker, results update the UI reactively
- Do not use `subprocess.run` (blocking) inside the TUI event loop

## Code Style

- Type hints on all functions
- Prefer `async def` for anything that does I/O
- Textual widgets go in a `widgets/` folder if more than 2 widget classes
- Keep `main.py` as the app entry point only — no heavy logic there

## Dev Commands

```bash
uv run ping-tui       # run the installed console command
uv run python -m ping_tui.app  # run directly from the package
uv add <package>      # add dependency
uv sync               # install all deps from lockfile
```

## Conventions

- No external ping libraries — use the system `ping` command via subprocess
- Target macOS and Linux (ping flags differ: `-c` on both, but `-W` vs `-w` for timeout)
- Keep host list configurable (CLI args or config file — TBD)
