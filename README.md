# ping-tui

A terminal UI for monitoring ping latency to multiple hosts simultaneously.

## Requirements

- Python 3.11+
- macOS or Linux
- `ping` available in `PATH`

## Run during development

```bash
uv sync
uv run ping-tui
```

## Install as a command

```bash
uv tool install --editable .
ping-tui
```

The installed command can then be called directly from your `PATH`.

## Usage

```bash
ping-tui [OPTIONS] [HOST ...]
```

Examples:

```bash
ping-tui
ping-tui 1.1.1.1 8.8.8.8
ping-tui --interval 5 dr.dk google.com
```

Options:

- `-i, --interval SECONDS` - Seconds between pings, from 1 to 60. Default: `1`.
- `-h, --help` - Show command-line help.
- `--version` - Show the application version.

Hosts can also be added and removed while the application is running.

## Keyboard controls

- `a` - Add host
- `r` - Remove host
- `i` - Configure ping interval
- `c` - Clear host selection
- `Space` - Pause/resume monitoring
- `?` - Show help
- `q` - Quit
- `Ctrl+P` - Open the Textual command palette

In the Hosts panel, press `Enter` on a host to select or deselect it. Multiple hosts may be selected at once. Selected hosts remain emphasized in the plot while unselected hosts fade to gray.

## Plot

The plot shows latency over time using Unicode Braille rendering. Newest results appear on the left and older results move toward the right. History is FIFO, so old points leave the plot when the available width is full. The x-axis displays sparse timestamp labels.

Failed pings are shown as unreachable in the Hosts panel and do not produce a latency point.

## Testing

Run the automated test suite with:

```bash
uv run pytest
```

The tests cover:

- CLI parsing and interval validation
- Ping latency parsing
- Unreachable hosts
- FIFO plot history
- Multiple host selection
- Host history removal

## Screenshots

### Monitoring

![Monitoring view](docs/screenshots/monitoring.png)

### Add host

![Add host dialog](docs/screenshots/add-host.png)

### Statistics

![Statistics view](docs/screenshots/statistics.png)

### Statistics overview

![Statistics overview](docs/screenshots/statistics2.png)
