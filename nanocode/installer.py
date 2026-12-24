"""Safe package installation through pacman and AUR helpers.

AI models never generate shell commands. This module builds argv arrays from
validated package names and a fixed source template, then runs them without a
shell. The user must confirm before execution.
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from dataclasses import dataclass
from typing import Callable

from .package_search import Candidate
from .utils import validate_package_name


@dataclass
class InstallResult:
    ok: bool
    command: list[str]
    returncode: int | None
    message: str
    verified: bool | None = None


class Installer:
    """Build, check and execute install commands for Arch Linux."""

    def __init__(
        self,
        *,
        run: Callable[[list[str]], object] | None = None,
        which: Callable[[str], str | None] | None = None,
        geteuid: Callable[[], int] | None = None,
        verify: Callable[[str], bool | None] | None = None,
        pacman: str = "pacman",
    ) -> None:
        self._run = run or subprocess.run
        self._which = which or shutil.which
        self._geteuid = geteuid or (lambda: os.geteuid() if hasattr(os, "geteuid") else 1)
        self._verify = verify or self._verify_pacman
        self.pacman = pacman

    def _is_root(self) -> bool:
        try:
            return self._geteuid() == 0
        except OSError:
            return False

    def find_helper(self) -> str | None:
        for helper in ("yay", "paru"):
            if self._which(helper):
                return helper
        return None

    def command(self, candidate: Candidate) -> list[str]:
        """Return the exact argv for a candidate. Raises ValueError if unsafe."""
        if candidate.source not in ("official", "aur"):
            raise ValueError("неизвестный источник пакета")
        if not validate_package_name(candidate.name):
            raise ValueError("недопустимое имя пакета")
        name = candidate.name
        if candidate.source == "official":
            argv = [self.pacman, "-S", "--needed", "--noconfirm", name]
            if not self._is_root():
                argv = ["sudo", *argv]
            return argv
        helper = self.find_helper() or "yay"
        # AUR helpers must run as the normal user; they call sudo themselves.
        return [helper, "-S", "--needed", name]

    def preview(self, candidate: Candidate) -> str:
        try:
            return shlex.join(self.command(candidate))
        except ValueError as exc:
            return f"<недопустимая команда: {exc}>"

    def preflight(self, candidate: Candidate, *, require_tools: bool = True) -> tuple[bool, str]:
        """Check the install method without changing the system."""
        if candidate.source not in ("official", "aur"):
            return False, "неизвестный источник пакета"
        if not validate_package_name(candidate.name):
            return False, "недопустимое имя пакета"
        if not require_tools:
            return True, "проверка без инструментов (dry-run)"

        if candidate.source == "official":
            if not self._which(self.pacman):
                return False, (
                    "не найден pacman. Автоустановка NanoCode работает в Arch Linux "
                    "(или в производном дистрибутиве с pacman)."
                )
            if not self._is_root() and not self._which("sudo"):
                return False, "не найден sudo. Установите sudo или запустите от root."
            who = "root" if self._is_root() else "sudo"
            return True, f"pacman и {who} готовы"

        if self._is_root():
            return False, "AUR-помощник нельзя запускать от root. Запустите NanoCode как обычный пользователь."
        helper = self.find_helper()
        if not helper:
            return False, (
                "не найден AUR-помощник yay или paru. Установите один из них "
                "(например, yay из AUR), затем повторите команду."
            )
        return True, f"{helper} готов"

    def execute(self, candidate: Candidate) -> InstallResult:
        """Run the already confirmed install command and verify the package."""
        try:
            argv = self.command(candidate)
        except ValueError as exc:
            return InstallResult(False, [], None, str(exc))
        try:
            process = self._run(argv)
        except FileNotFoundError:
            return InstallResult(False, argv, 127, f"команда не найдена: {argv[0]}")
        except KeyboardInterrupt:
            return InstallResult(False, argv, 130, "установка прервана пользователем")
        except OSError as exc:
            return InstallResult(False, argv, None, f"не удалось запустить команду: {exc}")

        returncode = getattr(process, "returncode", 1)
        try:
            returncode = int(returncode)
        except (TypeError, ValueError):
            returncode = 1
        if returncode != 0:
            return InstallResult(
                False,
                argv,
                returncode,
                f"команда завершилась с кодом {returncode}",
            )

        try:
            verified = self._verify(candidate.name)
        except Exception:
            verified = None
        if verified is True:
            message = f"пакет {candidate.name} установлен и найден в базе pacman"
        elif verified is False:
            message = (
                f"команда завершилась успешно, но pacman -Q не нашёл пакет {candidate.name}"
            )
        else:
            message = "команда завершилась успешно; проверить пакет не удалось"
        return InstallResult(True, argv, 0, message, verified)

    def _verify_pacman(self, name: str) -> bool | None:
        if not validate_package_name(name):
            return False
        if not self._which(self.pacman):
            return None
        try:
            process = subprocess.run(
                [self.pacman, "-Q", name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return process.returncode == 0


__all__ = ["InstallResult", "Installer"]
