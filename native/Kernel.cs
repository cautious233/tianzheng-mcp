// T20 V9 x64 ABI adapter. No library search, private field offsets or DXF mutation.
// Call only after RequireHost() and checking the concrete RX class of the object.
namespace T20Mcp
{
    using System;
    using System.IO;
    using System.Diagnostics;
    using System.Runtime.InteropServices;
    using System.Security.Cryptography;
    using Autodesk.AutoCAD.DatabaseServices;
    using Autodesk.AutoCAD.Geometry;
    using P = System.IntPtr;

    internal static partial class Kernel
    {
        const string kernel = "tch_kernal.arx";
        const string KnownBuild = "8AAB93D7FC5B62BCD8C27D4AF330747613A65B8ADE56AE8AE3487B070BE34DF5";
        static P verified;
        internal static string InstallRoot { get; private set; }

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
        static extern P GetModuleHandle(string name);

        internal static bool Loaded { get { return GetModuleHandle(kernel) != P.Zero; } }

        internal static void RequireHost()
        {
            var address = GetModuleHandle(kernel);
            if (address == P.Zero || P.Size != 8)
                throw new NotSupportedException("Open T20 V9 x64 before using native tools.");
            if (verified == address) return;
            using (var process = Process.GetCurrentProcess())
            {
                var host = process.MainModule.FileVersionInfo;
                if (host.ProductMajorPart != 24 || host.ProductMinorPart != 3)
                    throw new NotSupportedException("Expected AutoCAD 2024 (R24.3).");
                foreach (ProcessModule m in process.Modules)
                {
                    if (m.BaseAddress != address || !m.ModuleName.Equals(kernel, StringComparison.OrdinalIgnoreCase))
                        continue;
                    using (var f = File.OpenRead(m.FileName))
                    using (var sha = SHA256.Create())
                    {
                        if (BitConverter.ToString(sha.ComputeHash(f)).Replace("-", "") != KnownBuild)
                            break;
                    }
                    InstallRoot = Directory.GetParent(Path.GetDirectoryName(m.FileName)).FullName;
                    verified = address;
                    return;
                }
            }
            throw new NotSupportedException("Unsupported T20 kernel build. Native writes disabled.");
        }

        [DllImport(kernel,EntryPoint="??0TGGePoly2D@@QEAA@XZ",ExactSpelling=true)]
        static extern P Construct(P blob);
        [DllImport(kernel,EntryPoint="??1TGGePoly2D@@UEAA@XZ",ExactSpelling=true)]
        static extern void Dispose(P blob);
        [DllImport(kernel,EntryPoint="?AppendNode@TGGePoly2D@@UEAAXAEBVTADSGePoint3d@@NW4Visibility@AcDb@@@Z",ExactSpelling=true)]
        static extern void Append(P blob,[In] double[] xyz,double bulge,int visible);
        [DllImport(kernel,EntryPoint="?TotalSegments@TGGePoly2D@@QEBAHXZ",ExactSpelling=true)]
        static extern int Segments(P blob);
        [DllImport(kernel,EntryPoint="?SetPoly2D@TDbSymbSection@@QEAAXAEBVTGGePoly2D@@@Z",ExactSpelling=true)]
        static extern void SetPoly(P sym,P blob);
        [DllImport(kernel,EntryPoint="?SetViewDirection@TDbSymbSection@@QEAAXN@Z",ExactSpelling=true)]
        static extern void SetDirection(P sym,double angle);
        [DllImport(kernel,EntryPoint="?SetViewDirection2@TDbSymbSection@@QEAAXN@Z",ExactSpelling=true)]
        static extern void SetDirection2(P sym,double angle);
        [DllImport(kernel,EntryPoint="?SetText@TDbSymbSection@@QEAAXPEB_W@Z",ExactSpelling=true,CharSet=CharSet.Unicode)]
        static extern void SetText(P sym,string text);
        [DllImport(kernel,EntryPoint="??0TGGeCurveSegment@@QEAA@AEBVTADSGePoint3d@@0NH@Z",ExactSpelling=true)]
        static extern P Curve(P blob,[In] double[] a,[In] double[] b,double bulge,int flag);
        [DllImport(kernel,EntryPoint="?AddAxis@TDbAxisLabelSet@@QEAAHVTGGeCurveSegment@@HPEB_WH@Z",ExactSpelling=true,CharSet=CharSet.Unicode)]
        static extern int AddAxis(P obj,P curve,int sides,string text,int flag);
        [DllImport(kernel,EntryPoint="?GetAxisNum@TDbAxisLabelSet@@QEBAHXZ",ExactSpelling=true)]
        static extern int GetCount(P obj);
        [DllImport(kernel,EntryPoint="?GetLabel@TDbAxisLabelSet@@QEBAPEB_WH@Z",ExactSpelling=true)]
        static extern P Label(P obj,int index);
        [DllImport(kernel,EntryPoint="?GetAxisVisSides@TDbAxisLabelSet@@QEBAHH@Z",ExactSpelling=true)]
        static extern int Sides(P obj,int idx);
        [DllImport(kernel,EntryPoint="?GetVisSides@TDbAxisLabelSet@@QEBAHXZ",ExactSpelling=true)]
        static extern int GlobalSides(P obj);
        [DllImport(kernel,EntryPoint="?SetTextStyleId@TDbSymbWithText@@QEAAXVAcDbObjectId@@@Z",ExactSpelling=true)]
        static extern void SectionStyle(P obj,P id);
        [DllImport(kernel,EntryPoint="?SetTextHeight@TDbSymbWithText@@QEAAXN@Z",ExactSpelling=true)]
        static extern void Height(P obj,double ht);
        [DllImport(kernel,EntryPoint="?SetTextLayerId@TDbSymbWithText@@QEAAXVAcDbObjectId@@@Z",ExactSpelling=true)]
        static extern void SectionLayer(P obj,P id);
        [DllImport(kernel,EntryPoint="?SetCornerAddText@TDbSymbSection@@QEAAX_N@Z",ExactSpelling=true)]
        static extern void Corner(P obj,byte yes);
        [DllImport(kernel,EntryPoint="?SetTextStyleId@TDbAxisLabelSet@@QEAAXVAcDbObjectId@@@Z",ExactSpelling=true)]
        static extern void AxisStyle(P obj,P id);
        [DllImport(kernel,EntryPoint="?SetTextLayerId@TDbAxisLabelSet@@QEAAXVAcDbObjectId@@@Z",ExactSpelling=true)]
        static extern void AxisLayer(P obj,P id);
        [DllImport(kernel,EntryPoint="?SetAxisVisSides@TDbAxisLabelSet@@QEAAXHH@Z",ExactSpelling=true)]
        static extern void AxisSides(P obj,int idx,int mask);
        [DllImport(kernel,EntryPoint="?SetVisSides@TDbAxisLabelSet@@QEAAXH@Z",ExactSpelling=true)]
        static extern void SetSides(P obj,int mask);
        [DllImport(kernel,EntryPoint="?SetLeaderLen@TDbAxisLabelSet@@QEAAXHNH@Z",ExactSpelling=true)]
        static extern void Leader(P obj,int index,double v,int paper);
        [DllImport(kernel,EntryPoint="?SetCirRadius@TDbAxisLabelSet@@QEAAXNH@Z",ExactSpelling=true)]
        static extern void Radius(P obj,double v,int paper);
        [DllImport(kernel,EntryPoint="?GetLabelCenter@TDbAxisLabelSet@@QEBA?AVTADSGePoint3d@@HH@Z",ExactSpelling=true)]
        static extern P Center(P obj,[Out] double[] p,int index,int side);
        [DllImport(kernel,EntryPoint="?SetFirstAxis@TDbAxisLabelSet@@QEAAXVTGGeCurveSegment@@@Z",ExactSpelling=true)]
        static extern void SetFirst(P obj, P curve);
        [DllImport(kernel,EntryPoint="?GetCirRadius@TDbAxisLabelSet@@QEBANH@Z",ExactSpelling=true)]
        static extern double GetRadius(P obj, int paper);
        [DllImport(kernel,EntryPoint="?GetLeaderLen@TDbAxisLabelSet@@QEBANHH@Z",ExactSpelling=true)]
        static extern double GetLeader(P obj, int side, int paper);
        [DllImport(kernel,EntryPoint="?GetPoly2D@TDbSymbSection@@QEBAXAEAVTGGePoly2D@@@Z",ExactSpelling=true)]
        static extern void ReadPoly(P obj, P blob);
        [DllImport(kernel,EntryPoint="?GetPointListAt@TGGePoly2D@@QEBAAEBVTADSGePoint3d@@H@Z",ExactSpelling=true)]
        static extern P Vertex(P blob, int index);
        [DllImport(kernel,EntryPoint="?GetText@TDbSymbSection@@QEBAPEB_WXZ",ExactSpelling=true)]
        static extern P SectionText(P obj);
        [DllImport(kernel,EntryPoint="?GetViewDirection@TDbSymbSection@@QEBANXZ",ExactSpelling=true)]
        static extern double Direction(P obj);
        [DllImport(kernel,EntryPoint="?GetViewDirection2@TDbSymbSection@@QEBANXZ",ExactSpelling=true)]
        static extern double Direction2(P obj);
        [DllImport(kernel,EntryPoint="?SetShowSectionLine@TDbSymbSection@@QEAAX_N@Z",ExactSpelling=true)]
        static extern void Show(P obj, byte yes);
        [DllImport(kernel,EntryPoint="?IsShowSectionLine@TDbSymbSection@@QEBA_NXZ",ExactSpelling=true)]
        static extern byte Shown(P obj);

        const int BufferSize = 512; // oversized storage for one placement-constructed value on this ABI
        internal const string Axis = "TDbAxisLabelSet", Section = "TDbSymbSection";
        internal const double Tol = 0.001;

        static P Checked(Entity e, string type)
        {
            RequireHost();
            if (e == null || e.IsDisposed || e.GetRXClass().Name != type)
                throw new InvalidOperationException("Expected " + type);
            return e.UnmanagedObject;
        }

        internal static void SetAxis(Entity e, Point3d a, Point3d b, string label,
                                     double radius, double offset, ObjectId style, ObjectId layer)
        {
            P obj = Checked(e, Axis);
            bool create = label != null;
            if (!e.IsWriteEnabled || GetCount(obj) != (create ? 0 : 1))
                throw new InvalidOperationException("Expected a writable single-axis label.");
            if (create)
            {
                AxisStyle(obj, style.OldIdPtr);
                AxisLayer(obj, layer.OldIdPtr);
                Radius(obj, radius, 0);
                Leader(obj, 0, offset - radius, 0);
                Leader(obj, 1, offset - radius, 0);
            }
            P blob = Marshal.AllocHGlobal(BufferSize);
            try
            {
                // Both named methods consume and destroy their by-value segment.
                Curve(blob, a.ToArray(), b.ToArray(), 0, 1);
                if (create) AddAxis(obj, blob, 1, label, 0);
                else SetFirst(obj, blob);
            }
            finally { Marshal.FreeHGlobal(blob); }
            if (GetCount(obj) != 1) throw new InvalidOperationException("Axis creation failed.");
            if (create)
            {
                AxisSides(obj, 0, 1);
                SetSides(obj, 1);
                if (ReadLabel(e) != label)
                    throw new InvalidOperationException("Axis number did not round-trip.");
            }
            else e.RecordGraphicsModified(true);
            if (!Matches(e, a, b))
                throw new InvalidOperationException("T20 axis geometry mismatch.");
        }

        internal static void ChangeAxisStyle(Entity e, ObjectId style)
        {
            P obj = Checked(e, Axis);
            if (!e.IsWriteEnabled || style.IsNull || GetCount(obj) != 1)
                throw new InvalidOperationException("Expected a writable single-axis label and a style.");
            AxisStyle(obj, style.OldIdPtr);
            e.RecordGraphicsModified(true);
        }

        internal static string ReadLabel(Entity e)
        {
            P obj = Checked(e, Axis);
            if (GetCount(obj) != 1 || Sides(obj, 0) != 1 || GlobalSides(obj) != 1)
                throw new InvalidOperationException("Expected a single linked T20 axis label.");
            return Marshal.PtrToStringUni(Label(obj, 0));
        }

        internal static Point3d Circle(Entity e, int side)
        {
            P obj = Checked(e, Axis);
            if (GetCount(obj) != 1) throw new InvalidOperationException("Invalid axis count.");
            var pt = new double[3];
            Center(obj, pt, 0, side);
            return new Point3d(pt);
        }

        internal static bool Matches(Entity e, Point3d a, Point3d b)
        {
            P obj = Checked(e, Axis);
            var dir = (b - a).GetNormal();
            double r = GetRadius(obj, 0);
            return Circle(e, 0).DistanceTo(a - dir * (r + GetLeader(obj, 0, 0))) <= Tol &&
                   Circle(e, 1).DistanceTo(b + dir * (r + GetLeader(obj, 1, 0))) <= Tol;
        }

        static void WithPath(Action<P> use)
        {
            P blob = Marshal.AllocHGlobal(BufferSize);
            try
            {
                Construct(blob);
                try { use(blob); }
                finally { Dispose(blob); }
            }
            finally { Marshal.FreeHGlobal(blob); }
        }

        internal static void SetSection(Entity e, Point3d[] path, double first, double last, string text,
                                        double? height, bool? show, bool? corners, ObjectId style, ObjectId layer)
        {
            P obj = Checked(e, Section);
            if (!e.IsWriteEnabled) throw new InvalidOperationException("Section is read-only.");
            if (!style.IsNull)
            {
                SectionStyle(obj, style.OldIdPtr);
                SectionLayer(obj, layer.OldIdPtr);
            }
            if (height.HasValue) Height(obj, height.Value);
            if (corners.HasValue) Corner(obj, (byte)(corners.Value ? 1 : 0));
            WithPath(delegate(P blob) {
                foreach (var pt in path) Append(blob, pt.ToArray(), 0, 0);
                if (Segments(blob) != path.Length - 1)
                    throw new InvalidOperationException("T20 rejected path vertices.");
                SetPoly(obj, blob);
            });
            SetDirection(obj, first);
            SetDirection2(obj, last);
            SetText(obj, text);
            if (show.HasValue) Show(obj, (byte)(show.Value ? 1 : 0));
            if (!e.ObjectId.IsNull) e.RecordGraphicsModified(true);
            Point3d[] actual = SectionPath(e);
            if (actual.Length != path.Length || ReadSectionText(e) != text ||
                Math.Cos(Direction(obj) - first) < 1 - 1e-10 ||
                Math.Cos(Direction2(obj) - last) < 1 - 1e-10 ||
                (show.HasValue && show.Value != SectionShown(e)))
                throw new InvalidOperationException("T20 section properties did not round-trip.");
            for (int i = 0; i < path.Length; i++)
                if (actual[i].DistanceTo(path[i]) > Tol)
                    throw new InvalidOperationException("T20 section vertex mismatch: " + i);
        }

        internal static string ReadSectionText(Entity e)
        {
            return Marshal.PtrToStringUni(SectionText(Checked(e, Section)));
        }
        internal static bool SectionShown(Entity e) { return Shown(Checked(e, Section)) != 0; }
        internal static double[] Angles(Entity e)
        {
            P obj = Checked(e, Section);
            return new[] {Direction(obj), Direction2(obj)};
        }
        internal static Point3d[] SectionPath(Entity e)
        {
            P obj = Checked(e, Section);
            Point3d[] result = null;
            WithPath(delegate(P blob) {
                ReadPoly(obj, blob);
                int n = Segments(blob) + 1;
                if (n < 2 || n > 4096) throw new InvalidOperationException("Unsupported section path.");
                result = new Point3d[n];
                for (int i = 0; i < n; i++)
                {
                    var pt = new double[3];
                    P address = Vertex(blob, i);
                    if (address == P.Zero) throw new InvalidOperationException("Missing section vertex.");
                    Marshal.Copy(address, pt, 0, 3);
                    result[i] = new Point3d(pt);
                }
            });
            return result;
        }
    }
}
