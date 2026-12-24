import unittest

from nanocode.installer import Installer
from tests.fakes import RecordingInstaller, candidate


class InstallerCommandTests(unittest.TestCase):
    def test_official_non_root_uses_sudo(self):
        installer = RecordingInstaller(tools={"pacman", "sudo"}, euid=1000)
        item = candidate("prismlauncher", "official")
        self.assertEqual(
            installer.command(item),
            ["sudo", "pacman", "-S", "--needed", "--noconfirm", "prismlauncher"],
        )
        self.assertEqual(
            installer.preview(item),
            "sudo pacman -S --needed --noconfirm prismlauncher",
        )

    def test_official_root_does_not_use_sudo(self):
        installer = RecordingInstaller(tools={"pacman"}, euid=0)
        self.assertEqual(
            installer.command(candidate("firefox", "official")),
            ["pacman", "-S", "--needed", "--noconfirm", "firefox"],
        )

    def test_aur_prefers_yay_and_never_uses_sudo(self):
        installer = RecordingInstaller(tools={"pacman", "sudo", "yay", "paru"}, euid=1000)
        self.assertEqual(
            installer.command(candidate("spotify", "aur")),
            ["yay", "-S", "--needed", "spotify"],
        )
        installer2 = RecordingInstaller(tools={"paru"}, euid=1000)
        self.assertEqual(
            installer2.command(candidate("spotify", "aur")),
            ["paru", "-S", "--needed", "spotify"],
        )

    def test_unsafe_names_are_rejected_before_execution(self):
        installer = RecordingInstaller()
        for bad in ("foo; rm -rf /", "-foo", "../foo", "foo bar", "foo\nbar", ""):
            item = candidate("placeholder", "official")
            item = type(item)(**{**item.__dict__, "name": bad})
            with self.assertRaises(ValueError):
                installer.command(item)
            self.assertIn("недопустимая", installer.preview(item))
            result = installer.execute(item)
            self.assertFalse(result.ok)
            self.assertEqual(installer.runs, [])

    def test_unknown_source_rejected(self):
        installer = RecordingInstaller()
        item = candidate("x", "official")
        item = type(item)(**{**item.__dict__, "source": "flatpak"})
        with self.assertRaises(ValueError):
            installer.command(item)


class InstallerPreflightTests(unittest.TestCase):
    def test_official_requires_pacman(self):
        installer = RecordingInstaller(tools=set())
        ok, message = installer.preflight(candidate("prismlauncher", "official"))
        self.assertFalse(ok)
        self.assertIn("pacman", message)

    def test_official_requires_sudo_for_non_root(self):
        installer = RecordingInstaller(tools={"pacman"}, euid=1000)
        ok, message = installer.preflight(candidate("prismlauncher", "official"))
        self.assertFalse(ok)
        self.assertIn("sudo", message)

    def test_official_ok(self):
        installer = RecordingInstaller(tools={"pacman", "sudo"}, euid=1000)
        ok, message = installer.preflight(candidate("prismlauncher", "official"))
        self.assertTrue(ok)
        self.assertIn("pacman", message)

    def test_aur_fails_as_root(self):
        installer = RecordingInstaller(tools={"pacman", "yay"}, euid=0)
        ok, message = installer.preflight(candidate("spotify", "aur"))
        self.assertFalse(ok)
        self.assertIn("root", message)

    def test_aur_requires_helper(self):
        installer = RecordingInstaller(tools={"pacman", "sudo"}, euid=1000)
        ok, message = installer.preflight(candidate("spotify", "aur"))
        self.assertFalse(ok)
        self.assertIn("yay или paru", message)

    def test_aur_ok(self):
        installer = RecordingInstaller(tools={"yay"}, euid=1000)
        ok, message = installer.preflight(candidate("spotify", "aur"))
        self.assertTrue(ok)
        self.assertIn("yay", message)

    def test_dry_run_skips_tool_checks(self):
        installer = RecordingInstaller(tools=set())
        ok, _message = installer.preflight(candidate("prismlauncher", "official"), require_tools=False)
        self.assertTrue(ok)


class InstallerExecuteTests(unittest.TestCase):
    def test_success_and_verification(self):
        installer = RecordingInstaller(tools={"pacman", "sudo"}, verify=True)
        result = installer.execute(candidate("prismlauncher", "official"))
        self.assertTrue(result.ok)
        self.assertTrue(result.verified)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(
            installer.runs,
            [["sudo", "pacman", "-S", "--needed", "--noconfirm", "prismlauncher"]],
        )

    def test_nonzero_exit(self):
        installer = RecordingInstaller(tools={"pacman", "sudo"}, returncode=1)
        result = installer.execute(candidate("prismlauncher", "official"))
        self.assertFalse(result.ok)
        self.assertEqual(result.returncode, 1)
        self.assertIn("кодом 1", result.message)

    def test_missing_binary(self):
        installer = RecordingInstaller(tools={"pacman", "sudo"}, raise_on_run=FileNotFoundError())
        result = installer.execute(candidate("prismlauncher", "official"))
        self.assertFalse(result.ok)
        self.assertEqual(result.returncode, 127)
        self.assertIn("не найдена", result.message)

    def test_verification_failure_is_reported(self):
        installer = RecordingInstaller(tools={"pacman", "sudo"}, verify=False)
        result = installer.execute(candidate("prismlauncher", "official"))
        self.assertTrue(result.ok)
        self.assertFalse(result.verified)
        self.assertIn("pacman -Q", result.message)

    def test_verification_unknown(self):
        installer = RecordingInstaller(tools={"pacman", "sudo"}, verify=None)
        result = installer.execute(candidate("prismlauncher", "official"))
        self.assertTrue(result.ok)
        self.assertIsNone(result.verified)
        self.assertIn("не удалось", result.message)


if __name__ == "__main__":
    unittest.main()
