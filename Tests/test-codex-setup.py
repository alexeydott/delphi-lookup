"""Preserve supported Codex TOML structure, unrelated settings and comments."""
import importlib.util
from pathlib import Path
import tempfile
import tomllib
import unittest

spec = importlib.util.spec_from_file_location('configure_codex', Path(__file__).resolve().parents[1] / 'Tools/configure-codex.py')
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


class SetupTests(unittest.TestCase):
    def test_preserve_quoted_tables_comments_and_other_servers(self):
        original = '''# existing user note
model = "unchanged"
[mcp_servers.other]
command = "other-server"
[mcp_servers."delphi-lookup"]
command = "C:\\\\Program Files\\\\Python\\\\python.exe"
args = ["bridge.py"]
[mcp_servers."delphi-lookup".env]
CUSTOM = "keep-me"
'''
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'config.toml'
            path.write_text(original, encoding='utf-8')
            setup.set_timeout(path, 300)
            updated = path.read_text(encoding='utf-8')
            document = tomllib.loads(updated)
            self.assertEqual(document['model'], 'unchanged')
            self.assertEqual(document['mcp_servers']['other']['command'], 'other-server')
            self.assertEqual(document['mcp_servers']['delphi-lookup']['env']['CUSTOM'], 'keep-me')
            self.assertEqual(document['mcp_servers']['delphi-lookup']['tool_timeout_sec'], 300)
            self.assertIn('# existing user note', updated)
            setup.set_timeout(path, 300)
            self.assertEqual(path.read_text(encoding='utf-8'), updated)

    def test_invalid_configuration_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'config.toml'
            path.write_text('this is not TOML', encoding='utf-8')
            before = path.read_bytes()
            with self.assertRaises(Exception):
                setup.set_timeout(path, 300)
            self.assertEqual(path.read_bytes(), before)

    def test_missing_registration_is_not_fabricated(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'config.toml'
            path.write_text('model = "keep"\n', encoding='utf-8')
            before = path.read_bytes()
            with self.assertRaises(KeyError):
                setup.set_timeout(path, 300)
            self.assertEqual(path.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
