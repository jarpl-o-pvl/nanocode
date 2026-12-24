"""ASCII splash screen with animation, shown when NanoCode starts."""

from __future__ import annotations

import time

from .ui import Console

LOGO = (
    "   ███╗   ██╗ █████╗ ███╗   ██╗ ██████╗  ██████╗ ██████╗ ███████╗",
    "   ████╗  ██║██╔══██╗████╗  ██║██╔═══██╗██╔════╝██╔════╝██╔════╝",
    "   ██╔██╗ ██║███████║██╔██╗ ██║██║   ██║██║     ██║     █████╗  ",
    "   ██║╚██╗██║██╔══██║██║╚██╗██║██║   ██║██║     ██║     ██╔══╝  ",
    "   ██║ ╚████║██║  ██║██║ ╚████║╚██████╔╝╚██████╗╚██████╗███████╗",
    "   ╚═╝  ╚═══╝╚═╝  ╚═╝╚═╝  ╚═══╝ ╚═════╝  ╚═════╝ ╚═════╝╚══════╝",
)

MASCOT = (
    "          .-\"\"\"\"-.",
    "         /        \\",
    "        |   O  O   |",
    "        |     ∆    |",
    "         \\  `--'  /",
    "          `-....-'",
    "         /  |  |  \\",
    "        /   |  |   \\",
)

GRADIENT = ("35", "36", "33", "32", "34", "35")


def show_splash(console: Console, version: str = "") -> None:
    """Print the animated NanoCode splash screen."""
    tty = bool(getattr(console.out, "isatty", lambda: False)())
    animate = console.color and tty

    if animate:
        for index, line in enumerate(LOGO):
            code = GRADIENT[index % len(GRADIENT)]
            console.raw(console._c(line, code) + "\n")
            time.sleep(0.02)
        console.line()
        for line in MASCOT:
            console.raw(console._c(line, "36") + "\n")
            time.sleep(0.015)
    else:
        for line in LOGO:
            console.line(line)
        console.line()
        for line in MASCOT:
            console.line(line)

    if version:
        console.line()
        console.line(f"  NanoCode {version}", "bold")
        console.dim("  terminal AI · 5 roles · 50 agents · free models")
