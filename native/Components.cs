namespace T20Mcp
{
    using System;
    using System.Runtime.InteropServices;
    using Autodesk.AutoCAD.DatabaseServices;
    using Autodesk.AutoCAD.Geometry;
    using P = System.IntPtr;

    internal static partial class Kernel
    {
        internal const string Text = "TDbText", Beam = "TDbVertSlab";
        [DllImport(kernel,EntryPoint="?SetText@TDbText@@QEAAXPEB_W@Z",ExactSpelling=true,CharSet=CharSet.Unicode)]
        static extern void TextValue(P obj, string s);
        [DllImport(kernel,EntryPoint="?GetText@TDbText@@QEBAPEB_WXZ",ExactSpelling=true)]
        static extern P ReadText(P obj);
        [DllImport(kernel,EntryPoint="?SetLocation@TDbText@@QEAAXVTADSGePoint3d@@@Z",ExactSpelling=true)]
        static extern void TextLocation(P obj, [In] double[] xyz);
        [DllImport(kernel,EntryPoint="?GetLocation@TDbText@@QEBA?AVTADSGePoint3d@@XZ",ExactSpelling=true)]
        static extern P GetLocation(P obj, [Out] double[] xyz);
        [DllImport(kernel,EntryPoint="?SetHeight@TDbText@@QEAAXNH@Z",ExactSpelling=true)]
        static extern void TextHeight(P obj, double height, int paper);
        [DllImport(kernel,EntryPoint="?GetHeight@TDbText@@QEBANH@Z",ExactSpelling=true)]
        static extern double GetTextHeight(P obj, int paper);
        [DllImport(kernel,EntryPoint="?SetStyleId@TDbText@@QEAAXVAcDbObjectId@@@Z",ExactSpelling=true)]
        static extern void TextStyle(P obj, P id);

        [DllImport(kernel,EntryPoint="?SetStartPoint@TDbVertSlab@@QEAAXAEBVTADSGePoint3d@@@Z",ExactSpelling=true)]
        static extern void SetBeamStart(P obj, [In] double[] xyz);
        [DllImport(kernel,EntryPoint="?SetEndPoint@TDbVertSlab@@QEAAXAEBVTADSGePoint3d@@@Z",ExactSpelling=true)]
        static extern void SetBeamEnd(P obj, [In] double[] xyz);
        [DllImport(kernel,EntryPoint="?SetHeightS@TDbVertSlab@@QEAAXN@Z",ExactSpelling=true)]
        static extern void SetBeamHeightS(P obj, double height);
        [DllImport(kernel,EntryPoint="?SetHeightE@TDbVertSlab@@QEAAXN@Z",ExactSpelling=true)]
        static extern void SetBeamHeightE(P obj, double height);
        [DllImport(kernel,EntryPoint="?SetThickness@TDbVertSlab@@QEAAXN@Z",ExactSpelling=true)]
        static extern void SetBeamWidth(P obj, double width);
        [DllImport(kernel,EntryPoint="?Set2DVisible@TDbVertSlab@@QEAAXH@Z",ExactSpelling=true)]
        static extern void BeamVisibility(P obj, int visible);
        internal static void SetTextEntity(Entity e, Point3d point, string text, double height, ObjectId style)
        {
            P obj = Checked(e, Text);
            TextStyle(obj, style.OldIdPtr);
            TextLocation(obj, point.ToArray());
            TextHeight(obj, height, 1);
            TextValue(obj, text);
            var xy = new double[3];
            GetLocation(obj, xy);
            if (point.DistanceTo(new Point3d(xy)) > Tol || Marshal.PtrToStringUni(ReadText(obj)) != text ||
                Math.Abs(GetTextHeight(obj, 1) - height) > 1e-6)
                throw new InvalidOperationException("Native text did not round-trip.");
        }

        internal static void SetBeam(Entity e, Point3d a, Point3d b, double width, double depth)
        {
            P obj = Checked(e, Beam);
            SetBeamStart(obj, a.ToArray());
            SetBeamEnd(obj, b.ToArray());
            SetBeamWidth(obj, width);
            SetBeamHeightS(obj, depth);
            SetBeamHeightE(obj, depth);
            BeamVisibility(obj, 1);
            var x = new double[3];
            var y = new double[3];
            BeamStart(obj, x);
            BeamEnd(obj, y);
            if (a.DistanceTo(new Point3d(x)) > Tol || b.DistanceTo(new Point3d(y)) > Tol ||
                Math.Abs(BeamWidth(obj) - width) > Tol || Math.Abs(BeamHeightS(obj) - depth) > Tol ||
                Math.Abs(BeamHeightE(obj) - depth) > Tol)
                throw new InvalidOperationException("Beam dimensions did not round-trip.");
        }

        [DllImport(kernel,EntryPoint="?GetStartPoint@TDbVertSlab@@QEBA?AVTADSGePoint3d@@XZ",ExactSpelling=true)]
        static extern P BeamStart(P obj, [Out] double[] xyz);
        [DllImport(kernel,EntryPoint="?GetEndPoint@TDbVertSlab@@QEBA?AVTADSGePoint3d@@XZ",ExactSpelling=true)]
        static extern P BeamEnd(P obj, [Out] double[] xyz);
        [DllImport(kernel,EntryPoint="?GetThickness@TDbVertSlab@@QEBANXZ",ExactSpelling=true)]
        static extern double BeamWidth(P obj);
        [DllImport(kernel,EntryPoint="?GetHeightS@TDbVertSlab@@QEBANXZ",ExactSpelling=true)]
        static extern double BeamHeightS(P obj);
        [DllImport(kernel,EntryPoint="?GetHeightE@TDbVertSlab@@QEBANXZ",ExactSpelling=true)]
        static extern double BeamHeightE(P obj);

        [DllImport(kernel,EntryPoint="?SetLabel@TDbAxisLabelSet@@QEAAXHPEB_WHH@Z",ExactSpelling=true,CharSet=CharSet.Unicode)]
        static extern void SetLabel(P obj, int index, string label, int sequential, int reverse);

        internal static void Rename(Entity e, string label)
        {
            P obj = Checked(e, Axis);
            if (!e.IsWriteEnabled || GetCount(obj) != 1)
                throw new InvalidOperationException("Expected a writable single-axis label.");
            SetLabel(obj, 0, label, 0, 0);
            e.RecordGraphicsModified(true);
            if (ReadLabel(e) != label) throw new InvalidOperationException("Axis rename failed.");
        }

        internal static string TextContent(Entity e)
        {
            return Marshal.PtrToStringUni(ReadText(Checked(e, Text)));
        }

        internal static Point3d TextPoint(Entity e)
        {
            var xyz = new double[3];
            GetLocation(Checked(e, Text), xyz);
            return new Point3d(xyz);
        }

        internal static double PaperHeight(Entity e) { return GetTextHeight(Checked(e, Text), 1); }

        internal static void EditText(Entity e, string text, double height, Point3d point)
        {
            P obj = Checked(e, Text);
            if (!e.IsWriteEnabled) throw new InvalidOperationException("Read-only text.");
            if (TextContent(e) != text) TextValue(obj, text);
            if (Math.Abs(PaperHeight(e) - height) > 1e-6) TextHeight(obj, height, 1);
            if (TextPoint(e).DistanceTo(point) > Tol) TextLocation(obj, point.ToArray());
            e.RecordGraphicsModified(true);
            if (TextContent(e) != text || Math.Abs(PaperHeight(e) - height) > 1e-6 ||
                TextPoint(e).DistanceTo(point) > Tol)
                throw new InvalidOperationException("Text readback mismatch.");
        }
    }
}
