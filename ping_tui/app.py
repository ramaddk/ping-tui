from textual.app import App, ComposeResult
from textual.widgets import Static, Footer, Button, Label
from textual.containers import Horizontal


class MenuBar(Horizontal):
    """Menu bar with proper spacing."""

    CSS = """
    MenuBar {
        background: $primary;
        color: white;
        height: 1;
        padding: 0 1;
    }
    """

    def compose(self) -> ComposeResult:
        yield Label("[b]File[/b]", id="file-label")
        yield Label("[b]Exit[/b]", id="exit-label")
        yield Label("[b]Help[/b]", id="help-label")
        yield Label("[b]About[/b]", id="about-label")


class PingTUI(App):
    """Main App for Ping TUI."""

    CSS = """
    Screen {
        grid-rows: 1 auto 1fr auto;
    }
    MenuBar {
        background: $primary;
        color: white;
        height: 1;
    }
    """

    def compose(self) -> ComposeResult:
        yield MenuBar()
        yield Static("Ping TUI - Projects will appear here", id="main-display")
        yield Static("", id="content")
        yield Footer()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        btn = event.button.id
        if btn == "exit":
            self.exit()


def main():
    app = PingTUI()
    app.run()


if __name__ == "__main__":
    main()