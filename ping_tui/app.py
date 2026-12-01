import argparse
import asyncio
from collections.abc import Sequence
from datetime import datetime, timedelta

from textual.app import App, ComposeResult
from textual.reactive import reactive
from textual import events
from textual.command import Hit, Provider
from textual.worker import Worker
from textual.containers import Container, Horizontal, Vertical, ScrollableContainer
from textual.widgets import Button, Checkbox, Footer, Input, Label, ListItem, ListView, Static
from textual.screen import ModalScreen
from rich.text import Text

from .models import PingResult
from .ping import ping, resolve_hop, trace_route
from .history import append_result, clear_history, lifetime_graph, load_history, summarize_results


def record_ping_statistics(
    statistics: dict[str, float | int], samples: list[float], latency_ms: float | None
) -> None:
    """Record one ping attempt and update cumulative statistics."""
    statistics["total"] += 1
    if latency_ms is None:
        statistics["failed"] += 1
    else:
        samples.append(latency_ms)
        del samples[:-100]
        statistics["successful"] += 1
        statistics["minimum"] = min(samples)
        statistics["average"] = sum(samples) / len(samples)
        statistics["maximum"] = max(samples)
    statistics["loss"] = statistics["failed"] / statistics["total"] * 100


class PingCommands(Provider):
    """Expose application actions in the command palette."""

    COMMANDS = (
        ("Add host", "action_add_host", "Add a host to monitor"),
        ("Add tracetoute", "action_add_tracetoute", "Discover and add traceroute hops"),
        ("Remove host", "action_remove_host", "Remove a host"),
        ("Set ping interval", "action_configure_interval", "Configure interval from 1 to 60 seconds"),
        ("Clear host selection", "action_clear_selection", "Deselect all hosts"),
        ("Show statistics", "action_show_statistics", "Show ping and packet-loss statistics"),
        ("Clear history", "action_clear_history", "Delete persistent ping history"),
        ("Pause/resume monitoring", "action_toggle_pause", "Pause or resume monitoring"),
        ("Show help", "action_show_help", "Show keyboard shortcuts"),
        ("Quit", "action_quit", "Exit Ping-TUI"),
    )

    async def search(self, query: str):
        matcher = self.matcher(query)
        for name, action, help_text in self.COMMANDS:
            if (match := matcher.match(name)) > 0:
                yield Hit(match, matcher.highlight(name), getattr(self.app, action), help=help_text)

    async def discover(self):
        for name, action, help_text in self.COMMANDS:
            yield Hit(1.0, name, getattr(self.app, action), help=help_text)


class AddHostScreen(ModalScreen[str | None]):
    """Screen for entering a host name."""

    CSS = """
    AddHostScreen {
        align: center middle;
    }

    #dialog {
        width: 50;
        height: auto;
        padding: 1 2;
        background: $surface;
        border: thick $primary;
    }

    #dialog Label {
        margin-bottom: 1;
    }
    """

    def on_key(self, event: events.Key) -> None:
        if event.key == "escape":
            self.dismiss(None)
            event.stop()

    def compose(self) -> ComposeResult:
        with Container(id="dialog"):
            yield Label("Add host")
            yield Input(placeholder="Hostname or IP address", id="host-input")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        host = event.value.strip()
        self.dismiss(host or None)


class TraceSlider(Static):
    """Small keyboard- and mouse-driven integer slider."""

    value = reactive(1)

    def __init__(
        self,
        minimum: int,
        maximum: int,
        value: int,
        label_id: str,
        prefix: str,
        **kwargs: object,
    ) -> None:
        super().__init__(markup=False, **kwargs)
        self.minimum = minimum
        self.maximum = maximum
        self.value = value
        self.label_id = label_id
        self.prefix = prefix

    def on_mount(self) -> None:
        self._refresh()

    def watch_value(self, value: int) -> None:
        self._refresh()
        if self.is_attached:
            self.parent.query_one(f"#{self.label_id}", Label).update(f"{self.prefix}: {value}{' s' if self.prefix == 'Timeout' else ''}")

    def _refresh(self) -> None:
        width = max(10, self.content_size.width)
        position = round((self.value - self.minimum) / (self.maximum - self.minimum) * (width - 1))
        self.update("━" * position + "█" + "─" * (width - position - 1))

    def _set_from_x(self, x: int) -> None:
        width = max(1, self.content_size.width - 1)
        value = self.minimum + round((self.maximum - self.minimum) * max(0, min(x, width)) / width)
        self.value = max(self.minimum, min(self.maximum, value))

    def on_click(self, event: events.Click) -> None:
        self._set_from_x(event.x)
        event.stop()

    def on_key(self, event: events.Key) -> None:
        if event.key in {"left", "down"}:
            self.value = max(self.minimum, self.value - 1)
        elif event.key in {"right", "up"}:
            self.value = min(self.maximum, self.value + 1)


class TraceRouteScreen(ModalScreen[list[str] | None]):
    """Discover, resolve, and select traceroute hops for monitoring."""

    CSS = """
    TraceRouteScreen { align: center middle; }
    #traceroute-dialog {
        width: 70;
        height: 80%;
        padding: 1 2;
        background: $surface;
        border: thick $primary;
    }
    #trace-scroll { height: 1fr; overflow-y: auto; }
    #hop-list { height: auto; min-height: 3; margin-top: 1; margin-bottom: 1; }
    #trace-status { height: auto; }
    .trace-setting { height: 3; }
    .trace-setting Label { width: 18; }
    .trace-setting TraceSlider { width: 1fr; }
    """

    def __init__(self) -> None:
        super().__init__()
        self.hops: list[str] = []
        self.hop_labels: list[str] = []

    def on_key(self, event: events.Key) -> None:
        if event.key == "escape":
            self.dismiss(None)
            event.stop()

    def compose(self) -> ComposeResult:
        with Container(id="traceroute-dialog"):
            with ScrollableContainer(id="trace-scroll"):
                yield Input(placeholder="Endpoint", id="endpoint-input")
                with Horizontal(classes="trace-setting"):
                    yield Label("Max hops: 12", id="max-hops-label")
                    yield TraceSlider(1, 30, 12, "max-hops-label", "Max hops", id="max-hops")
                with Horizontal(classes="trace-setting"):
                    yield Label("Timeout: 20 s", id="timeout-label")
                    yield TraceSlider(5, 60, 20, "timeout-label", "Timeout", id="trace-timeout")
                yield Label("Enter an endpoint to discover its route", id="trace-status")
                yield ListView(id="hop-list")
                yield Button("Add all", id="add-all", variant="primary", disabled=True)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        endpoint = event.value.strip()
        if endpoint:
            max_hops = self.query_one("#max-hops", TraceSlider).value
            timeout = self.query_one("#trace-timeout", TraceSlider).value
            self.run_worker(self._discover(endpoint, max_hops, timeout), exclusive=True)

    async def _discover(self, endpoint: str, max_hops: int, timeout: int) -> None:
        status = self.query_one("#trace-status", Label)
        status.update(f"Tracing {endpoint}…")
        self.query_one("#add-all", Button).disabled = True
        try:
            addresses = await trace_route(endpoint, max_hops=max_hops, timeout=timeout)
            resolved, results = await asyncio.gather(
                asyncio.gather(*(resolve_hop(hop) for hop in addresses)),
                asyncio.gather(*(ping(hop) for hop in addresses)),
            )
        except (OSError, ValueError) as error:
            status.update(f"Traceroute failed: {error}")
            return
        self.hops = list(dict.fromkeys(addresses))
        result_by_hop = dict(zip(addresses, results))
        self.hop_labels = [
            f"{resolved[addresses.index(hop)]} — "
            f"{result_by_hop[hop].latency_ms:.1f} ms" if result_by_hop[hop].latency_ms is not None
            else f"{resolved[addresses.index(hop)]} — timeout"
            for hop in self.hops
        ]
        hop_list = self.query_one("#hop-list", ListView)
        await hop_list.clear()
        await hop_list.mount(*(ListItem(Checkbox(label, value=True), id=f"hop-{index}") for index, label in enumerate(self.hop_labels)))
        status.update(f"Discovered {len(self.hops)} hop(s)")
        self.query_one("#add-all", Button).disabled = not self.hops

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "add-all":
            selected = [
                hop
                for index, hop in enumerate(self.hops)
                if self.query_one(f"#hop-{index} Checkbox", Checkbox).value
            ]
            self.dismiss(selected)


class RemoveHostScreen(ModalScreen[str | None]):
    """Screen for selecting a host to remove."""

    CSS = """
    RemoveHostScreen {
        align: center middle;
    }

    #dialog {
        width: 50;
        height: auto;
        max-height: 80%;
        padding: 1 2;
        background: $surface;
        border: thick $primary;
    }

    #dialog Label {
        margin-bottom: 1;
    }

    #host-list {
        height: auto;
        max-height: 15;
    }
    """

    def __init__(self, hosts: list[str]) -> None:
        super().__init__()
        self.hosts = hosts

    def on_key(self, event: events.Key) -> None:
        if event.key == "escape":
            self.dismiss(None)
            event.stop()

    def compose(self) -> ComposeResult:
        with Container(id="dialog"):
            yield Label("Remove host")
            yield ListView(
                *(ListItem(Label(host), id=f"host-{index}") for index, host in enumerate(self.hosts)),
                id="host-list",
            )

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        item_id = event.item.id
        if item_id is not None:
            self.dismiss(self.hosts[int(item_id.removeprefix("host-"))])


class StatisticsScreen(ModalScreen[None]):
    """Display cumulative ping statistics for all configured hosts."""

    CSS = """
    StatisticsScreen {
        align: center middle;
    }

    #dialog {
        width: 72;
        height: 80%;
        max-height: 80%;
        padding: 1 2;
        background: $surface;
        border: thick $primary;
    }

    #statistics {
        height: 1fr;
        overflow-y: scroll;
    }
    """

    def __init__(
        self,
        statistics: dict[str, dict[str, float | int]],
        history: dict[str, list[PingResult]],
    ) -> None:
        super().__init__()
        self.statistics = statistics
        self.history = history
        self.range_name = "session"

    def on_key(self, event: events.Key) -> None:
        if event.key == "escape":
            self.dismiss(None)
            event.stop()

    def _range_history(self) -> dict[str, list[PingResult]]:
        if self.range_name == "lifetime":
            return self.history
        age = {"24 hours": timedelta(hours=24), "7 days": timedelta(days=7)}.get(self.range_name)
        if age is None:
            return {host: results for host, results in self.history.items() if host in self.statistics}
        cutoff = datetime.now() - age
        return {host: [result for result in results if result.timestamp >= cutoff] for host, results in self.history.items()}

    def _render_statistics(self) -> str:
        history = self._range_history()
        lines = [f"Statistics — {self.range_name}", ""]
        current = {host: summarize_results(results) for host, results in history.items() if host in self.statistics}
        total = summarize_results([result for results in history.values() for result in results])
        lines.extend(["All hosts", f"  Total: {total['total']}   Successful: {total['successful']}   Failed: {total['failed']}", f"  Loss: {total['loss']:.1f}%   Min: {total['minimum']:.1f} ms   Average: {total['average']:.1f} ms   Max: {total['maximum']:.1f} ms", ""])
        for host, values in current.items():
            lines.extend(
                [
                    host,
                    f"  Total: {values['total']}   Successful: {values['successful']}   Failed: {values['failed']}",
                    f"  Loss: {values['loss']:.1f}%   Min: {values['minimum']:.1f} ms   Average: {values['average']:.1f} ms   Max: {values['maximum']:.1f} ms",
                    "",
                ]
            )
        if not current:
            lines.append("No hosts configured")
        lines.extend(["", "Lifetime latency", ""])
        lines.extend(lifetime_graph(self.history))
        return "\n".join(lines)

    def compose(self) -> ComposeResult:
        with Container(id="dialog"):
            with Horizontal(id="range-buttons"):
                for name in ("session", "24 hours", "7 days", "lifetime"):
                    yield Button(name.title(), id=f"range-{name.replace(' ', '-')}")
            with ScrollableContainer(id="statistics"):
                yield Static(self._render_statistics())
            yield Label("Press Escape to close")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.range_name = event.button.id.removeprefix("range-").replace("-", " ")
        self.query_one("#statistics", ScrollableContainer).query_one(Static).update(self._render_statistics())


class ScatterPlot(Static):
    """Responsive Unicode half-block scatter plot."""

    DEFAULT_CSS = """
    ScatterPlot {
        width: 1fr;
        height: 100%;
        padding: 1;
        border: round $primary;
    }
    """

    COLORS = ("cyan", "green", "yellow", "magenta", "blue", "red")

    def __init__(self) -> None:
        super().__init__(id="scatter-plot")
        self.results: dict[str, list[PingResult]] = {}
        self.selected_hosts: set[str] = set()
        self.animation_interval = 0.05

    def on_mount(self) -> None:
        self.set_interval(self.animation_interval, self._animate)

    def _animate(self) -> None:
        if self.results:
            self.update(self._render_plot())

    def set_selected_hosts(self, hosts: set[str]) -> None:
        self.selected_hosts = hosts.copy()
        self.update(self._render_plot())

    def add_result(self, host: str, result: PingResult) -> None:
        history = self.results.setdefault(host, [])
        history.append(result)

        # Keep only the samples that can fit across the visible plot.
        # The newest sample is retained at the left; the oldest falls out.
        capacity = max(1, self.size.width - 8)
        del history[:-capacity]
        self.update(self._render_plot())

    def remove_host(self, host: str) -> None:
        self.results.pop(host, None)
        self.update(self._render_plot())

    def on_resize(self) -> None:
        if self.size.width and self.size.height:
            self.update(self._render_plot())

    def _render_plot(self) -> Text:
        # Use the widget dimensions so the plot fills the available area.
        width = max(10, self.size.width - 8)
        rows = max(4, self.size.height - 3)
        height = rows
        values = [
            result.latency_ms
            for history in self.results.values()
            for result in history
            if result.latency_ms is not None
        ]
        maximum = self._axis_maximum(values)
        lines: dict[tuple[int, int], tuple[str, str]] = {}
        points: dict[tuple[int, int], str] = {}
        failed_points: dict[tuple[int, int], str] = {}
        dot_width = width * 2
        dot_height = rows * 4
        all_results = [
            result
            for history in self.results.values()
            for result in history
            if result.latency_ms is not None
        ]
        now = datetime.now()
        capacity = max(1, width)
        interval = self.app.ping_interval if self.is_attached else 1
        time_span = max(60.0, interval * capacity)

        for host_index, (host, history) in enumerate(self.results.items()):
            host_color = self.COLORS[host_index % len(self.COLORS)]
            color = host_color if not self.selected_hosts or host in self.selected_hosts else "bright_black"
            # Render newest samples on the left and older samples to the right.
            plot_points: list[tuple[int, int]] = []
            for result in history:
                age = max(0.0, (now - result.timestamp).total_seconds())
                x = dot_width - 1 - round(age * (dot_width - 1) / time_span)
                x = min(dot_width - 1, max(0, x))
                if result.latency_ms is None:
                    failed_points[(x, dot_height - 1)] = "bright_black"
                    plot_points.clear()
                    continue
                y = dot_height - 1 - round((result.latency_ms / maximum) * (dot_height - 1))
                plot_points.append((x, y))

            for start, end in zip(plot_points, plot_points[1:]):
                x0, y0 = start
                x1, y1 = end
                steps = max(abs(x1 - x0), abs(y1 - y0), 1)
                for step in range(steps + 1):
                    x = round(x0 + (x1 - x0) * step / steps)
                    y = round(y0 + (y1 - y0) * step / steps)
                    lines[(x, y)] = ("⠂", color)

            for point in plot_points:
                points[point] = color

        braille_masks = {
            (0, 0): 0x01, (0, 1): 0x02, (0, 2): 0x04,
            (1, 0): 0x08, (1, 1): 0x10, (1, 2): 0x20,
            (0, 3): 0x40, (1, 3): 0x80,
        }
        text = Text(f"Latency 0-{maximum:.0f} ms\n", style="bold")
        for row in range(rows):
            value = maximum * (rows - 1 - row) / max(1, rows - 1)
            text.append(f"{value:5.0f} │")
            for column in range(width):
                mask = 0
                color = None
                for dot_y in range(4):
                    for dot_x in range(2):
                        point = (column * 2 + dot_x, row * 4 + dot_y)
                        if point in points:
                            mask |= braille_masks[(dot_x, dot_y)]
                            color = points[point]
                        elif point in lines:
                            mask |= braille_masks[(dot_x, dot_y)]
                            color = lines[point][1]
                        elif point in failed_points:
                            mask |= braille_masks[(dot_x, dot_y)]
                            color = failed_points[point]
                text.append(chr(0x2800 + mask) if mask else " ", style=color)
            text.append("\n")

        text.append("    0 └" + "─" * width + "\n")
        self._append_time_axis(text, width)
        return text

    @staticmethod
    def _axis_maximum(values: list[float | None]) -> float:
        """Return a readable dynamic upper bound for the latency axis."""
        maximum = max((value for value in values if value is not None), default=0.0)
        target = maximum * 1.2
        bounds = (10.0, 25.0, 50.0, 100.0, 250.0, 500.0, 1000.0)
        for bound in bounds:
            if target <= bound:
                return bound

        magnitude = 10 ** int(len(str(int(target))) - 1)
        return float(((int(target) + magnitude - 1) // magnitude) * magnitude)

    def _append_time_axis(self, text: Text, width: int) -> None:
        """Render a small number of timestamp labels along the x-axis."""
        history = [
            result
            for host_history in self.results.values()
            for result in host_history
        ]
        history = [
            result
            for host_history in self.results.values()
            for result in host_history
        ]
        history.sort(key=lambda result: result.timestamp)
        timestamps = [result.timestamp for result in history]
        if not timestamps:
            text.append("       time / sample")
            return

        labels = [timestamp.strftime("%H:%M:%S") for timestamp in timestamps]
        axis = [" " for _ in range(width)]
        label_count = min(5, len(labels))
        for label_index in range(label_count):
            sample_index = round(label_index * (len(labels) - 1) / max(1, label_count - 1))
            x = width - 1 - round(sample_index * (width - 1) / max(1, len(labels) - 1))
            label = labels[sample_index]
            start = max(0, min(width - len(label), x - len(label) // 2))
            for offset, character in enumerate(label):
                axis[start + offset] = character

        text.append("       " + "".join(axis))


class HostPanel(Vertical):
    """Sidebar displaying configured hosts."""

    def compose(self) -> ComposeResult:
        yield Label("Hosts", id="hosts-title")
        yield ListView(id="hosts-list")


class IntervalScreen(ModalScreen[int | None]):
    """Screen for configuring the ping interval."""

    CSS = """
    IntervalScreen {
        align: center middle;
    }

    #dialog {
        width: 50;
        height: auto;
        padding: 1 2;
        background: $surface;
        border: thick $primary;
    }
    """

    def compose(self) -> ComposeResult:
        with Container(id="dialog"):
            yield Label("Ping interval (1-60 seconds)")
            yield Input(placeholder="Seconds", id="interval-input")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        try:
            interval = int(event.value)
        except ValueError:
            self.notify("Enter a number from 1 to 60", severity="error")
            return
        if not 1 <= interval <= 60:
            self.notify("Enter a number from 1 to 60", severity="error")
            return
        self.dismiss(interval)


class PingTUI(App):
    """Main application for Ping-TUI."""

    COMMANDS = {PingCommands}

    def __init__(self, hosts: Sequence[str] = (), interval: int = 1) -> None:
        super().__init__()
        self.initial_hosts = tuple(hosts)
        self.initial_interval = interval

    BINDINGS = [
        ("a", "add_host", "Add host"),
        ("r", "remove_host", "Remove host"),
        ("i", "configure_interval", "Set ping interval"),
        ("c", "clear_selection", "Clear host selection"),
        ("s", "show_statistics", "Show statistics"),
        ("space", "toggle_pause", "Pause/resume"),
        ("?", "show_help", "Help"),
        ("q", "quit", "Quit"),
    ]

    CSS = """
    Screen {
        layout: vertical;
    }

    #pause-indicator {
        height: 1;
        color: yellow;
        text-style: bold;
        content-align: center middle;
    }

    #workspace {
        height: 1fr;
    }

    #empty-state {
        width: 1fr;
        height: 100%;
        content-align: center middle;
    }

    HostPanel {
        width: 28;
        height: 100%;
        padding: 1;
        border: round $primary;
    }

    #hosts-list .cyan { color: cyan; }
    #hosts-list .green { color: green; }
    #hosts-list .yellow { color: yellow; }
    #hosts-list .magenta { color: magenta; }
    #hosts-list .blue { color: blue; }
    #hosts-list .red { color: red; }

    #hosts-title {
        text-style: bold;
        margin-bottom: 1;
    }

    #hosts-list {
        height: 1fr;
        background: transparent;
    }

    #hosts-list > ListItem {
        background: transparent;
    }

    #hosts-list > ListItem:hover {
        background: transparent;
    }

    #hosts-list > ListItem.-highlight,
    #hosts-list > ListItem.selected {
        background: $boost;
    }
    """

    def compose(self) -> ComposeResult:
        yield Label("", id="pause-indicator")
        with Horizontal(id="workspace"):
            yield Static("Add a host to begin", id="empty-state")
            yield HostPanel()
        yield Footer()

    def on_mount(self) -> None:
        self.hosts: list[str] = []
        self.host_status: dict[str, bool | None] = {}
        self.host_latency: dict[str, float | None] = {}
        self.host_samples: dict[str, list[float]] = {}
        self.host_statistics: dict[str, dict[str, float | int]] = {}
        self.lifetime_history: dict[str, list[PingResult]] = {}
        self.host_labels: dict[str, Label] = {}
        self.host_workers: dict[str, Worker[None]] = {}
        self.selected_hosts: set[str] = set()
        self.ping_interval = self.initial_interval
        self.monitoring_paused = False
        self._refresh_host_panel()
        self.run_worker(self._load_lifetime_history(), exclusive=False)
        for host in self.initial_hosts:
            self._add_host(host)

    def _add_host(self, host: str) -> None:
        host = host.strip()
        if not host or host in self.hosts:
            return
        self.hosts.append(host)
        self.host_status[host] = None
        self.host_latency[host] = None
        self.host_samples[host] = []
        self.host_statistics[host] = {
            "total": 0,
            "successful": 0,
            "failed": 0,
            "minimum": 0.0,
            "average": 0.0,
            "maximum": 0.0,
            "loss": 0.0,
        }
        self._refresh_host_panel()
        self._initialize_scatter_plot()
        self.host_workers[host] = self.run_worker(
            self._monitor_host(host), name=f"monitor-{len(self.host_workers)}", exclusive=False
        )

    def action_add_host(self) -> None:
        self.push_screen(AddHostScreen(), self._host_added)

    def action_add_tracetoute(self) -> None:
        self.push_screen(TraceRouteScreen(), self._tracetoute_added)

    def _tracetoute_added(self, hops: list[str] | None) -> None:
        for hop in hops or []:
            self._add_host(hop)
        if hops:
            self.notify(f"Added {len(hops)} traceroute hop(s)")

    def _host_added(self, host: str | None) -> None:
        if host is not None and host not in self.hosts:
            self._add_host(host)
            self.notify(f"Added host: {host}")

    def _initialize_scatter_plot(self) -> None:
        if self.query("#scatter-plot"):
            return

        workspace = self.query_one("#workspace", Horizontal)
        self.query_one("#empty-state", Static).remove()
        host_panel = workspace.query_one(HostPanel)
        workspace.mount(ScatterPlot(), before=host_panel)

    def action_remove_host(self) -> None:
        if not self.hosts:
            self.notify("No hosts", severity="warning")
            return
        self.push_screen(RemoveHostScreen(self.hosts.copy()), self._host_removed)

    def _host_removed(self, host: str | None) -> None:
        if host is not None:
            self.hosts.remove(host)
            self.host_status.pop(host, None)
            self.host_latency.pop(host, None)
            self.host_samples.pop(host, None)
            self.host_statistics.pop(host, None)
            worker = self.host_workers.pop(host, None)
            if worker is not None:
                worker.cancel()
            self.selected_hosts.discard(host)
            if self.query("#scatter-plot"):
                self.query_one("#scatter-plot", ScatterPlot).set_selected_hosts(self.selected_hosts)
            if self.query("#scatter-plot"):
                self.query_one("#scatter-plot", ScatterPlot).remove_host(host)
            self._refresh_host_panel()
            self.notify(f"Removed host: {host}")

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        index = event.list_view.index
        if index is None or not 0 <= index < len(self.hosts):
            return
        host = self.hosts[index]
        if host in self.selected_hosts:
            self.selected_hosts.remove(host)
        else:
            self.selected_hosts.add(host)
        self._refresh_host_panel()
        if self.query("#scatter-plot"):
            self.query_one("#scatter-plot", ScatterPlot).set_selected_hosts(self.selected_hosts)

    def _refresh_host_panel(self) -> None:
        host_list = self.query_one("#hosts-list", ListView)
        items = list(host_list.children)

        if len(items) != len(self.hosts) or set(self.host_labels) != set(self.hosts):
            host_list.clear()
            self.host_labels.clear()
            for index, host in enumerate(self.hosts):
                color = ScatterPlot.COLORS[index % len(ScatterPlot.COLORS)]
                label = Label("", markup=False, classes="host-row")
                self.host_labels[host] = label
                host_list.mount(ListItem(label, classes=color))

        for index, host in enumerate(self.hosts):
            status = self.host_status.get(host)
            icon = "…" if status is None else "●" if status else "✕"
            samples = self.host_samples.get(host, [])
            average = sum(samples) / len(samples) if samples else None
            latency_text = f" {average:.1f} ms avg" if average is not None else "timeout" if status is False else ""
            row = list(host_list.children)[index]
            if host in self.selected_hosts:
                row.add_class("selected")
            else:
                row.remove_class("selected")
            row_width = max(1, host_list.content_size.width)
            left = f"  {icon} {host}"
            self.host_labels[host].update(f"{left:<{max(1, row_width - len(latency_text))}}{latency_text}")

    async def _monitor_host(self, host: str) -> None:
        while host in self.hosts:
            if self.monitoring_paused:
                await asyncio.sleep(0.1)
                continue
            result = await ping(host)
            if host not in self.hosts:
                return
            if host not in self.hosts:
                return
            self.host_status[host] = result.latency_ms is not None
            self.host_latency[host] = result.latency_ms
            statistics = self.host_statistics[host]
            samples = self.host_samples.setdefault(host, [])
            record_ping_statistics(statistics, samples, result.latency_ms)
            self.lifetime_history.setdefault(host, []).append(result)
            await append_result(host, result)
            self.query_one("#scatter-plot", ScatterPlot).add_result(host, result)
            self._refresh_host_panel()
            await asyncio.sleep(self.ping_interval)

    def action_configure_interval(self) -> None:
        self.push_screen(IntervalScreen(), self._interval_changed)

    def _interval_changed(self, interval: int | None) -> None:
        if interval is not None:
            self.ping_interval = interval
            self.notify(f"Ping interval: {interval} seconds")

    async def _load_lifetime_history(self) -> None:
        self.lifetime_history = await load_history()

    def action_show_statistics(self) -> None:
        hosts = set(self.hosts)
        statistics = {host: values for host, values in self.host_statistics.items() if host in hosts}
        history = {host: values for host, values in self.lifetime_history.items() if host in hosts}
        self.push_screen(StatisticsScreen(statistics, history))

    def action_clear_selection(self) -> None:
        self.selected_hosts.clear()
        self._refresh_host_panel()
        if self.query("#scatter-plot"):
            self.query_one("#scatter-plot", ScatterPlot).set_selected_hosts(self.selected_hosts)
        self.notify("Host selection cleared")

    def action_toggle_pause(self) -> None:
        self.monitoring_paused = not self.monitoring_paused
        state = "paused" if self.monitoring_paused else "resumed"
        self.notify(f"Monitoring {state}")
        self.query_one("#pause-indicator", Label).update("⏸ PAUSED" if self.monitoring_paused else "")

    async def _clear_history(self) -> None:
        await clear_history()
        self.lifetime_history.clear()
        self.notify("History cleared")

    def action_clear_history(self) -> None:
        self.run_worker(self._clear_history(), exclusive=False)

    def on_unmount(self) -> None:
        for worker in self.host_workers.values():
            worker.cancel()
        self.host_workers.clear()

    def action_show_help(self) -> None:
        self.notify("Ctrl+P palette | A add | R remove | I interval | C clear selection | Space pause | Q quit")


def parse_args(args: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse and validate command-line arguments."""
    parser = argparse.ArgumentParser(
        prog="ping-tui",
        description="Monitor ping latency to multiple hosts.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version="ping-tui 0.1.0",
    )
    parser.add_argument(
        "-i",
        "--interval",
        type=int,
        default=1,
        metavar="SECONDS",
        help="Seconds between pings (1-60, default: 1).",
    )
    parser.add_argument(
        "hosts",
        nargs="*",
        metavar="HOST",
        help="Hostname or IP address to monitor.",
    )
    parsed = parser.parse_args(args)
    if not 1 <= parsed.interval <= 60:
        parser.error("--interval must be between 1 and 60 seconds")
    invalid_hosts = [host for host in parsed.hosts if not host.strip()]
    if invalid_hosts:
        parser.error("HOST arguments must not be empty")
    return parsed


def main() -> None:
    options = parse_args()
    PingTUI(options.hosts, options.interval).run()


if __name__ == "__main__":
    main()