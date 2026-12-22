namespace T20Mcp
{
    using System;
    using System.Collections.Generic;
    using System.Linq;
    using Autodesk.AutoCAD.DatabaseServices;
    using Autodesk.AutoCAD.Geometry;

    internal static partial class Links
    {
        const string Number = "T20MCP_NUMBER_V1", Bay = "T20MCP_BAY_V1";

        internal static Point3d BayCenter(Polyline p)
        {
            if (!p.Closed || p.NumberOfVertices != 4 || Math.Abs(p.Elevation) > 1e-7 ||
                !p.Normal.IsEqualTo(Vector3d.ZAxis) || !p.Layer.StartsWith("PKNG", StringComparison.OrdinalIgnoreCase))
                throw new ArgumentException("Expected a closed PKNG rectangle at Z=0.");
            for (int i = 0; i < 4; i++)
            {
                var a = p.GetPoint3dAt(i);
                var u = p.GetPoint3dAt((i + 1) % 4) - a;
                var v = p.GetPoint3dAt((i + 3) % 4) - a;
                if (Math.Abs(p.GetBulgeAt(i)) > 1e-7 || u.Length < 1 || v.Length < 1 ||
                    Math.Abs(u.GetNormal().DotProduct(v.GetNormal())) > 1e-6)
                    throw new ArgumentException("Unsupported parking outline.");
            }
            return p.GetPoint3dAt(0) + (p.GetPoint3dAt(2) - p.GetPoint3dAt(0)) * 0.5;
        }

        internal static Entity NumberOf(Transaction tx, Polyline bay)
        {
            var id = Read(tx, bay, Number);
            if (id.IsNull || id.IsErased || id.ObjectClass.Name != Kernel.Text) return null;
            var e = (Entity)tx.GetObject(id, OpenMode.ForRead);
            return e.OwnerId == bay.OwnerId && Read(tx, e, Bay) == bay.ObjectId ? e : null;
        }

        internal static void ConnectNumber(Transaction tx, Polyline bay, Entity text)
        {
            Write(tx, bay, Number, text.ObjectId);
            Write(tx, text, Bay, bay.ObjectId);
            if (NumberOf(tx, bay) == null) throw new InvalidOperationException("Parking link did not persist.");
        }

        internal static Point3d CenterOf(Entity e)
        {
            var bounds = e.GeometricExtents;
            return bounds.MinPoint + (bounds.MaxPoint - bounds.MinPoint) * 0.5;
        }

        internal static void MoveNumber(Entity e, Point3d p)
        {
            var v = p - CenterOf(e);
            if (v.Length <= 0.05) return;
            if (!e.IsWriteEnabled) e.UpgradeOpen();
            e.TransformBy(Matrix3d.Displacement(v));
            if (p.DistanceTo(CenterOf(e)) > 0.05)
                throw new InvalidOperationException("Parking text is not centered.");
        }

        internal static void Follow(Transaction tx, Entity host, bool erase)
        {
            if (host is Line) { Sync(tx, (Line)host, erase); return; }
            var bay = host as Polyline;
            if (bay == null) return;
            var e = NumberOf(tx, bay);
            if (e == null) return;
            Kernel.RequireHost();
            if (erase)
            {
                if (!e.IsWriteEnabled) e.UpgradeOpen();
                e.Erase();
            }
            else MoveNumber(e, BayCenter(bay));
        }
    }

    internal sealed partial class Bridge
    {
        object Parking(Request r)
        {
            bool write = r.action == "number_parking_spaces";
            if (r.handles == null || r.handles.Length == 0 || r.handles.Length > 256 ||
                (write && (r.labels == null || r.labels.Length != r.handles.Length)))
                throw new ArgumentException("Provide one label per parking space.");
            var occupied = new List<Point3d>();
            if (write)
                foreach (ObjectId id in space)
                {
                    string kind = id.ObjectClass.Name;
                    if (kind != Kernel.Text && kind != "AcDbText" && kind != "AcDbMText") continue;
                    var e = (Entity)tx.GetObject(id, OpenMode.ForRead);
                    if (e.Bounds.HasValue) occupied.Add(Links.CenterOf(e));
                }
            var labels = new List<object>();
            bool allLinked = true;
            for (int i = 0; i < r.handles.Length; i++)
            {
                var poly = (Polyline)Find(r.handles[i], "AcDbPolyline", write);
                var p = Links.BayCenter(poly);
                var label = Links.NumberOf(tx, poly);
                if (write)
                {
                    if (label != null || occupied.Any(q => q.DistanceTo(p) < 1))
                        throw new ArgumentException("Parking space already labelled or overlapping: " + poly.Handle);
                    label = New(Kernel.Text);
                    MakeText(label, p, r.labels[i], r.height ?? 3.0);
                    Links.MoveNumber(label, p);
                    Links.ConnectNumber(tx, poly, label);
                    occupied.Add(p);
                }
                allLinked &= label != null;
                labels.Add(new { bay = poly.Handle.ToString(), center = XY(p), linked = label != null,
                    handle = label == null ? null : label.Handle.ToString(),
                    text = label == null ? null : Kernel.TextContent(label),
                    aligned = label != null && p.DistanceTo(Links.CenterOf(label)) <= 0.05 });
            }
            return new { success = true, linked = allLinked, labels };
        }
    }
}
