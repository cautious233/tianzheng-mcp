// Parameterized T20 rectangular columns. No DBX database, clone or drawing template.
namespace T20Mcp
{
    using System;
    using System.Collections.Generic;
    using System.Linq;
    using System.Runtime.InteropServices;
    using Autodesk.AutoCAD.DatabaseServices;
    using Autodesk.AutoCAD.Geometry;
    using P = System.IntPtr;

    internal static partial class Kernel
    {
        internal const string Column = "TDbColumn";
        const int Rectangle = 1;

        // The TColumnData base is not the AcDbEntity pointer. Let the host CRT
        // adjust it using the two compiler descriptors from the checked build.
        [DllImport("vcruntime140.dll", EntryPoint="__RTDynamicCast", ExactSpelling=true, CallingConvention=CallingConvention.Cdecl)]
        static extern P CastColumn(P obj, int displacement, P from, P to, int reference);
        [DllImport(kernel, EntryPoint="?GetSectionShape@TColumnData@@QEBA?AW4TSectionShape@1@XZ", ExactSpelling=true)]
        static extern int SectionKind(P data);
        [DllImport(kernel, EntryPoint="?GetHeight@TColumnData@@QEBANXZ", ExactSpelling=true)]
        static extern double ColumnRise(P data);
        [DllImport(kernel, EntryPoint="?GetLocation@TColumnData@@QEBA?AVTADSGePoint3d@@XZ", ExactSpelling=true)]
        static extern P ColumnPosition(P data, [Out] double[] xyz);
        [DllImport(kernel, EntryPoint="?SetHeight@TColumnData@@QEAAXN@Z", ExactSpelling=true)]
        static extern void ColumnRise(P data, double height);
        [DllImport(kernel, EntryPoint="?SetLocation@TColumnData@@QEAAXAEBVTADSGePoint3d@@@Z", ExactSpelling=true)]
        static extern void SetColumnPosition(P data, [In] double[] xyz);
        [DllImport(kernel, EntryPoint="?SetSectionShape@TColumnData@@QEAAXW4TSectionShape@1@@Z", ExactSpelling=true)]
        static extern void SectionKind(P data, int kind);
        [DllImport(kernel, EntryPoint="?SetOutlinePoly@TColumnData@@QEAAXAEBVTGGePoly2D@@@Z", ExactSpelling=true)]
        static extern void ColumnOutline(P data, P path);
        [DllImport(kernel, EntryPoint="?ConstructRectShape@TDbColumn@@QEBA_NAEBVTADSGePoint3d@@NNAEAVTGGePoly2D@@@Z", ExactSpelling=true)]
        static extern byte ColumnRect(P obj, [In] double[] xyz, double width, double depth, P path);
        [DllImport(kernel, EntryPoint="?SetLayerHatch2d@TDbColumn@@QEAAXVAcDbObjectId@@@Z", ExactSpelling=true)]
        static extern void ColumnHatch(P obj, P layer);

        static P ColumnData(P obj)
        {
            P from = P.Add(verified, ColumnTypeRva), to = P.Add(verified, ColumnDataRva);
            if (Marshal.PtrToStringAnsi(P.Add(from, 2 * P.Size)) != ".?AVTDbColumn@@" ||
                Marshal.PtrToStringAnsi(P.Add(to, 2 * P.Size)) != ".?AVTColumnData@@")
                throw new NotSupportedException("T20 column type metadata mismatch.");
            P data = CastColumn(obj, 0, from, to, 0);
            if (data == P.Zero || data == obj) throw new InvalidOperationException("Missing T20 column data.");
            return data;
        }

        internal static void VerifyRectangle(Entity e, Point3d center, double height)
        {
            P data = ColumnData(Checked(e, Column));
            var xyz = new double[3];
            ColumnPosition(data, xyz);
            if (SectionKind(data) != Rectangle || !(Math.Abs(ColumnRise(data) - height) <= Tol) ||
                !(new Point3d(xyz).DistanceTo(center) <= Tol))
                throw new InvalidOperationException("Expected a native rectangular section with matching center and height.");
        }

        internal static void SetRectangle(Entity e, Point3d center, double width, double depth,
                                          double height, double angle, ObjectId hatch)
        {
            P obj = Checked(e, Column);
            if (!e.IsWriteEnabled || !e.ObjectId.IsNull) throw new InvalidOperationException("Expected a new T20 column.");
            P data = ColumnData(obj);
            SetColumnPosition(data, center.ToArray());
            ColumnRise(data, height);
            SectionKind(data, Rectangle);
            ColumnHatch(obj, hatch.OldIdPtr);
            WithPath(delegate(P blob) {
                if (ColumnRect(obj, center.ToArray(), width, depth, blob) == 0 || Segments(blob) != 4)
                    throw new InvalidOperationException("T20 rejected the rectangular profile.");
                ColumnOutline(data, blob);
            });
            if (angle != 0) e.TransformBy(Matrix3d.Rotation(angle, Vector3d.ZAxis, center));
            VerifyRectangle(e, center, height);
        }
    }

    internal sealed partial class Bridge
    {
        sealed class RectangleState
        {
            internal readonly Point3d center;
            internal readonly Point3d[] corners;
            internal readonly double width, depth, height, angle;
            internal readonly string hatch;

            internal RectangleState(Entity e)
            {
                var record = Data(e.ObjectId);
                center = (Point3d)record.First(t => t.TypeCode == 11).Value;
                height = (double)record.First(t => t.TypeCode == 149).Value;
                Kernel.VerifyRectangle(e, center, height);
                hatch = record.Where(t => t.TypeCode == 411).Select(t => (string)t.Value).FirstOrDefault();
                corners = record.Where(t => t.TypeCode == 10).Select(t => (Point3d)t.Value).ToArray();
                if (corners.Length != 4 || record.Any(t => t.TypeCode == 50 && Math.Abs((double)t.Value) > 1e-9))
                    throw new InvalidOperationException("Expected four straight edges on column " + e.Handle);
                var side = corners[1] - corners[0];
                angle = Math.Atan2(side.Y, side.X);
                width = side.Length;
                depth = (corners[2] - corners[1]).Length;
                if (!(width > Kernel.Tol && depth > Kernel.Tol && height > 0))
                    throw new InvalidOperationException("Invalid column dimensions.");
                Check(center, width, depth, height, angle);
            }

            internal void Check(Point3d p, double w, double d, double h, double a)
            {
                var u = new Vector3d(Math.Cos(a), Math.Sin(a), 0) * (w / 2);
                var v = new Vector3d(-Math.Sin(a), Math.Cos(a), 0) * (d / 2);
                var expected = new[] { p - u - v, p + u - v, p + u + v, p - u + v };
                if (!(center.DistanceTo(p) <= Kernel.Tol && Math.Abs(height - h) <= Kernel.Tol &&
                      corners.Zip(expected, (x, y) => x.DistanceTo(y)).All(dist => dist <= Kernel.Tol)))
                    throw new InvalidOperationException("T20 column center, height or corners differ from the request.");
            }

            internal object Info(Entity e)
            {
                return new { handle = e.Handle.ToString(), entity_type = "TCH_COLUMN", shape = "rectangle",
                    layer = e.Layer, hatch_layer = hatch, center = Coordinates(center),
                    width = Math.Round(width, 6), depth = Math.Round(depth, 6), height = Math.Round(height, 6),
                    rotation_deg = Rotation(angle), corners = corners.Select(Coordinates).ToArray() };
            }
        }

        // Keep full precision for validation. Suppress floating-point noise only
        // in the returned measurements, especially after rotation at large WCS values.
        static double[] Coordinates(Point3d p)
        {
            return p.ToArray().Select(v => Math.Round(v, 6)).ToArray();
        }

        static double Rotation(double angle)
        {
            return Math.Round(Degrees(angle), 8) % 360;
        }

        object ColumnInfo(Request r)
        {
            if (r.handles == null || r.handles.Length < 1 || r.handles.Length > 256)
                throw new ArgumentException("Supply 1–256 rectangular column handles.");
            var items = new List<object>();
            foreach (var h in r.handles)
            {
                var e = Find(h, Kernel.Column, false);
                items.Add(new RectangleState(e).Info(e));
            }
            return new { success = true, count = items.Count, items };
        }

        object Columns(Request r)
        {
            double h = r.height ?? 3000;
            if (r.points == null || r.points.Length < 1 || r.points.Length > 256 ||
                (r.action == "column_create" && r.points.Length != 1) ||
                !(r.width >= 1 && r.width <= 1e7 && r.depth >= 1 && r.depth <= 1e7 &&
                  h >= 1 && h <= 1e7 && Math.Abs(r.rotation_deg) <= 360))
                throw new ArgumentException("Expected 1–256 centers, dimensions 1–10000000 mm and rotation within ±360°.");
            var centers = r.points.Select(Point).ToArray();
            for (int i = 1; i < centers.Length; i++)
                if (centers.Take(i).Any(c => centers[i].DistanceTo(c) <= Kernel.Tol))
                    throw new ArgumentException("Duplicate column centers.");
            foreach (ObjectId id in space)
            {
                if (id.ObjectClass.Name != Kernel.Column) continue;
                var existing = (Point3d)Data(id).First(v => v.TypeCode == 11).Value;
                if (centers.Any(p => p.DistanceTo(existing) <= Kernel.Tol))
                    throw new InvalidOperationException("A column already occupies a requested center: " + id.Handle);
            }
            double angle = r.rotation_deg * Math.PI / 180;
            var layer = Layer("COLUMN");
            var hatch = Layer("PUB_HATCH");
            var ids = new List<ObjectId>();
            foreach (var p in centers)
            {
                using (var e = New(Kernel.Column))
                {
                    e.SetDatabaseDefaults(db);
                    e.LayerId = layer;
                    // No temporary column at the origin can change wall junctions.
                    Kernel.SetRectangle(e, p, r.width, r.depth, h, angle, hatch);
                    Append(e);
                    ids.Add(e.ObjectId);
                }
            }
            for (int i = 0; i < ids.Count; i++)
            {
                var e = (Entity)tx.GetObject(ids[i], OpenMode.ForRead);
                var state = new RectangleState(e);
                state.Check(centers[i], r.width, r.depth, h, angle);
                if (e.LayerId != layer || !String.Equals(state.hatch, "PUB_HATCH", StringComparison.OrdinalIgnoreCase))
                    throw new InvalidOperationException("T20 column layer or hatch does not match.");
            }
            return new { success = true, entity_type = "TCH_COLUMN", shape = "rectangle", source = "native",
                handles = ids.Select(id => id.Handle.ToString()).ToArray(), count = ids.Count, r.width, r.depth,
                height = h, rotation_deg = Rotation(angle) };
        }
    }
}
