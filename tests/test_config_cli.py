import contextlib
import io
import json
import os
import stat
import tempfile
import unittest
from unittest.mock import patch

from nanocode.cli import build_parser, main
from nanocode.config import Config, config_path, config_permissions_warning, load_config, save_config
from nanocode.repl import NanoCodeREPL, route_request
from nanocode.ui import Console, Thinking
from tests.fakes import make_console, make_pool


class ConfigTests(unittest.TestCase):
    def test_save_and_load_roundtrip_with_owner_only_permissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"XDG_CONFIG_HOME": tmp, "OPENROUTER_API_KEY": ""}
            with patch.dict(os.environ, env, clear=False):
                cfg = Config(openrouter_api_key="secret-key-123", request_timeout=17)
                path = save_config(cfg)
                self.assertEqual(path, config_path())
                mode = stat.S_IMODE(path.stat().st_mode)
                self.assertEqual(mode, 0o600)
                loaded = load_config()
                self.assertEqual(loaded.openrouter_api_key, "secret-key-123")
                self.assertEqual(loaded.request_timeout, 17)
                self.assertIsNone(config_permissions_warning())

                os.chmod(path, 0o644)
                self.assertIsNotNone(config_permissions_warning())

    def test_environment_overrides_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"XDG_CONFIG_HOME": tmp, "OPENROUTER_API_KEY": "env-key"}
            with patch.dict(os.environ, env, clear=False):
                save_config(Config(openrouter_api_key="file-key"))
                loaded = load_config()
                self.assertEqual(loaded.openrouter_api_key, "env-key")

    def test_broken_file_falls_back_to_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"XDG_CONFIG_HOME": tmp, "OPENROUTER_API_KEY": ""}
            with patch.dict(os.environ, env, clear=False):
                path = config_path()
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("{not json", encoding="utf-8")
                loaded = load_config()
                self.assertIsNone(loaded.openrouter_api_key)
                self.assertEqual(loaded.request_timeout, 45)

    def test_redacted_hides_key(self):
        cfg = Config(openrouter_api_key="secret-key-123")
        self.assertNotIn("secret-key-123", json.dumps(cfg.redacted()))


class CliTests(unittest.TestCase):
    def test_agents_command(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["agents"])
        self.assertEqual(code, 0)
        text = out.getvalue()
        self.assertIn("5 ИИ × 10 = 50 агентов", text)
        self.assertIn("25 поисковиков", text)
        self.assertIn("15 аналитиков", text)
        self.assertIn("10 исполнителей", text)

    def test_version_exits_zero(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as ctx:
                main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn("0.3.3", out.getvalue())

    def test_help_exits_zero(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as ctx:
                main(["--help"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn("nanocode", out.getvalue())
        self.assertIn("install", out.getvalue())

    def test_install_parser(self):
        args = build_parser().parse_args(
            ["install", "--dry-run", "--choice", "1", "--verbose", "Скачай", "Майнкрафт"]
        )
        self.assertEqual(args.command, "install")
        self.assertTrue(args.dry_run)
        self.assertTrue(args.verbose)
        self.assertEqual(args.choice, "1")
        self.assertEqual(args.request, ["Скачай", "Майнкрафт"])

    def test_nano_alias_parser(self):
        args = build_parser().parse_args(["nano", "Скачай", "Майнкрафт"])
        self.assertEqual(args.command, "nano")


class FakeWorkflow:
    def __init__(self):
        self.requests = []

    def run(self, text):
        self.requests.append(text)
        return 0


class ReplTests(unittest.TestCase):
    def test_route_request_chooses_ask_or_install(self):
        self.assertEqual(route_request("Скачай мне Майнкрафт"), "install")
        self.assertEqual(route_request("поставь телегу пж"), "install")
        self.assertEqual(route_request("телега"), "install")
        self.assertEqual(route_request("что такое Linux?"), "ask")
        self.assertEqual(route_request("как установить firefox"), "ask")
        self.assertEqual(rou