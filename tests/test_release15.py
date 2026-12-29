"""Host-independent checks. Native geometry and persistence are tested in T20."""
import base64
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import re
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import jsonschema
import addons
import native_bridge
import opening_tools
from plan_geometry import column_request
import server
import t20_openings

ROOT = Path(__file__).resolve().parents[1]
DOC = r"C:\CAD\模型空间 01.dwg"
SCHEMAS = {t.name: t.inputSchema for t in server.all_tools()}
SPEC = importlib.util.spec_from_file_location("bundle", ROOT / "native" / "install.py")
bundle = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bundle)


class ReferenceTests(unittest.TestCase):
    def test_published_catalog_matches_stdio(self):
        spec = importlib.util.spec_from_file_location("reference", ROOT / "scripts" / "catalog.py")
        catalog = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(catalog)
        rows = catalog.catalog()
        self.assertEqual({r["name"]: r["schema"] for r in rows}, SCHEMAS)
        self.assertEqual({r["name"] for r in rows if r["batch"]}, addons.BATCH)
        self.assertEqual((ROOT / "TOOLS.md").read_text(encoding="utf8"), catalog.markdown(rows))
        self.assertEqual({r["name"] for r in rows if r["mode"]=="先预览"}, addons.PREVIEWS)


class ColumnTests(unittest.TestCase):
    def test_explicit_center_and_defaults(self):
        self.assertEqual(column_request("column_create", dict(cx=-3.25, cy=50)),
                         dict(points=[[-3.25,50]], width=600, depth=600, height=3000, rotation_deg=0))

    def test_nonequal_bays_depths_and_local_rotation(self):
        data = dict(origin_x=-6,origin_y=20,bays=[4,10.5],depths=[8],rotation_deg=-27,
                    width=520,depth=780,height=3610)
        req = column_request("column_create_grid", data)
        self.assertEqual(req["points"], [[-6,20],[-6,28],[-2,20],[-2,28],[8.5,20],[8.5,28]])
        self.assertEqual((req["width"], req["depth"], req["height"], req["rotation_deg"]),
                         (520, 780, 3610, -27))

    def test_grid_limits_before_any_write(self):
        n = "column_create_grid"
        args = dict(bays=[6000]*15,depths=[3900]*15)
        self.assertEqual(len(column_request(n, args)["points"]), 256)
        for changes in [dict(bays=[5000]*16),dict(depths=[]),dict(bays=[0]),dict(depths=[0.001]),
                        dict(origin_x=1e12),dict(height=0),dict(rotation_deg=361),dict(width=-5)]:
            step = dict(tool=n,args={**args,**changes})
            submit = Mock()
            with self.subTest(changes=changes), self.assertRaises((ValueError, jsonschema.ValidationError)):
                addons.batch(dict(drawing=DOC,dry_run=False,steps=[
                    dict(tool="column_create",args=dict(cx=0,cy=0)), step]),SCHEMAS,submit)
            submit.assert_not_called()

    def test_reject_non_numbers_and_arbitrary_templates(self):
        for v in [True, None, math.nan, math.inf, "520"]:
            with self.subTest(v=v), self.assertRaises(ValueError):
                column_request("column_create",dict(cx=3,cy=5,width=v))
        for key in ("template_file","seed","template_handle"):
            with self.assertRaises(jsonschema.ValidationError):
                jsonschema.validate({"cx":0,"cy":0,key:"x"}, SCHEMAS["column_create"])

    def test_no_clone_dependency(self):
        self.assertFalse((ROOT/"src"/"rect_column_t20.dwg").exists())
        code = (ROOT/"src"/"t20_plan.py").read_text(encoding="utf8")
        for old in ("ObjectDBX","CopyObjects","rect_column_t20"):
            self.assertNotIn(old,code)
        native = (ROOT/"native"/"Columns.cs").read_text(encoding="utf8")
        self.assertIn("SetSectionShape@TColumnData", native)
        self.assertIn("ConstructRectShape@TDbColumn", native)
        self.assertNotIn("SetPathPoly@TDbColumn",native)
        self.assertNotIn("entmake",native.lower())

    def test_column_info_needs_document_and_real_handles(self):
        schema = SCHEMAS["column_info"]
        jsonschema.validate(dict(drawing=DOC,handles=["F1","ba3"]), schema)
        for args in [dict(handles=["1"]),dict(drawing=DOC,handles=["0"]),dict(drawing=DOC,handles=[]),
                     dict(drawing=DOC,handles=["F1"]*257),dict(drawing=DOC,handles=["F1"],apply=True)]:
            with self.assertRaises(jsonschema.ValidationError):
                jsonschema.validate(args,schema)

    def test_rtti_resolves_uniquely_from_verified_image(self):
        # A minimal synthetic PE section, with no executable code or vendor assets.
        arr = bytearray(1024)
        struct.pack_into("<I",arr,60,128)
        struct.pack_into("<4sHH12xH",arr,128,b"PE\0\0",0x8664,1,240)
        struct.pack_into("<8sIIII",arr,128+24+240,b".data",512,8192,512,512)
        a,b = b".?AVTDbColumn@@\0",b".?AVTColumnData@@\0"
        arr[552:552+len(a)] = a
        arr[640:640+len(b)] = b
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"mock.bin"
            path.write_bytes(arr)
            with self.assertRaisesRegex(ValueError,"Unknown"):
                bundle.column_types(path)
            with patch.object(bundle,"KNOWN",hashlib.sha256(arr).hexdigest().upper()):
                self.assertEqual(bundle.column_types(path), (8192+24,8192+112))
            arr[704:704+len(b)] = b
            path.write_bytes(arr)
            with patch.object(bundle,"KNOWN",hashlib.sha256(arr).hexdigest().upper()), \
                    self.assertRaisesRegex(ValueError,"ambiguous"):
                bundle.column_types(path)

    def test_no_seed_demo_preflights(self):
        example = json.loads((ROOT/"examples"/"linked-doors-columns.json").read_text(encoding="utf8"))
        self.assertIs(example["dry_run"],True)
        self.assertEqual(addons.batch(example,SCHEMAS,None)["checked"],6)


class DoorTests(unittest.TestCase):
    def test_3d_families_match_native_catalog(self):
        code=(ROOT/"native"/"DoorModels.cs").read_text(encoding="utf8")
        models=re.findall(r'new Model\("([^"]+)", "([^"]+)", "(\d{8})",\s*"([0-9A-F]{64})"\)',code)
        self.assertEqual(len(models),11)
        for index in (2,3):
            self.assertEqual(len({m[index] for m in models}),len(models))
        for family in set(addons.DOOR_MODEL["enum"])-{"keep","auto"}:
            self.assertEqual({m[1] for m in models if m[0]==family},
                             {"rolling"} if family=="rolling" else {"single","double"})

    def test_only_door_operations_can_select_models(self):
        for family in addons.DOOR_MODEL["enum"]:
            jsonschema.validate(dict(wall_x=1000,wall_y=0,door_model=family),SCHEMAS["door_insert"])
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(dict(wall_x=1000,wall_y=0,door_model="glass"),SCHEMAS["window_insert"])
        for row in [dict(handle="3C",door_model="keep"),dict(handle="3C",door_model=r"C:\x.dwb"),
                    dict(handle="3C",door_model="auto",expected_model_symbol="")]:
            with self.assertRaises(jsonschema.ValidationError):
                jsonschema.validate(dict(drawing=DOC,openings=[row]),SCHEMAS["edit_opening_symbols"])
        jsonschema.validate(dict(drawing=DOC,openings=[dict(handle="3C",door_model="auto",
                            expected_model_symbol="$TCHSYS$DOOR3D")]),SCHEMAS["edit_opening_symbols"])

    def test_incompatible_family_fails_before_drawing_a_wall(self):
        for style,family in [("rolling_center","panel"),("single_half","rolling"),("double","rolling")]:
            submit = Mock()
            data = dict(drawing=DOC,dry_run=False,steps=[
                dict(tool="wall_create",args=dict(points=[[0,0],[5000,0]])),
                dict(tool="door_insert",args=dict(wall_x=2500,wall_y=0,door_style=style,door_model=family))])
            with self.assertRaisesRegex(ValueError,"Incompatible"):
                addons.batch(data,SCHEMAS,submit)
            submit.assert_not_called()

    def test_no_insertion_on_missing_or_modified_library(self):
        doc=Mock(ReadOnly=False)
        doc.GetVariable.return_value=1
        style=dict(door_style="double",leaves="double",default_model_symbol="model",in_drawing=False)
        model=dict(door_model="panel",leaves="double",model_symbol="model",in_drawing=True,
                   definition_matches=False)
        for verified in (False,True):
            catalog=dict(library_verified=True,model_library_verified=verified,styles=[style],models=[model])
            with patch.object(t20_openings,"evaluate",return_value="W:AB"), \
                    patch.object(native_bridge,"call",return_value=catalog), \
                    self.assertRaisesRegex(RuntimeError,"3D"):
                t20_openings.insert_opening("door_insert",dict(wall_x=3000,wall_y=0,door_style="double"),doc)
            doc.StartUndoMark.assert_not_called()

    def test_3d_issues_and_groups_precede_pagination(self):
        raw = ("2|3A7,0,900,2100,0,2000,0,1,2FF,1,1,2000,10000,3500"
               "|3A8,0,900,2100,0,8000,0,1,2FF,1,1,8000,10000,3500")
        rows=opening_tools.parse_scan(raw)
        for n,r in enumerate(rows.values()):
            r.update(mark="M1",plan_symbol="single",model_symbol="glass" if n else "panel")
        rows["3A7"].update(model_definition_matches=False)
        rows["3A8"].update(model_fits_opening=False,model_matches_plan=False)
        result=opening_tools.schedule(rows,limit=1)
        self.assertEqual((result["flagged"],len(result["groups"])),(2,2))
        self.assertIn("modified_model",result["items"][0]["issues"])
        second=opening_tools.schedule(rows,skip=1)["items"][0]
        self.assertTrue({"model_size_mismatch","model_plan_mismatch","conflicting_mark"} <= set(second["issues"]))

    def test_new_write_verb_cannot_be_accepted_by_14_extension(self):
        doc=SimpleNamespace(FullName=DOC, Application=SimpleNamespace(HWND=33),ReadOnly=False,
                            GetVariable=lambda name: 1)
        def inspect(_, form):
            path = Path(re.search(r'\(open "([^"]+)"',form)[1])
            request = json.loads(base64.b64decode(path.read_bytes()))
            self.assertEqual(request["action"],"edit_opening_symbols_v2")
            self.assertEqual(request["openings"][0]["door_model"],"auto")
            return base64.b64encode(b'{"success": true}').decode()
        win = Mock()
        win.GetWindowThreadProcessId.return_value=(1,42)
        with patch.dict(sys.modules,win32process=win),patch.object(native_bridge,"evaluate",side_effect=inspect):
            native_bridge.call(doc,"edit_opening_symbols",openings=[dict(handle="21",door_model="auto")])

    def test_unknown_3d_model_is_not_a_match_or_a_false_modified_alarm(self):
        rows=opening_tools.parse_scan("1|3A7,0,900,2100,0,2000,0,1,2FF,1,1,2000,10000,3500")
        rows["3A7"].update(door_style="single",model_symbol="CUSTOM",model_definition_matches=None)
        row=opening_tools.schedule(rows)["items"][0]
        self.assertIn("unverified_model",row["issues"])
        self.assertNotIn("modified_model",row["issues"])
