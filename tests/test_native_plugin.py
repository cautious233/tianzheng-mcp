"""Offline contract tests. Live AutoCAD acceptance is documented separately."""
import base64
import json
import math
from pathlib import Path
import re
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import xml.etree.ElementTree as ET

import jsonschema
import addons
import desktop_discovery
import native_bridge as native
from t20_openings import plan_display

ROOT = Path(__file__).resolve().parents[1]
DRAWING = r"C:\drawings\轴网 01.dwg"


def validate(tool, **kwargs):
    jsonschema.validate(dict(drawing=DRAWING, **kwargs), addons.TOOLS[tool].schema)


def fake_doc():
    return SimpleNamespace(FullName=DRAWING, Application=SimpleNamespace(HWND=22), ReadOnly=False,
                           GetVariable=lambda name: {"TILEMODE": 1, "UNDOCTL": 1}[name])


class ExtensionContracts(unittest.TestCase):
    def test_opening_plan_warning_is_advisory(self):
        doc = Mock()
        bbox = doc.HandleToObject.return_value.GetBoundingBox
        bbox.return_value = ((2, 0, 0), (2, 900, 0))
        line = plan_display(doc, "A", "DOOR")
        self.assertEqual(line["plan_symbol"], "DOOR")
        self.assertIn("display_warning", line)
        bbox.return_value = ((2, 0, 0), (242, 900, 0))
        self.assertNotIn("display_warning", plan_display(doc, "B", "WIN"))
        bbox.side_effect = RuntimeError()
        self.assertIn("display_warning", plan_display(doc, "B", "WIN"))

    def test_no_templates_required(self):
        validate("number_axes", handles=["1A"], side="west")
        validate("native_text", point=[0, 10], text="这是测试")
        validate("number_parking_spaces", handles=["1A", "B"])
        validate("native_section", points=[[0, 0], [0, 10], [5, 8], [5, 28]],
                 direction=[-5, 0], text="Ⅰ", corner_labels=True, show_line=True)

    def test_existing_requests_still_valid(self):
        validate("number_axes", handles=["AA"], side="north", axis_template="1", text_template="2")
        validate("native_section", points=[[0, 0], [0, 4], [2, 4], [2, 22]],
                 direction=[-6, 5], text="Ⅰ", template_handle="E3")

    def test_explicit_read_target(self):
        for tool, data in [("native_status", {}), ("read_section", {"handle": "5"}),
                           ("axis_links", {"handles": ["F"]}), ("parking_links", {"handles": ["F"]})]:
            entry = addons.TOOLS[tool]
            self.assertFalse(entry.write)
            with self.assertRaises(jsonschema.ValidationError):
                jsonschema.validate(data, entry.schema)
            validate(tool, **data)
            with self.assertRaises(ValueError):
                addons.invoke(tool, dict(data, drawing="other.dwg"), object(), fake_doc())

    def test_update_requires_change(self):
        validate("axis_update", handle="3B", label="3/D")
        validate("axis_update", handle="3B", points=[[33, 0], [40, 100]])
        with self.assertRaises(jsonschema.ValidationError):
            validate("axis_update", handle="3B")

    def test_explicit_binding_and_preview(self):
        row = dict(axis="D", bubble="E", endpoint="end")
        validate("axis_bind", bindings=[row])
        validate("axis_bind", bindings=[dict(row, text_handle="F")], apply=True)
        validate("axis_bind", bindings=[dict(row, text_handle="F", cad_circle=True)])
        with self.assertRaises(jsonschema.ValidationError):
            validate("axis_bind", bindings=[dict(row, cad_circle=True)])
        self.assertFalse(addons.TOOLS["axis_bind"].schema["properties"]["apply"]["default"])
        self.assertNotIn("axis_bind", addons.BATCH)
        for args in (dict(bindings=[]), dict(bindings=[row] * 81), dict(bindings=[row], apply="yes"),
                     dict(bindings=[dict(row, endpoint="wrong")]), dict(bindings=[dict(row, bubble="")])):
            with self.assertRaises(jsonschema.ValidationError):
                validate("axis_bind", **args)

    def test_binding_does_not_coerce_apply_or_ignore_target(self):
        d = fake_doc()
        d.ReadOnly = True
        args = dict(drawing=DRAWING, bindings=[dict(axis="A", bubble="B", endpoint="start")])
        run = Mock(return_value={"applied": False})
        with patch.object(addons.acad_conn, "bind"), patch.dict(sys.modules, native_ops=SimpleNamespace(run=run)):
            with self.assertRaises(ValueError):
                addons.invoke("axis_bind", dict(args, apply="true"), object(), d)
            with self.assertRaises(ValueError):
                addons.invoke("axis_bind", dict(args, drawing="other"), object(), d)
            with self.assertRaises(ValueError):
                addons.invoke("axis_bind", dict(args, apply=True), object(), d)
            run.assert_not_called()
            self.assertFalse(addons.invoke("axis_bind", args, object(), d)["applied"])
            run.assert_called_once_with(d, "axis_bind", {"bindings": args["bindings"]})

    def test_sample_plan_matches_api(self):
        example = json.loads((ROOT / "examples" / "linked-grid-section.json").read_text(encoding="utf-8"))
        self.assertTrue(example["dry_run"])
        self.assertEqual(len(example["steps"]), 13)
        for row in example["steps"]:
            self.assertIn(row["tool"], addons.BATCH)
            if row["tool"] in addons.TOOLS:
                validate(row["tool"], **row["args"])
        self.assertEqual(example["steps"][0]["tool"], "axis_create")
        self.assertEqual(example["steps"][-1]["tool"], "native_section")
        self.assertNotIn("template_handle", example["steps"][-1]["args"])

    def test_axis_order_and_flipped_endpoints(self):
        lines = [("F", (6000, 2000, 0), (6000, 0, 0)), ("D", (0, 0, 0), (0, 2000, 0))]
        for side, indices in (("south", [0, 1]), ("north", [1, 0])):
            a = native.axis_specs(lines, side, 1100, None, 1, str)
            self.assertEqual([r["handle"] for r in a], ["D", "F"])
            self.assertEqual([r["endpoint"] for r in a], indices)
            self.assertEqual([r["label"] for r in a], ["1", "2"])

    def test_received_labels_and_fractions(self):
        lines = [("F", (50, 0, 0), (0, 0, 0)), ("B", (0, 5000, 0), (50, 5000, 0))]
        a = native.axis_specs(lines, "east", 1000, ["D", "1/D"], 1, str)
        self.assertEqual([(r["endpoint"], r["label"]) for r in a], [(0, "D"), (1, "1/D")])
        with self.assertRaises(ValueError):
            native.axis_specs(lines, "south", 1000, None, 1, str)

    def test_diagonal_endpoint_mode_preserves_input_order(self):
        a = [("42", (2000, 0, 0), (5500, 400, 0)), ("13", (0, 0, 0), (800, 1200, 0))]
        specs = native.axis_specs(a, "end", 1000, None, 9, str)
        self.assertEqual([(x["handle"], x["label"], x["endpoint"]) for x in specs],
                         [("42", "9", 1), ("13", "10", 1)])
        for bad in (a * 2, [("1", (1, 1, 0), (1, 1, 0))], [("1", (0, 0, 0), (1, 1, 4))]):
            with self.assertRaises(ValueError):
                native.axis_specs(bad, "start", 1000, None, 1, str)

    def test_reopen_boundary_checked_before_transport(self):
        with patch.object(native, "call") as call, self.assertRaises(ValueError):
            native.section(None, dict(points=[[x, 0] for x in range(256)]))
        call.assert_not_called()

    def test_conflicting_template_and_edit_rejected(self):
        with self.assertRaises(jsonschema.ValidationError):
            validate("native_section", points=[[0, 0], [0, 1]], text="Ⅰ", direction=[1, 1],
                     handle="2", template_handle="1")

    def test_malformed_geometry(self):
        validate("native_section", points=[[0, i] for i in range(255)], text="Ⅰ", direction=[1, 1])
        for n in [1, 256, 257]:
            with self.assertRaises(jsonschema.ValidationError):
                validate("native_section", points=[[0, y] for y in range(n)], text="Ⅰ", direction=[1, 1])
        with self.assertRaises(jsonschema.ValidationError):
            validate("axis_update", handle='20")', label="A")

    def test_section_in_place_and_reject_mismatch(self):
        data = dict(handle="1F", points=[[0, 0], [0, 3000], [200, 3100]],
                    direction=[10, 8], text="Ⅱ")
        props = dict(points=data["points"], Text="Ⅱ", angles=[0, -1.1])
        with patch.object(native, "call", return_value={"properties": props}) as call:
            native.section(None, data)
            call.assert_called_once_with(None, "native_section", **data)
            props["angles"] = [math.pi, 0]
            with self.assertRaises(RuntimeError):
                native.section(None, data)
            props.update(angles=[0, 0], points=data["points"][:-1])
            with self.assertRaises(RuntimeError):
                native.section(None, data)

    def test_transport_never_interpolates_text(self):
        special = '风帽 Ⅰ ")(command "_.erase")' + "中" * 512
        process = SimpleNamespace(GetWindowThreadProcessId=lambda h: (9, 11))
        files = []

        def fake(doc, form):
            self.assertNotIn(special, form)
            path = Path(re.search(r'\(open "([^"]+)" "r"\)', form)[1])
            files.append(path)
            data = path.read_text(encoding="ascii")
            self.assertLessEqual(max(map(len, data.splitlines())), 192)
            self.assertEqual(json.loads(base64.b64decode(data)), dict(pid=11, action="native_text",
                                                                    target=DRAWING, text=special))
            return base64.b64encode(json.dumps(dict(success=True, Text=special)).encode()).decode()

        with patch.dict(sys.modules, win32process=process), patch.object(native, "evaluate", fake):
            self.assertEqual(native.call(fake_doc(), "native_text", text=special)["Text"], special)
        self.assertFalse(files[0].exists())

    def test_no_gui_or_plain_entity_fallback(self):
        with patch.dict(sys.modules, win32process=Mock()), patch.object(native, "evaluate", return_value="NO_PLUGIN") as ev:
            sys.modules["win32process"].GetWindowThreadProcessId.return_value = (5, 9)
            with self.assertRaisesRegex(RuntimeError, "install.py"):
                native.call(fake_doc(), "native_section", text="I")
            self.assertEqual(ev.call_count, 1)
            self.assertNotIn("command-s", ev.call_args[0][1])

    def test_read_only_never_writes(self):
        d = fake_doc()
        d.ReadOnly = True
        with patch.dict(sys.modules, win32process=Mock()), patch.object(native, "evaluate", return_value="NO_PLUGIN") as ev:
            sys.modules["win32process"].GetWindowThreadProcessId.return_value = (5, 9)
            with self.assertRaisesRegex(RuntimeError, "writable"):
                native.call(d, "axis_update", handle="17", text="A")
            ev.assert_not_called()
            with self.assertRaisesRegex(RuntimeError, "install.py"):
                native.call(d, "parking_links", handles=["1"])
            ev.assert_called_once()

    def test_rot_requires_matching_pid(self):
        com = Mock(com_error=RuntimeError)
        rot = com.GetRunningObjectTable.return_value
        monikers = [Mock(), Mock(), Mock()]
        for item, name in zip(monikers, ["!T20Mcp.V1.994", "!T20Mcp.V1.31", "!T20Mcp.V1.31.bad"]):
            item.GetDisplayName.return_value = name
        rot.EnumRunning.return_value = monikers
        app = SimpleNamespace(HWND=100)
        self.assertEqual(list(desktop_discovery.running_documents(com, lambda obj: app, lambda h: 31)), [app])
        self.assertEqual(rot.GetObject.call_count, 2)

    def test_versions_and_installer_inputs(self):
        import tomllib
        version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
        manifest = ET.parse(ROOT / "native" / "PackageContents.xml").getroot()
        self.assertEqual(manifest.attrib["AppVersion"], version)
        entry = manifest.find("./Components/ComponentEntry")
        self.assertEqual(entry.attrib["Version"], version)
        self.assertEqual(entry.attrib["LoadReasons"], "LoadOnAutoCADStartup")
        installer = (ROOT / "native" / "install.py").read_text()
        for source in (ROOT / "native").glob("*.cs"):
            self.assertIn('"' + source.name + '"', installer)
        kernel = (ROOT / "native" / "Kernel.cs").read_text()
        self.assertIn(re.search(r'KnownBuild = "([0-9A-F]{64})"', kernel)[1], installer)
        self.assertNotIn("SetPathPoly@TDbColumn", kernel)
        self.assertNotIn("SECURELOAD", installer)
        self.assertIn(version, (ROOT / "native" / "Plugin.cs").read_text())
