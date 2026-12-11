"""Effective Ghostty keybindings are parsed safely without device access."""
import unittest
from unittest.mock import patch
from keycue.app_discovery import parse_ghostty_keybinds, discover_app_shortcuts


class TestAppDiscovery(unittest.TestCase):
    def test_effective_bindings_and_parameter_privacy(self):
        rows = parse_ghostty_keybinds("""keybind = ctrl+shift+t=new_tab
keybind = super+k=clear_screen
keybind = ctrl+z=text:PRIVATE_VALUE
keybind = ctrl+x=unbind
keybind = ctrl+k>ctrl+c=close_surface
""")
        shortcuts = {row['shortcut']: row['action'] for row in rows}
        self.assertEqual(shortcuts['SHIFT+CTRL+T'], 'New tab')
        self.assertEqual(shortcuts['SUPER+K'], 'Clear screen')
        self.assertEqual(shortcuts['CTRL+Z'], 'Send text')
        self.assertNotIn('CTRL+X', shortcuts)
        self.assertNotIn('PRIVATE_VALUE', str(rows))

    def test_unsupported_app_never_executes_provider(self):
        with patch('keycue.app_discovery.subprocess.run', side_effect=AssertionError('called')):
            self.assertEqual(discover_app_shortcuts('zen'), [])

    def test_qml_sizing_contract(self):
        from pathlib import Path
        qml = (Path(__file__).resolve().parent.parent / 'keycue/qml/shell.qml').read_text()
        self.assertIn('anchors { top: false; bottom: false; left: false; right: false }', qml)
        self.assertIn('implicitWidth: Math.min(', qml)
        self.assertIn('implicitHeight: Math.min(root.maxPanelHeight(), Math.max(', qml)
        self.assertIn('root.menuColumns.length', qml)
        self.assertIn('root.matchesCurrentLayer(modelData)', qml)
        self.assertNotIn('id: k2Board', qml)
