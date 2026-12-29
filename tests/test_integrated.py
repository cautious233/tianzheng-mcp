from types import SimpleNamespace
import unittest
import jsonschema
import addons
from t20_arch_mcp import acad_conn, axis_grid


class IntegratedTest(unittest.TestCase):
    def setUp(self):
        self.schemas = {k:v.schema for k,v in addons.TOOLS.items()}
        self.data = {"drawing":"scratch.dwg","dry_run":False,"steps":[
            {"tool":"native_leader","args":{"points":[[0,0],[1,1],[4,1]],"text":"A"}},
            {"tool":"set_wall_width","args":{"handle":"9A","width":200}},
            {"tool":"native_text","args":{"template_handle":"AB","point":[5,4],"text":"楼梯"}}]}
        self.calls = []

    def execute(self,name,args):
        self.calls.append((name,args))
        return {"success":len(self.calls)==1}

    def test_preview(self):
        self.data['dry_run'] = True
        self.assertEqual(addons.batch(self.data,self.schemas,self.execute)['checked'],3)
        self.assertFalse(self.calls)

    def test_missing_dry_run_only_previews(self):
        del self.data["dry_run"]
        self.assertTrue(addons.batch(self.data, self.schemas, self.execute)["dry_run"])
        self.assertFalse(self.calls)

    def test_stop_at_error(self):
        outcome = addons.batch(self.data,self.schemas,self.execute)
        self.assertEqual(outcome['failed_step'],2)
        self.assertEqual(len(outcome['completed']),1)
        self.assertEqual(len(self.calls),2)
        self.assertEqual(self.calls[0][1]['drawing'],'scratch.dwg')

    def test_late_invalid_argument_never_starts(self):
        self.data["steps"][2]["args"]["point"]=[3]
        with self.assertRaises(jsonschema.ValidationError):
            addons.batch(self.data,self.schemas,self.execute)
        self.assertFalse(self.calls)

    def test_no_nested_or_implicit_gui(self):
        for operation in ('eval_lisp','room_detect','room_create','build_plan','gui_click_targets'):
            self.data['steps'][-1]['tool'] = operation
            with self.assertRaises(ValueError):
                addons.batch(self.data,self.schemas,self.execute)
        self.assertFalse(self.calls)

    def test_drawing_mismatch(self):
        d=SimpleNamespace(FullName="user.dwg",HWND=3)
        with self.assertRaises(ValueError):
            addons.check_target(d,'scratch.dwg')
        app=SimpleNamespace(ActiveDocument=d)
        with acad_conn.bind(app,d):
            self.assertFalse(acad_conn.is_owned_document(d))
            app.ActiveDocument=SimpleNamespace(FullName="user.dwg",HWND=4)
            with self.assertRaises(acad_conn.AcadError):
                acad_conn._active_document()

    def test_schema_and_policy(self):
        for name,tool in addons.TOOLS.items():
            jsonschema.Draft202012Validator.check_schema(tool.schema)
            if tool.write:
                self.assertIn("drawing",tool.schema["required"])
            self.assertFalse(name.startswith("gui_"))

    def test_axial_geometry(self):
        a=axis_grid.build_axis_geometry(origin=[100,200],x_spacings=[3000,4000],y_spacings=[3500])
        self.assertEqual(len(a['segments']),5)

    def test_nl_read_only(self):
        p=addons.TOOLS['preview_natural_language'].fn('画楼板 0,0 8000,0 8000,6000 0,6000，板厚 120')
        self.assertEqual(p['intent'],'draw_slab')
        self.assertFalse(p['executed'])
