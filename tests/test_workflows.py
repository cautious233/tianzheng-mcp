"""Offline contract, preflight, rollback and sheet delivery checks for v1.4."""
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

import jsonschema
import addons
from plan_refs import materialize
from revision import numbering, row_label
import opening_tools as ot
from t20_openings import checked_command, evaluate

DOC = r"C:\CAD\scratch.dwg"
SAMPLE = ("3|36D,0,900,2100,0,1500,0,1,2FF,1,1,1500,10000,3500"
          "|3A7,1,1800,1500,900,5000,0,1,2FF,1,1,5000,10000,3500"
          "|3A8,1,1500,1200,1000,8000,0,1,2FF,1,1,8000,10000,3500")


def schema(name, **fields):
    jsonschema.validate(dict(drawing=DOC, **fields), addons.TOOLS[name].schema)


class Contracts(unittest.TestCase):
    def test_preview_default_and_target(self):
        for name in addons.PREVIEWS:
            spec = addons.TOOLS[name].schema
            self.assertFalse(spec["properties"]["apply"]["default"])
            self.assertIn("drawing", spec["required"])
            self.assertNotIn(name, addons.BATCH)
            with self.assertRaises(ValueError):
                addons.invoke(name, dict(drawing=DOC, apply=1), None, None)
            with self.assertRaises(ValueError):
                addons.invoke(name, dict(drawing="other"), None, NS(FullName=DOC))

    def test_read_tools_support_explicit_drawing(self):
        for name, t in addons.TOOLS.items():
            if name != "preview_natural_language":
                self.assertIn("drawing", t.schema["properties"])
        doc = NS(FullName=DOC, ReadOnly=True)
        addons.check_target(doc, DOC.lower(), writable=False)
        with self.assertRaises(ValueError):
            addons.check_target(doc, DOC.lower())

    def test_invalid_edits(self):
        for name, args in [
                ("opening_update", {"handle":"F"}), ("opening_update", {"handle":"F","width":-3}),
                ("edit_native_text", {"changes":[{"handle":"F","text":"B"}]}),
                ("edit_native_text", {"changes":[{"handle":"F","expected":"A"}]}),
                ("edit_section", {"handle":"F","flip":False}),
                ("edit_section", {"handle":"F","edits":[{"op":"move","index":3}]}),
                ("edit_section", {"handle":"F","edits":[{"op":"remove","index":3,"point":[1,2]}]}),
                ("find_text", {"window":[[0,0]]}), ("audit_links", {"kind":"all","limit":100000}),
                ("export_sheets", {"path":"new.pdf","sheets":[{"media":"A3","window":[[0,0],[1,1]],"scale":0}]})]:
            with self.subTest(name=name,args=args), self.assertRaises(jsonschema.ValidationError):
                schema(name, **args)

    def test_valid_edits(self):
        schema("opening_update", handle="FF", expected={"sill":900}, sill=0)
        schema("edit_native_text",changes=[dict(handle="A",expected="旧版",text="新版",point=[1,2])])
        schema("edit_section", handle="F",flip=True)
        schema("edit_section", handle="F",edits=[
            dict(index=2,op="insert",point=[1,2]),dict(index=3,op="remove")])
        schema("export_sheets", path=r"C:\new.pdf",sheets=[{"media":"A3","window":[[0,0],[1,1]]}])

    def test_row_sequences(self):
        for i, label in [(1,"A"),(9,"J"),(14,"P"),(23,"Y"),(24,"AA")]:
            self.assertEqual(row_label(i), label)
        for i in (-1,0,True):
            with self.assertRaises(ValueError):
                row_label(i)
        self.assertEqual(numbering("renumber_axes",["A","B"],series="letter",start=8)["labels"],["H","J"])
        self.assertEqual(numbering("renumber_parking_spaces",["A","B"],prefix="普-")["labels"],["普-01","普-02"])
        for kw in [dict(labels=["1","1"]),dict(labels=["C"]),dict(labels=["A","B"],digits=2),
                   dict(series="letter",digits=2),dict(expected=["F"]),dict(labels=["A","x\n"])]:
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                numbering("renumber_axes",["A","B"],**kw)
        with self.assertRaises(ValueError):
            numbering("renumber_axes",["a","0A"])

    def test_command_budget(self):
        doc=Mock()
        self.assertEqual(checked_command("x"*1900),"x"*1900)
        with self.assertRaises(ValueError):
            evaluate(doc, "(list " + "中"*700 + ")")
        doc.SendCommand.assert_not_called()
        self.assertLess(len(" ".join(s.strip() for s in ot._SCAN.splitlines())),1500)


class Openings(unittest.TestCase):
    def setUp(self):
        self.rows = ot.parse_scan(SAMPLE)

    def test_schedule_and_pages(self):
        p = ot.schedule(self.rows,limit=1)
        self.assertEqual((p["scanned"],p["matched"],p["next_skip"],p["nominal_area_m2"]),(3,3,1,6.39))
        self.assertEqual(len(p["groups"]),3)
        self.assertEqual(p["items"][0]["handle"],"36D")
        w = ot.schedule(self.rows,kind="window",skip=1)
        self.assertEqual((w["matched"],w["next_skip"],w["items"][0]["handle"]),(2,None,"3A8"))
        self.assertEqual(ot.schedule(self.rows,window=[[5500,10],[1000,-10]])["matched"],2)
        self.assertEqual(ot.schedule(self.rows,handles=["03a7"],summary_only=True)["items"],[])
        self.assertEqual(ot.schedule(ot.parse_scan("0"))["matched"],0)
        for args in [dict(window=[[0,0],[0,2]]),dict(handles=["00ab"]),dict(handles=["3A7","03a7"])]:
            with self.assertRaises(ValueError):
                ot.schedule(self.rows,**args)

    def test_bad_or_incomplete_records_never_become_zero(self):
        for raw in ("", "2|A", "1|X", "2|A|a", "1|A,0,1", SAMPLE.replace(",900,",",nan,",1)):
            with self.subTest(raw=raw),self.assertRaises((RuntimeError,ValueError)):
                ot.parse_scan(raw)
        bad = ot.schedule(ot.parse_scan("1|A"))
        self.assertEqual((bad["flagged"],bad["unmeasured"]),(1,1))
        broken = ot.parse_scan(SAMPLE.replace(",2FF,1,1,",",2FF,0,1,",1))
        self.assertEqual(ot.schedule(broken)["flagged"],1)
        with self.assertRaises(ValueError):
            ot.plan_update(broken,"36D",width=1000)

    def test_neighbor_and_wall_checks(self):
        for h, change in [("36D",dict(width=3100)),("3A7",dict(width=4600)),
                          ("3A7",dict(height=2700)),("3A7",dict(sill=-20)),
                          ("36D",dict(sill=20)),("3A7",dict(expected={"height":1200},height=1600))]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                ot.plan_update(self.rows,h,**change)
        before,after=ot.plan_update(self.rows,"3a7",expected={"width":1800},width=2200,height=1600,sill=800)
        self.assertEqual((before["width"],after["width"],after["wall_handle"]),(1800,2200,"2FF"))
        self.assertEqual(self.rows["3A7"]["width"],1800)

    def test_previews_do_not_open_undo_groups(self):
        d=Mock()
        with patch.object(ot, "_read", return_value=self.rows):
            reply=ot.opening_update(d,"3A7",width=2000)
            self.assertFalse(reply["applied"])
            with self.assertRaises(ValueError):
                ot.opening_update(d,"3A7",apply="yes",width=2000)
            d.StartUndoMark.assert_not_called()
            d.HandleToObject.assert_not_called()

    def test_restore_if_host_area_wrong(self):
        opening=NS(OwnerID=9,ObjectName="TDbOpening",Layer="WINDOW",Width=1800,Height=1500,WinSill=900)
        wall=NS(OwnerID=9,ObjectName="TDbWall",Layer="WALL",HoleArea="6.39")
        doc=Mock(ReadOnly=False,ModelSpace=NS(ObjectID=9))
        doc.HandleToObject.side_effect=lambda h: {"3A7":opening,"2FF":wall}[h]
        doc.GetVariable.return_value=1
        doc.Layers.Item.return_value=NS(Lock=False,Freeze=False,LayerOn=True)
        def current(_):
            return {**self.rows,"3A7":dict(self.rows["3A7"],width=opening.Width,height=opening.Height,sill=opening.WinSill)}
        with patch.object(ot,"_read",side_effect=current),patch.object(ot,"wait_for_idle"):
            with self.assertRaisesRegex(RuntimeError, "Original dimensions and link verified"):
                ot.opening_update(doc,"3A7",apply=True,width=2200,height=1600,sill=800)
        self.assertEqual((opening.Width,opening.Height,opening.WinSill),(1800,1500,900))
        doc.StartUndoMark.assert_called_once()
        doc.EndUndoMark.assert_called_once()


class BatchDependencies(unittest.TestCase):
    def setUp(self):
        self.schemas = {k:v.schema for k,v in addons.TOOLS.items()}
        self.schemas["axis_create"] = addons.schema(
            {"bays":addons.array(addons.POS),"depths":addons.array(addons.POS)},["bays","depths"])
        self.data = dict(drawing=DOC, dry_run=False, compact=True, steps=[
            dict(tool="axis_create",args=dict(bays=[3000,4200],depths=[3600])),
            dict(tool="number_axes",args={"side":"north"},source={"step":1,"indices":[0,1,2]}),
            dict(tool="axis_update",args={"label":"1/D"},source={"step":1,"indices":[1]})])
        self.calls = []

    def execute(self, tool, args):
        self.calls.append((tool,args))
        if tool=="axis_create":
            return dict(success=True,axis_handles=list("ABCDE"),labels=[{}]*5)
        return dict(success=True,display_warning="preserve")

    def test_resolves_real_handles_and_keeps_warnings(self):
        result=addons.batch(self.data,self.schemas,self.execute)
        self.assertTrue(result["success"])
        self.assertEqual(self.calls[1][1]["handles"],["A","B","C"])
        self.assertEqual(self.calls[2][1]["handle"],"B")
        self.assertEqual(result["completed"][0]["result"]["label_count"],5)
        self.assertNotIn("labels",result["completed"][0]["result"])
        self.assertEqual(result["completed"][1]["result"]["display_warning"],"preserve")
        self.assertNotIn("handle",self.data["steps"][2]["args"])

    def test_invalid_sources_fail_before_any_writes(self):
        for ref in [dict(step=3),dict(step=0),dict(step=1,indices=[0,0]),dict(step=1,indices=[6]),
                    dict(step=1,indices=[-1]),dict(step=1,field="drawing"),dict(step=1)]:
            self.data["steps"][2]["source"]=ref
            with self.subTest(ref=ref), self.assertRaises((ValueError,jsonschema.ValidationError)):
                addons.batch(self.data,self.schemas,self.execute)
            self.assertEqual(self.calls,[])

    def test_no_untrusted_text_references(self):
        exec_bad = Mock(return_value=dict(success=True,axis_handles=["1","2","x","4","5"]))
        result = addons.batch(self.data,self.schemas,exec_bad)
        self.assertEqual((result["failed_step"],exec_bad.call_count),(2,1))
        self.assertEqual(len(result["completed"]),1)

    def test_reference_types(self):
        step = dict(tool="number_parking_spaces",source=dict(step=1),args={})
        self.assertEqual(materialize(step,[{"tool":"create_parking_spaces","args":{}}],
                         [{"result":{"outlines":["A","B"]}}])["handles"],["A","B"])
        with self.assertRaises(ValueError):
            materialize(step,self.data["steps"][:1])
        with self.assertRaises(ValueError):
            materialize(dict(step,args={"handles":["42"]}),[{"tool":"create_parking_spaces","args":{}}])
        with self.assertRaises(ValueError):
            materialize(dict(tool="stair_display",source=dict(step=1),args={"arrows":True}),
                        [dict(tool="stair_create",args={"type":1})])
