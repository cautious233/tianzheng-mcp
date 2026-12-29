"""Offline contract checks for opening symbols and the stdio entrypoint."""
import asyncio
import json
from pathlib import Path
import re
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

import jsonschema
import addons
import native_bridge
import opening_tools
import server
from revision import numbering
from t20_openings import _finish_symbol, insert_opening, validate_mark
from utils import set_current_layer, simple_tool

ROOT = Path(__file__).resolve().parents[1]
DOC = r"C:\drawings\测试.dwg"
SCAN = ("2|3A7,1,1800,1500,900,5000,0,1,2FF,1,1,5000,10000,3500"
        "|3A8,1,1500,1200,1000,8000,0,1,2FF,1,1,8000,10000,3500")


class ServerTests(unittest.TestCase):
    def test_tool_catalog(self):
        tools = server.all_tools()
        self.assertEqual(len(tools), 74)
        self.assertEqual(len({t.name for t in tools}), 74)
        for t in tools:
            with self.subTest(name=t.name):
                jsonschema.Draft202012Validator.check_schema(t.inputSchema)
                self.assertFalse(t.name.startswith("gui_"))
                if t.name not in {"tarch_status", "preview_natural_language"}:
                    self.assertIn("drawing", t.inputSchema["properties"])

    def test_documented_tools_exactly_match_stdio(self):
        doc = (ROOT / "README.md").read_text(encoding="utf-8")
        catalog = doc.split("## 工具目录", 1)[1].split("### 操作边界", 1)[0]
        self.assertCountEqual(re.findall(r"`([a-z0-9_]+)`", catalog),
                              [tool.name for tool in server.all_tools()])

    def test_example_requests_are_read_only(self):
        workflows = (ROOT / "examples" / "WORKFLOWS.md").read_text(encoding="utf-8")
        calls = [json.loads(body) for body in re.findall(r"```json\n(.*?)\n```", workflows, re.S)]
        self.assertEqual(len(calls), 14)
        self.assertEqual(len({call["name"] for call in calls}), len(calls))
        for call in calls:
            name, args = call["name"], call["arguments"]
            with self.subTest(tool=name):
                tool = addons.TOOLS[name]
                jsonschema.validate(args, tool.schema)
                self.assertFalse(args.get("apply", False))
                if tool.write:
                    self.assertIn(name, addons.PREVIEWS)
        example = json.loads((ROOT / "examples" / "plot-sheets.json").read_text(encoding="utf-8"))
        jsonschema.validate(example, addons.TOOLS["export_sheets"].schema)
        self.assertFalse(example["apply"])
        self.assertEqual(len(example["sheets"]), 3)

    def test_real_plan_examples(self):
        tools = {t.name:t.inputSchema for t in server.all_tools()}
        for name, count in [("linked-grid-section",13), ("linked-plan",18), ("door-types",37)]:
            data = json.loads((ROOT/"examples"/(name+".json")).read_text(encoding="utf8"))
            result = addons.batch(dict(data, dry_run=True), tools, None)
            self.assertEqual(result["checked"], count)

    def test_preview_never_starts_a_worker(self):
        data = {"drawing":DOC,"steps":[{"tool":"axis_create", "args":{"bays":[3000],"depths":[4200]}}]}
        with patch.object(server, "_dispatch") as submit:
            messages = asyncio.run(server.handle_call_tool("build_plan", data))
            self.assertTrue(json.loads(messages[0].text)["dry_run"])
            submit.assert_not_called()

    def test_sync_axes_style_is_optional_and_scoped(self):
        sync = addons.TOOLS["sync_axes"].schema
        params = dict(drawing=DOC, handles=["A1", "A2"])
        jsonschema.validate(params, sync)
        jsonschema.validate(dict(params, text_style="_TCH_DIM"), sync)
        for value in [" ", "", "\n", "X" * 256, None, 7]:
            with self.subTest(value=value), self.assertRaises(jsonschema.ValidationError):
                jsonschema.validate(dict(params, text_style=value), sync)
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(dict(params, text_style="_TCH_DIM"), addons.TOOLS["axis_links"].schema)

    def test_invalid_handles(self):
        for handles in (["0"],["a","0A"],["FFFFFFFFFFFFFFFF"],[]):
            with self.subTest(handles=handles), self.assertRaises(ValueError):
                numbering("renumber_axes", handles)


class LazyAxisStyleTests(unittest.TestCase):
    def test_fixes_fresh_labels_only_in_the_original_undo_group(self):
        doc = Mock(ReadOnly=False)
        doc.GetVariable.side_effect = {"UNDOCTL":53, "TILEMODE":1}.__getitem__
        created = dict(success=True, axis_handles=["A", "B"],
                       labels=[{"bubble":"F1"}, {"bubble":"F2"}])
        reading = {"axes":[
            {"axis":"A", "labels":[{"bubble":"F1", "text_style":"Standard"}]},
            {"axis":"B", "labels":[{"bubble":"F2", "text_style":"Custom"},
                                    {"bubble":"F3", "text_style":"Custom"}]}]}
        final = {"axes":[{"axis":"A", "labels":[{"bubble":"F1", "text_style":"_TCH_DIM"}]}]}
        with patch.object(native_bridge, "_axis_style", side_effect=[None, "_TCH_DIM"]), \
                patch.object(native_bridge, "call", side_effect=[created, reading, final]) as submit:
            result = native_bridge._numbered(doc, "number_axes")
        submit.assert_called_with(doc, "sync_axes", _new_axes=True, handles=["A"], text_style="_TCH_DIM")
        self.assertNotIn("warning", result)
        doc.StartUndoMark.assert_called_once()
        doc.EndUndoMark.assert_called_once()

    def test_no_repeat_on_secondary_style_error(self):
        doc = Mock(ReadOnly=False)
        doc.GetVariable.side_effect = {"UNDOCTL":53, "TILEMODE":1}.__getitem__
        with patch.object(native_bridge, "_axis_style", return_value=None), \
                patch.object(native_bridge, "call", return_value=dict(success=True, axis_handles=["A"])) as submit:
            result = native_bridge._numbered(doc, "axis_create")
        self.assertTrue(result["success"])
        self.assertEqual(result["axis_handles"], ["A"])
        self.assertIn("warning", result)
        submit.assert_called_once()
        doc.EndUndoMark.assert_called_once()

    def test_existing_style_uses_one_transaction_and_no_external_undo_group(self):
        doc = Mock(TextStyles=[NS(Name="Standard"), NS(Name="_TCH_DIM")])
        with patch.object(native_bridge, "call") as submit:
            native_bridge._numbered(doc, "axis_create")
        submit.assert_called_once_with(doc, "axis_create")
        doc.StartUndoMark.assert_not_called()
        doc.EndUndoMark.assert_not_called()


class SymbolTests(unittest.TestCase):
    def test_invalid_mark_stops_plan_before_first_wall(self):
        schema = {tool.name:tool.inputSchema for tool in server.all_tools()}
        plan = dict(drawing=DOC, dry_run=False, steps=[
            dict(tool="wall_create", args=dict(points=[[0,0],[5000,0]])),
            dict(tool="door_insert", args=dict(wall_x=2500,wall_y=0))])
        submit = Mock()
        for mark in ["   ", "\tM-01", "M-1\n", "M-\u0081", "\U00020000" * 33]:
            with self.subTest(mark=mark), self.assertRaisesRegex(ValueError, "opening mark"):
                plan["steps"][1]["args"]["mark"] = mark
                addons.batch(plan, schema, submit)
        submit.assert_not_called()
        for mark in ["", "M 甲 01", "窗" * 64, "\U00020000" * 32]:
            validate_mark(mark)

    def test_unstyled_insertion_preserves_an_external_undo_group(self):
        for undo in (0, 9):
            doc = NS(ReadOnly=False, GetVariable=lambda k: {"TILEMODE":1, "UNDOCTL":undo}[k])
            with patch("t20_openings.evaluate") as send, self.assertRaisesRegex(RuntimeError, "undo group"):
                insert_opening("door_insert", dict(wall_x=2500,wall_y=0), doc)
            send.assert_not_called()

    def test_opening_symbol_preflight(self):
        tool = addons.TOOLS["edit_opening_symbols"]
        good = dict(handle="FF", mark="门甲-02", door_style="double", mirror="normal",
                    expected_mark="", expected_flags=3, expected_angle_deg=180)
        jsonschema.validate(dict(drawing=DOC,openings=[good]), tool.schema)
        for row in [dict(handle="A"),dict(handle="0",mark="C01"),dict(good,door_style="file.dwb"),
                    dict(good,mirror="left"),dict(good,mark_height=0),dict(good,mark_visible=0)]:
            with self.subTest(row=row), self.assertRaises(jsonschema.ValidationError):
                jsonschema.validate(dict(drawing=DOC,openings=[row]),tool.schema)
        self.assertNotIn("edit_opening_symbols",addons.BATCH)

    def test_typed_door_catalog_is_synchronized(self):
        code = (ROOT/"native"/"Openings.cs").read_text(encoding="utf-8")
        for kind in addons.DOOR_STYLE["enum"]:
            self.assertEqual(2, code.count('{"' + kind + '",'))
        self.assertNotIn("entmod", code.lower())

    def test_mark_conflicts_before_pagination(self):
        rows = opening_tools.parse_scan(SCAN)
        for r in rows.values():
            r.update(mark="C-01",plan_symbol="W",door_style=None)
        summary = opening_tools.schedule(rows, mark="C-01", limit=1)
        self.assertEqual(summary["flagged"], 2)
        self.assertEqual(summary["items"][0]["issues"], ["conflicting_mark"])
        self.assertEqual(len(summary["groups"]), 2)
        self.assertEqual(opening_tools.schedule(rows,window=[[4000,-5],[7000,5]])["flagged"], 0)
        self.assertEqual(opening_tools.schedule(rows,mark="C-02")["matched"], 0)
        self.assertEqual(rows["3A7"]["issues"], [])

    def test_customized_and_unreadable_symbols(self):
        rows = opening_tools.parse_scan(SCAN)
        items = [dict(handle="3A7",kind=1,width=1800,height=1500,point=[5000,0],
                      properties={"mark":"中|文,号","plan_symbol":"CUSTOM"},definition_matches=False),
                 dict(handle="3A8",unreadable=True)]
        with patch.object(opening_tools,"_read",return_value=rows), \
             patch("native_bridge.call",return_value={"items":items}):
            report = opening_tools.opening_schedule(Mock())
        self.assertEqual(report["flagged"],2)
        self.assertEqual(report["items"][0]["mark"],"中|文,号")
        self.assertIn("modified_symbol",report["items"][0]["issues"])
        self.assertIn("unreadable_symbol",report["items"][1]["issues"])

    def test_metadata_mismatch_rejected(self):
        with patch.object(opening_tools,"_read",return_value=opening_tools.parse_scan(SCAN)), \
             patch("native_bridge.call",return_value={"items":[{"handle":"3A8"}]}), \
             self.assertRaisesRegex(RuntimeError,"changed"):
            opening_tools.opening_schedule(Mock())

    def test_insert_cleanup_rechecks_drawing(self):
        doc = Mock(FullName=DOC)
        doc.Application.ActiveDocument.FullName = "different.dwg"
        with patch("native_bridge.call",side_effect=RuntimeError("stale")), \
             patch("t20_openings.wait_for_idle"), patch("t20_openings.evaluate") as ev:
            with self.assertRaisesRegex(RuntimeError,"Rollback unverified"):
                _finish_symbol(doc,"A","B","old",{"mark":"C01"})
            ev.assert_not_called()
            doc.Application.ActiveDocument.FullName = DOC
            ev.return_value = "removed"
            with self.assertRaisesRegex(RuntimeError,"New opening removed"):
                _finish_symbol(doc,"A","B","old",{"mark":"C01"})
            ev.assert_called_once()
            self.assertNotIn("entlast",ev.call_args.args[1])
            self.assertIn('(handent "B")',ev.call_args.args[1])


class DesktopTests(unittest.TestCase):
    def test_layer_names_and_lock(self):
        d = Mock(ReadOnly=False)
        d.GetVariable.return_value = 1
        d.Layers = [NS(Name="Locked",Freeze=False,Lock=True,LayerOn=True)]
        for name in ["", " 1", "x\r1", 'bad"name', "a|b", "a:b", "Locked"]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                set_current_layer(d,name)
        d.StartUndoMark.assert_not_called()

    def test_unknown_and_stale_commands_fail_closed(self):
        d = NS(HWND=101)
        app = NS(ActiveDocument=NS(HWND=102))
        with self.assertRaises(RuntimeError):
            simple_tool(app,d,"zoom_extents",{})
        app.ActiveDocument = d
        with self.assertRaises(ValueError):
            simple_tool(app,d,"missing",{})
        with self.assertRaises(ValueError):
            simple_tool(app,d,"eval_lisp",{"code":"1\n2"})
