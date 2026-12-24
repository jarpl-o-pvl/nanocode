"""Terminal input/output helpers for NanoCode."""

from __future__ import annotations

import os
import re
import select as _select
import sys
import termios
import threading
import time
import tty
from typing import TextIO


class Console:
    """Small console wrapper that works with real terminals and StringIO."""

    def __init__(
        self,
        inp: TextIO | None = None,
        out: TextIO | None = None,
        err: TextIO | None = None,
        color: bool | None = None,
        animation: bool | None = None,
    ) -> None:
        self.inp = inp if inp is not None else sys.stdin
        self.out = out if out is not None else sys.stdout
        self.err = err if err is not None else sys.stderr
        if color is None:
            color = (
                hasattr(self.out, "isatty")
                and self.out.isatty()
                and not os.environ.get("NO_COLOR")
                and os.environ.get("TERM") != "dumb"
            )
        self.color = bool(color)
        if animation is None:
            animation = (
                not os.environ.get("NANOCODE_NO_ANIMATION")
                and not os.environ.get("NO_ANIMATION")
            )
        self.animation = bool(animation)
        self._lock = threading.RLock()
        self.log_lines: list[str] = []

    def _c(self, text: str, code: str) -> str:
        if not self.color:
            return text
        return f"\033[{code}m{text}\033[0m"

    def line(self, text: str = "", style: str | None = None, *, end: str = "\n") -> None:
        styles = {
            "bold": "1",
            "dim": "2",
            "red": "31",
            "green": "32",
            "yellow": "33",
            "cyan": "36",
            "magenta": "35",
        }
        if style and style in styles:
            text = self._c(text, styles[style])
        with self._lock:
            self.out.write(text + end)
            self.out.flush()

    def raw(self, text: str) -> None:
        with self._lock:
            self.out.write(text)
            self.out.flush()

    def log(self, text: str) -> None:
        """Write one timestamped line to the mini-log of actions."""
        stamp = time.strftime("%H:%M:%S")
        self.log_lines.append(f"{stamp} │ {text}")
        with self._lock:
            self.out.write(self._c(f"  {stamp} │ ", "2") + text + "\n")
            self.out.flush()

    def error(self, text: str) -> None:
        with self._lock:
            self.err.write(self._c(f"Ошибка: {text}", "31") + "\n")
            self.err.flush()

    def warn(self, text: str) -> None:
        self.line(f"! {text}", "yellow")

    def info(self, text: str) -> None:
        self.line(f"  {text}")

    def step(self, text: str) -> None:
        self.line(f"→ {text}", "cyan")

    def ok(self, text: str) -> None:
        self.line(f"✓ {text}", "green")

    def dim(self, text: str) -> None:
        self.line(text, "dim")

    def header(self, title: str) -> None:
        self.line()
        self.line(f"◆ {title}", "bold")
        self.line("─" * min(64, max(24, len(title) + 4)), "dim")

    def ask(self, prompt: str) -> str:
        """Read a line; raise EOFError when input ends.

        A real terminal uses input(), so line editing and history work.
        StringIO and other streams keep the simple readline path.
        """
        if self.inp is sys.stdin:
            return input(prompt)
        self.raw(prompt)
        line = self.inp.readline()
        if line == "":
            raise EOFError()
        return line.rstrip("\r\n")

    def confirm(self, question: str, default: bool = True) -> bool:
        """Ask a yes/no question. EOF returns the safe default."""
        suffix = "[Y/n]" if default else "[