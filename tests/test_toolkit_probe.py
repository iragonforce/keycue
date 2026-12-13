"""Cross-application AT-SPI shortcut probe contract (no GUI/USB)."""
import unittest
from unittest.mock import patch

from keycue.toolkit_probe import direct_shortcut, scan_tree, pid_relation, _parents


class FakeAction:
    def __init__(self, bindings):
        self.bindings = bindings
    def get_n_actions(self):
        return len(self.bindings)
    def get_key_binding(self, index):
        return self.bindings[index]


class FakeNode:
    def __init__(self, role="menu item", actions=(), children=()):
        self.role = role
        self.action = FakeAction(actions) if actions else None
        self.children = list(children)
    def get_role_name(self):
        return self.role
    def get_action_iface(self):
        return self.action
    def get_child_count(self):
        return len(self.children)
    def get_child_at_index(self, index):
        return self.children[index]


class TestToolkitProbe(unittest.TestCase):
    def test_atspi_direct_shortcut_only(self):
        self.assertEqual(direct_shortcut("N;Alt+F:N;Ctrl+N"), "Ctrl+N")
        self.assertIsNone(direct_shortcut("N;Alt+F:N;"))
        self.assertIsNone(direct_shortcut("Ctrl+N"))
        self.assertIsNone(direct_shortcut(None))
        self.assertEqual(direct_shortcut(";;<Control><Shift>t"),
                         "<Control><Shift>t")

    def test_scans_multiple_toolkit_actions(self):
        menu = FakeNode(actions=("N;Alt+F:N;Ctrl+N",))
        widget = FakeNode("button", actions=(";;Ctrl+T",))
        root = FakeNode("application", children=(menu, widget))
        stats = scan_tree(root)
        self.assertEqual(stats.shortcuts, ("Ctrl+N", "Ctrl+T"))
        self.assertEqual(stats.nodes, 3)
        self.assertEqual(stats.action_nodes, 2)
        self.assertFalse(stats.truncated)

    def test_prunes_document_content(self):
        web = FakeNode("document web", actions=(";;Ctrl+Private",),
                       children=(FakeNode(actions=(";;Ctrl+Secret",)),))
        root = FakeNode("application", children=(
            FakeNode(actions=(";;Ctrl+Q",)), web))
        stats = scan_tree(root)
        self.assertEqual(stats.shortcuts, ("Ctrl+Q",))
        self.assertEqual(stats.nodes, 3)

    def test_bounded_scan(self):
        root = FakeNode("application", children=tuple(
            FakeNode(actions=(f";;Ctrl+{i}",)) for i in range(100)
        ))
        stats = scan_tree(root, max_nodes=5)
        self.assertTrue(stats.truncated)
        self.assertEqual(stats.nodes, 5)
        self.assertLessEqual(len(stats.shortcuts), 4)

    def test_pid_relation_does_not_assume_same_parent_identity(self):
        chain = {120: 100, 100: 1, 220: 200, 200: 1, 320: 100}
        with patch("keycue.toolkit_probe._ppid",
                   side_effect=lambda pid: chain.get(pid, 0)):
            self.assertEqual(_parents(120), (100,))
            self.assertEqual(pid_relation(120, 120), "exact")
            self.assertEqual(pid_relation(120, 100), "AT-SPI ancestor")
            self.assertEqual(pid_relation(100, 120), "AT-SPI descendant")
            self.assertEqual(pid_relation(120, 320), "none")
            self.assertEqual(pid_relation(120, 220), "none")
            self.assertEqual(pid_relation(0, 120), "none")

    def test_no_action_invocation(self):
        class NoInvokeAction(FakeAction):
            def do_action(self, index):
                raise AssertionError("Invoked an application action")
        node = FakeNode()
        node.action = NoInvokeAction([";;Ctrl+P"])
        self.assertEqual(scan_tree(node).shortcuts, ("Ctrl+P",))


if __name__ == "__main__":
    unittest.main()
