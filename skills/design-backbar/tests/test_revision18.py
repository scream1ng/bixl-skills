"""v1.8: edges a rounding error under 10 mm gauge direct; no flange is dropped from the flat silently."""
import math,sys,unittest
from pathlib import Path
from unittest.mock import patch
from test_backbar import prism,fuse,T
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace,BRepBuilderAPI_MakePolygon,BRepBuilderAPI_Transform
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism,BRepPrimAPI_MakeRevol
from OCP.gp import gp_Ax1,gp_Ax2,gp_Dir,gp_Pnt,gp_Trsf,gp_Vec

sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'scripts'))
import geometry as g
from backbar import gauge_check
from unfold import polygon,unfold


def poly(points):
    p=BRepBuilderAPI_MakePolygon()
    for q in points:p.Add(gp_Pnt(*q))
    p.Close();return BRepBuilderAPI_MakeFace(p.Wire()).Face()


def channel():
    """100 x 60 web with a 15 mm flange folded up at each end."""
    ax=gp_Ax1(gp_Pnt(0,0,4),gp_Dir(0,1,0));rot=gp_Trsf();rot.SetRotation(ax,math.pi/2)
    side=[BRepPrimAPI_MakeRevol(poly([(0,0,0),(0,60,0),(0,60,T),(0,0,T)]),ax,math.pi/2).Shape(),
          BRepBuilderAPI_Transform(prism([(-15,0),(0,0),(0,60),(-15,60)]),rot,True).Shape()]
    mirror=gp_Trsf();mirror.SetMirror(gp_Ax2(gp_Pnt(50,0,0),gp_Dir(1,0,0)))
    return fuse([prism([(0,0),(100,0),(100,60),(0,60)]),*side,*[BRepBuilderAPI_Transform(s,mirror,True).Shape() for s in side]])


class GaugeLimit(unittest.TestCase):
    def check(self,length):return gauge_check(dict(loc=polygon([(0,0),(length,0),(length,20),(0,20)]),tip=20.))
    def test_rounding_error_under_the_limit_is_direct(self):
        self.assertTrue(self.check(10-1e-6)['direct'])
        self.assertFalse(self.check(10-1e-6)['short_contact_candidate'])
    def test_really_short_edge_is_not_direct(self):
        r=self.check(9.9);self.assertFalse(r['direct']);self.assertTrue(r['short_contact_candidate'])


class NoLostFlange(unittest.TestCase):
    def test_channel_keeps_both_flanges(self):
        self.assertEqual(len(unfold(channel())[1]),2)

    def test_skins_with_matching_corners_pair_despite_area_error(self):
        real=g.area
        def skewed(s):   # imported trims can misreport one skin's area (seen: 810 against 813 mm2)
            a=real(s)
            if s.ShapeType().name=='TopAbs_FACE' and abs(a-900)<1 and g.plane_of(s) and g.outward(s)[0]>.9 and g.centroid(s)[0]>50:return a*.996
            return a
        with patch('geometry.area',skewed):self.assertEqual(len(unfold(channel())[1]),2)

    def test_unmatched_flange_stops_the_run(self):
        bevel=BRepPrimAPI_MakePrism(poly([(101.9,0,19.1),(104.1,0,19.1),(104.1,0,16.9)]),gp_Vec(0,60,0)).Shape()
        part=BRepAlgoAPI_Cut(channel(),bevel).Shape()
        with self.assertRaisesRegex(ValueError,'missing from the flat'):unfold(part)


if __name__=='__main__':unittest.main()
