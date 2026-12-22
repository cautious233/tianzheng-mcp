import math
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from plan_geometry import room_seeds, section_transform, axis_positions
from desktop_discovery import find_sessions, running_documents


BOX = [(0,0,6,0),(6,0,6,4),(6,4,0,4),(0,4,0,0)]
JOG = [(0,0),(0,3),(2,3),(2,5)]
LINES = [('A',(5,3,0),(5,0,0)),('B',(0,0,0),(0,4,0))]


class Routes(unittest.TestCase):
    def test_enclosed(self):
        self.assertEqual(room_seeds(BOX),[(3,2)])

    def test_divider(self):
        self.assertEqual(room_seeds(BOX+[(2,4,2,0)]),[(1,2),(4,2)])

    def test_open(self):
        self.assertEqual(room_seeds(BOX[:-1]),[])
        self.assertEqual(room_seeds([]),[])

    def test_partial_divider(self):
        self.assertEqual(len(room_seeds(BOX+[(2,0,2,3)])),1)

    def test_sloped(self):
        with self.assertRaises(ValueError):
            room_seeds(BOX+[(0,0,2,4)])

    def test_section_scale_rotate(self):
        s,a=section_transform(JOG,[(5-2*y,8+2*x) for x,y in JOG],math.pi,(5,6))
        self.assertAlmostEqual(s,2)
        self.assertAlmostEqual(a,math.pi/2)

    def test_section_shape(self):
        with self.assertRaises(ValueError):
            section_transform(JOG,JOG[:-1]+[(2,7)],math.pi,(-1,2))

    def test_wrong_view_or_degenerate(self):
        for pt in [(1,1),(0,1)]:
            with self.assertRaises(ValueError):
                section_transform(JOG,JOG,math.pi,pt)

    def test_number_sort_and_side(self):
        self.assertEqual(axis_positions(LINES,"south",1,None,4,str),
                         [('B',(0,-1),'4'),('A',(5,-1),'5')])
        self.assertEqual(axis_positions(LINES,"north",1,['a','b'],1,str)[0],('B',(0,5),'a'))

    def test_no_wrong_direction_or_duplicate(self):
        for lines,side in [(LINES,"west"),(LINES*2,"north")]:
            with self.assertRaises(ValueError):
                axis_positions(lines,side,1,None,1,str)

    def test_sessions(self):
        apps=[SimpleNamespace(HWND=i) for i in [22,22,33,44]]
        found=find_sessions(apps,lambda p:p if p!=33 else None,lambda h:h,(AttributeError,))
        self.assertEqual(list(found),[22,44])

    def test_bind_running_only(self):
        com=Mock(com_error=RuntimeError)
        rot=com.GetRunningObjectTable.return_value
        monikers=[Mock(),Mock(),Mock()]
        for m,path in zip(monikers,["a.pdf","b.dwg","c.dwg"]):
            m.GetDisplayName.return_value=path
        rot.EnumRunning.return_value=monikers
        rot.GetObject.side_effect=[RuntimeError(),Mock()]
        doc=SimpleNamespace(FullName="C.DWG",Application="cad")
        self.assertEqual(list(running_documents(com,lambda _:doc)),["cad"])
        self.assertEqual(rot.GetObject.call_count,2)
