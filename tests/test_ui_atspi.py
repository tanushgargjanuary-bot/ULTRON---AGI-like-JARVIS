"""The Linux AT-SPI adapter is optional, semantic and safe by default."""

from __future__ import annotations

import sys
import unittest
from types import SimpleNamespace
from unittest import mock

from core import ui_atspi, ui_atspi_sidecar
from core.ui_action import Session, UiError


class FakeState:
    def __init__(self, states):
        self.states = set(states)

    def contains(self, state):
        return state in self.states


class FakeAction:
    def __init__(self, names):
        self.names = list(names)
        self.calls = []

    @property
    def nActions(self):
        return len(self.names)

    def getName(self, index):
        return self.names[index]

    def doAction(self, index):
        self.calls.append(index)
        return True


class FakeText:
    def __init__(self, value):
        self.value = value

    def getText(self, start, end):
        return self.value


class FakeEditableText:
    def __init__(self):
        self.value = ""

    def setTextContents(self, value):
        self.value = value
        return True


class FakeComponent:
    def getExtents(self, _coordinate):
        return SimpleNamespace(x=10, y=20, width=100, height=30)


class FakeAccessible:
    def __init__(self, role, name="", *, children=(), states=(),
                 actions=(), text="", editable=False, protected=False):
        self.role = role
        self.name = name
        self.children = list(children)
        self.states = set(states)
        if protected:
            self.states.add("protected")
        self.action = FakeAction(actions)
        self.text = FakeText(text)
        self.editable = FakeEditableText() if editable else None

    def getRoleName(self):
        return self.role

    def getName(self):
        return self.name

    def getState(self):
        return FakeState(self.states)

    def getChildCount(self):
        return len(self.children)

    def getChildAtIndex(self, index):
        return self.children[index]

    def queryAction(self):
        if not self.action.names:
            raise NotImplementedError
        return self.action

    def queryText(self):
        if not self.text.value:
            raise NotImplementedError
        return self.text

    def queryEditableText(self):
        if self.editable is None:
            raise NotImplementedError
        return self.editable

    def queryComponent(self):
        return FakeComponent()


class FakeRegistry:
    desktop = None

    @classmethod
    def getDesktop(cls, _index):
        return cls.desktop


def fake_module():
    return SimpleNamespace(
        Registry=FakeRegistry,
        STATE_ENABLED="enabled",
        STATE_VISIBLE="visible",
        STATE_SHOWING="showing",
        STATE_ACTIVE="active",
        STATE_CHECKED="checked",
        DESKTOP_COORDS=0,
    )


def desktop_tree():
    save = FakeAccessible("push button", "Save", states={"enabled", "visible", "showing"},
                          actions=("click",))
    entry = FakeAccessible("entry", "Search", states={"enabled", "visible", "showing"},
                           text="initial", editable=True)
    secret = FakeAccessible("password text", "Password", states={"enabled", "visible", "showing"},
                             text="must-not-leak", actions=("click",))
    frame = FakeAccessible("frame", "Notes", children=(save, entry, secret),
                           states={"enabled", "visible", "showing", "active"})
    application = FakeAccessible("application", "notes", children=(frame,))
    desktop = FakeAccessible("desktop", "Desktop", children=(application,))
    FakeRegistry.desktop = desktop
    return desktop, frame, save, entry, secret


class AvailabilityTests(unittest.TestCase):
    def test_non_linux_platform_is_not_available(self):
        with mock.patch.object(ui_atspi.platform, "system", return_value="Windows"):
            usable, reason = ui_atspi.available()
        self.assertFalse(usable)
        self.assertIn("Windows", reason)

    def test_missing_binding_is_not_advertised(self):
        with mock.patch.object(ui_atspi.platform, "system", return_value="Linux"), \
             mock.patch.object(ui_atspi.importlib.util, "find_spec", return_value=None), \
             mock.patch.object(ui_atspi_sidecar, "system_python_available",
                        return_value=(False, "system Python unavailable")):
            usable, reason = ui_atspi.available()
        self.assertFalse(usable)
        self.assertIn("pyatspi", reason)

    def test_binding_is_available_only_on_linux(self):
        desktop_tree()
        module = fake_module()
        with mock.patch.object(ui_atspi.platform, "system", return_value="Linux"):
            with mock.patch.object(ui_atspi.importlib.util, "find_spec", return_value=object()):
                with mock.patch.dict(sys.modules, {"pyatspi": module}):
                    self.assertEqual(ui_atspi.available(), (True, "pyatspi"))

    def test_missing_session_bus_is_not_advertised(self):
        module = fake_module()
        module.Registry = SimpleNamespace(
            getDesktop=mock.Mock(side_effect=RuntimeError("no session bus"))
        )
        with mock.patch.object(ui_atspi.platform, "system", return_value="Linux"):
            with mock.patch.object(ui_atspi.importlib.util, "find_spec", return_value=object()):
                with mock.patch("core.ui_atspi_sidecar.system_python_available",
                                return_value=(False, "system Python unavailable")):
                    with mock.patch.dict(sys.modules, {"pyatspi": module}):
                        usable, reason = ui_atspi.available()
        self.assertFalse(usable)
        self.assertIn("session is unavailable", reason)



class SnapshotAndActionTests(unittest.TestCase):
    def setUp(self):
        self.module = fake_module()
        self.tree = desktop_tree()
        self.adapter = ui_atspi.AtspiAdapter()
        self.modules = mock.patch.dict(sys.modules, {"pyatspi": self.module})
        self.platform = mock.patch.object(ui_atspi.platform, "system", return_value="Linux")
        self.binding = mock.patch.object(ui_atspi.importlib.util, "find_spec",
                                         return_value=object())
        self.modules.start()
        self.platform.start()
        self.binding.start()

    def tearDown(self):
        self.binding.stop()
        self.platform.stop()
        self.modules.stop()

    def test_snapshot_builds_the_active_window_tree(self):
        root = self.adapter.snapshot()
        self.assertEqual(root.name, "Notes")
        self.assertEqual([child.name for child in root.children], ["Save", "Search", "Password"])
        self.assertEqual(root.bounds, (10, 20, 110, 50))

    def test_app_filter_matches_the_application_name(self):
        self.assertEqual(self.adapter.snapshot("notes").name, "Notes")

    def test_drill_resolves_public_snapshot_ref_to_native_control(self):
        session = Session(self.adapter)
        snapshot = session.observe()
        search = snapshot.find("Search")
        drilled = session.drill(search.ref)
        self.assertEqual(next(iter(drilled.entries.values())).name, "Search")

    def test_multiple_windows_without_active_state_are_not_guessed(self):
        first = FakeAccessible("frame", "One", states={"visible", "showing"})
        second = FakeAccessible("frame", "Two", states={"visible", "showing"})
        application = FakeAccessible("application", "notes", children=(first, second))
        FakeRegistry.desktop = FakeAccessible("desktop", "Desktop", children=(application,))
        with self.assertRaises(UiError) as caught:
            self.adapter.snapshot()
        self.assertEqual(caught.exception.code, "AMBIGUOUS_TARGET")

    def test_password_values_are_redacted_and_not_actionable(self):
        root = self.adapter.snapshot()
        password = root.children[2]
        self.assertTrue(password.sensitive)
        self.assertEqual(password.value, "")
        self.assertEqual(password.actions, ())

    def test_semantic_click_uses_the_exposed_action(self):
        session = Session(self.adapter)
        session.observe()
        result = session.act("Save", "click")
        self.assertTrue(result.ok)
        self.assertEqual(self.tree[2].action.calls, [0])

    def test_menu_button_uses_its_published_show_menu_action(self):
        menu = FakeAccessible("push button", "More",
                              states={"enabled", "visible", "showing"},
                              actions=("show menu",))
        self.tree[1].children.append(menu)
        session = Session(self.adapter)
        session.observe()
        result = session.act("More", "click")
        self.assertTrue(result.ok)
        self.assertEqual(menu.action.calls, [0])

    def test_expand_uses_the_published_open_action(self):
        folder = FakeAccessible("tree item", "Folder",
                                states={"enabled", "visible", "showing"},
                                actions=("open",))
        self.tree[1].children.append(folder)
        session = Session(self.adapter)
        session.observe()
        result = session.act("Folder", "expand")
        self.assertTrue(result.ok)
        self.assertEqual(folder.action.calls, [0])

    def test_text_entry_uses_editable_text_interface(self):
        session = Session(self.adapter)
        session.observe()
        result = session.act("Search", "set_value", "ultron")
        self.assertTrue(result.ok)
        self.assertEqual(self.tree[3].editable.value, "ultron")

    def test_text_entry_rejects_values_over_limit_without_mutation(self):
        session = Session(self.adapter)
        session.observe()
        result = session.act("Search", "set_value", "x" * 4001)
        self.assertFalse(result.ok)
        self.assertEqual(result.error.code, "INVALID_ARGUMENT")
        self.assertEqual(self.tree[3].editable.value, "")

    def test_toggle_chooses_the_action_matching_current_state(self):
        checkbox = FakeAccessible("check box", "Enabled",
                                  states={"enabled", "visible", "showing"},
                                  actions=("uncheck", "check"))
        self.tree[1].children.append(checkbox)
        session = Session(self.adapter)
        session.observe()
        result = session.act("Enabled", "toggle")
        self.assertTrue(result.ok)
        self.assertEqual(checkbox.action.calls, [1])

    def test_toggle_unchecks_an_already_checked_control(self):
        checkbox = FakeAccessible("check box", "Enabled",
                                  states={"enabled", "visible", "showing", "checked"},
                                  actions=("uncheck", "check"))
        self.tree[1].children.append(checkbox)
        session = Session(self.adapter)
        session.observe()
        result = session.act("Enabled", "toggle")
        self.assertTrue(result.ok)
        self.assertEqual(checkbox.action.calls, [0])

    def test_toggle_refuses_when_checked_state_cannot_be_read(self):
        checkbox = FakeAccessible("check box", "Enabled",
                                  states={"enabled", "visible", "showing"},
                                  actions=("uncheck", "check"))
        self.tree[1].children.append(checkbox)
        self.module.STATE_CHECKED = None
        session = Session(self.adapter)
        session.observe()
        result = session.act("Enabled", "toggle")
        self.assertFalse(result.ok)
        self.assertEqual(result.error.code, "UNSUPPORTED_ACTION")
        self.assertEqual(checkbox.action.calls, [])

    def test_missing_semantic_action_is_refused(self):
        canvas = FakeAccessible("canvas", "Canvas", states={"enabled", "visible", "showing"})
        self.tree[1].children.append(canvas)
        session = Session(self.adapter)
        session.observe()
        result = session.act("Canvas", "click")
        self.assertFalse(result.ok)
        self.assertEqual(result.error.code, "UNSUPPORTED_ACTION")

    def test_stale_native_object_is_refused(self):
        entry = SimpleNamespace(node_id="missing", ref="@abc123:e1", role="button", name="Save")
        with self.assertRaises(UiError) as caught:
            self.adapter.perform(entry, "click")
        self.assertEqual(caught.exception.code, "STALE_REF")

    def test_probe_reports_live_visibility_and_enabled_state(self):
        session = Session(self.adapter)
        snapshot = session.observe()
        entry = snapshot.find("Save")
        self.assertEqual(self.adapter.probe(entry), (True, True))


class UnknownStateAccessible(FakeAccessible):
    def getState(self):
        return None


class StateWithoutContainsAccessible(FakeAccessible):
    def getState(self):
        return object()


class RaisingStateAccessible(FakeAccessible):
    def getState(self):
        raise RuntimeError("state query failed")


class CountingAccessible(FakeAccessible):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.child_queries = 0

    def getChildAtIndex(self, index):
        self.child_queries += 1
        return super().getChildAtIndex(index)


class FailClosedAndTraversalTests(unittest.TestCase):
    def setUp(self):
        self.module = fake_module()
        self.modules = mock.patch.dict(sys.modules, {"pyatspi": self.module})
        self.platform = mock.patch.object(ui_atspi.platform, "system", return_value="Linux")
        self.binding = mock.patch.object(
            ui_atspi.importlib.util, "find_spec", return_value=object()
        )
        self.modules.start()
        self.platform.start()
        self.binding.start()
        self.addCleanup(self.binding.stop)
        self.addCleanup(self.platform.stop)
        self.addCleanup(self.modules.stop)

    def test_unknown_window_visibility_is_not_selected(self):
        for accessible_type in (
            UnknownStateAccessible,
            StateWithoutContainsAccessible,
            RaisingStateAccessible,
        ):
            with self.subTest(state_provider=accessible_type.__name__):
                hidden = accessible_type("frame", "Unknown", states=())
                app = FakeAccessible("application", "notes", children=(hidden,))
                FakeRegistry.desktop = FakeAccessible("desktop", "Desktop", children=(app,))
                adapter = ui_atspi.AtspiAdapter()
                with self.assertRaises(UiError) as caught:
                    adapter.snapshot()
                self.assertEqual(caught.exception.code, "NO_TREE")

    def test_unknown_control_state_is_not_visible_enabled_or_actionable(self):
        for accessible_type in (
            UnknownStateAccessible,
            StateWithoutContainsAccessible,
            RaisingStateAccessible,
        ):
            with self.subTest(state_provider=accessible_type.__name__):
                save = accessible_type("push button", "Save", actions=("click",))
                frame = FakeAccessible(
                    "frame", "Notes", children=(save,),
                    states={"enabled", "visible", "showing", "active"},
                )
                app = FakeAccessible("application", "notes", children=(frame,))
                FakeRegistry.desktop = FakeAccessible("desktop", "Desktop", children=(app,))
                adapter = ui_atspi.AtspiAdapter()
                session = Session(adapter)
                root = session.observe()
                node = next(entry for entry in root if entry.name == "Save")
                self.assertFalse(node.enabled)
                self.assertFalse(node.visible)
                self.assertTrue(node.sensitive)
                self.assertEqual(node.value, "")
                self.assertEqual(node.actions, ())
                result = session.act("Save", "click", wait_ms=0)
                self.assertFalse(result.ok)
                self.assertEqual(result.error.code, "NOT_FOUND")
                self.assertEqual(save.action.calls, [])

    def test_unknown_protection_state_redacts_text(self):
        secret = UnknownStateAccessible("entry", "Field", text="private-value")
        frame = FakeAccessible(
            "frame", "Notes", children=(secret,),
            states={"enabled", "visible", "showing", "active"},
        )
        app = FakeAccessible("application", "notes", children=(frame,))
        FakeRegistry.desktop = FakeAccessible("desktop", "Desktop", children=(app,))
        node = ui_atspi.AtspiAdapter().snapshot().children[0]
        self.assertTrue(node.sensitive)
        self.assertEqual(node.value, "")
        self.assertEqual(node.actions, ())

    def test_child_queries_stop_at_the_global_walk_limit(self):
        children = [
            FakeAccessible("label", f"item-{index}", states={"enabled", "visible", "showing"})
            for index in range(ui_atspi.MAX_WALK_NODES + 500)
        ]
        frame = CountingAccessible(
            "frame", "Notes", children=children,
            states={"enabled", "visible", "showing", "active"},
        )
        app = FakeAccessible("application", "notes", children=(frame,))
        FakeRegistry.desktop = FakeAccessible("desktop", "Desktop", children=(app,))
        adapter = ui_atspi.AtspiAdapter()
        root = adapter.snapshot()
        self.assertEqual(root.name, "Notes")
        self.assertLessEqual(frame.child_queries, ui_atspi.MAX_WALK_NODES - 1)
        self.assertEqual(len(root.children), ui_atspi.MAX_WALK_NODES - 1)


class RoleMappingTests(unittest.TestCase):
    def test_common_atspi_roles_normalise_to_shared_roles(self):
        from core.ui_tree import Node

        self.assertEqual(Node("push button").normalised_role(), "button")
        self.assertEqual(Node("entry").normalised_role(), "text_field")
        self.assertEqual(Node("password text").normalised_role(), "password_field")
        self.assertEqual(Node("frame").normalised_role(), "window")


if __name__ == "__main__":
    unittest.main()
