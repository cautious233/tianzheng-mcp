namespace T20Mcp
{
    using System;
    using System.Collections.Generic;
    using System.Linq;
    using Autodesk.AutoCAD.DatabaseServices;
    using Autodesk.AutoCAD.Geometry;

    public sealed class TextChange
    {
        public string handle { get; set; }
        public string expected { get; set; }
        public string text { get; set; }
        public double? height { get; set; }
        public double[] point { get; set; }
    }

    public sealed class VertexEdit
    {
        public string op { get; set; }
        public int? index { get; set; }
        public double[] point { get; set; }
    }

    internal sealed partial class Bridge
    {
        // Existing labels are edited in place. A bad handle or a readback mismatch
        // aborts the transaction, including earlier rows of the same request.
        object Renumber(Request r)
        {
            bool axis = r.action == "renumber_axes", sync = r.action == "sync_parking";
            if (r.handles == null || r.handles.Length == 0 || r.handles.Length > 256 ||
                (!sync && (r.labels == null || r.labels.Length != r.handles.Length ||
                            r.labels.Distinct(StringComparer.OrdinalIgnoreCase).Count() != r.labels.Length)) ||
                (r.expected != null && r.expected.Length != r.handles.Length))
                throw new ArgumentException("Supply 1–256 distinct hosts with one unique new number per host.");
            var used = new HashSet<ObjectId>();
            var rows = new List<object>();
            for (int i = 0; i < r.handles.Length; i++)
            {
                var host = axis ? (Entity)Axis(r.handles[i], false) :
                    Find(r.handles[i], "AcDbPolyline", false);
                if (!used.Add(host.ObjectId)) throw new ArgumentException("Repeated host: " + host.Handle);
                var targets = new List<Entity>();
                Point3d center = Point3d.Origin;
                if (axis)
                {
                    var line = (Line)host;
                    for (int end = 0; end < 2; end++)
                    {
                        var e = Links.Partner(tx, line, end);
                        if (e != null) targets.Add(e);
                        else if (Links.HasEnd(tx, line, end))
                            throw new InvalidOperationException("Broken axis link: " + host.Handle);
                    }
                }
                else
                {
                    var bay = (Polyline)host;
                    center = Links.BayCenter(bay);
                    var label = Links.NumberOf(tx, bay);
                    if (label != null) targets.Add(label);
                }
                if (targets.Count == 0) throw new ArgumentException("No linked number: " + host.Handle);
                string replacement = sync ? Kernel.TextContent(targets[0]) : r.labels[i];
                Text(replacement, sync ? 1024 : 32);
                var old = new List<string>();
                var shifted = false;
                foreach (var e in targets)
                {
                    string previous = axis ? Kernel.ReadLabel(e) : Kernel.TextContent(e);
                    old.Add(previous);
                    if (r.expected != null && r.expected[i] != previous)
                        throw new InvalidOperationException("Number changed since selection: " + host.Handle);
                    if (!axis) shifted = center.DistanceTo(Links.CenterOf(e)) > 0.05;
                    if (!r.apply) continue;
                    Layer(host.Layer);
                    Layer(e.Layer);
                    tx.GetObject(e.ObjectId, OpenMode.ForWrite);
                    if (axis) Kernel.Rename(e, replacement);
                    else
                    {
                        if (!sync && previous != replacement)
                            Kernel.EditText(e, replacement, Kernel.PaperHeight(e), Kernel.TextPoint(e));
                        Links.MoveNumber(e, center);
                        if (Kernel.TextContent(e) != replacement || center.DistanceTo(Links.CenterOf(e)) > 0.05)
                            throw new InvalidOperationException("Parking text check failed.");
                    }
                }
                rows.Add(new { handle = host.Handle.ToString(), previous = old, label = replacement,
                    labels = targets.Select(e => e.Handle.ToString()).ToArray(), was_off_center = shifted });
            }
            return new { success = true, applied = r.apply, count = rows.Count, rows };
        }

        object EditText(Request r)
        {
            if (r.changes == null || r.changes.Length < 1 || r.changes.Length > 80)
                throw new ArgumentException("Supply 1–80 text changes.");
            var used = new HashSet<ObjectId>();
            var rows = new List<object>();
            foreach (var c in r.changes)
            {
                var e = Find(c.handle, Kernel.Text, r.apply);
                if (!used.Add(e.ObjectId) || Links.IsParkingText(tx, e))
                    throw new ArgumentException("Duplicate or parking label. Use renumber_parking_spaces for linked labels.");
                string old = Kernel.TextContent(e);
                if (old != c.expected)
                    throw new InvalidOperationException("Text changed since selection: " + e.Handle);
                if (c.point == null && c.height == null && c.text == null)
                    throw new ArgumentException("Supply text, point or height.");
                var at = Kernel.TextPoint(e);
                var h = Kernel.PaperHeight(e);
                var p = c.point == null ? at : Point(c.point) + Vector3d.ZAxis * at.Z;
                double height = c.height ?? h;
                string value = c.text ?? old;
                Text(value, 1024);
                if (!(height > 0 && height <= 100))
                    throw new ArgumentException("Invalid paper text height.");
                if (r.apply) Kernel.EditText(e, value, height, p);
                rows.Add(new { handle = e.Handle.ToString(), before = new { text = old, point = XY(at), height = h },
                    after = new { text = value, point = XY(p), height } });
            }
            return new { success = true, applied = r.apply, count = rows.Count, rows };
        }

        object EditSection(Request r)
        {
            var e = Find(r.handle, Kernel.Section, r.apply);
            var path = Kernel.SectionPath(e).ToList();
            if (path.Count > 255 || path.Any(p => Math.Abs(p.Z) > 1e-7))
                throw new ArgumentException("Expected a planar T20 V9 section with 2–255 points.");
            var before = path.Select(XY).ToArray();
            var oldAngles = Kernel.Angles(e);
            string oldText = Kernel.ReadSectionText(e);
            if (!r.flip && r.edits == null && r.text == null && !r.show_line.HasValue &&
                !r.corner_labels.HasValue && !r.height.HasValue)
                throw new ArgumentException("No section changes specified.");
            double side = Math.Cos(oldAngles[0] - Normal(path[0], path[1], 1));
            int n = path.Count;
            if (Math.Abs(side) < 1 - 1e-6 ||
                Math.Cos(oldAngles[1] - Normal(path[n-2], path[n-1], side)) < 1 - 1e-6)
                throw new ArgumentException("Ambiguous section side. Use native_section with a full path and direction.");
            if (r.flip) side = -side;
            if (r.edits != null)
            {
                if (r.edits.Length == 0 || r.edits.Length > 255)
                    throw new ArgumentException("Supply 1–255 vertex edits.");
                foreach (var edit in r.edits)
                {
                    int i = edit.index ?? -1;
                    if (i < 0 || i > path.Count || (i == path.Count && edit.op != "insert"))
                        throw new ArgumentException("Section index out of range: " + i);
                    if (edit.op == "move") path[i] = Point(edit.point);
                    else if (edit.op == "insert") path.Insert(i, Point(edit.point));
                    else if (edit.op == "remove" && edit.point == null) path.RemoveAt(i);
                    else throw new ArgumentException("Invalid vertex edit.");
                }
            }
            n = path.Count;
            if (n < 2 || n > 255 || (r.height.HasValue && !(r.height.Value > 0 && r.height.Value <= 100)))
                throw new ArgumentException("Expected 2–255 points and paper height in (0,100].");
            for (int j = 1; j < n; j++)
                if (path[j].DistanceTo(path[j-1]) <= Kernel.Tol)
                    throw new ArgumentException("Coincident consecutive section vertices.");
            string value = r.text ?? oldText;
            Text(value, 64);
            var angles = new[] { Normal(path[0], path[1], side), Normal(path[n-2], path[n-1], side) };
            bool show = r.show_line ?? Kernel.SectionShown(e);
            if (r.apply)
                Kernel.SetSection(e, path.ToArray(), angles[0], angles[1], value, r.height,
                    show, r.corner_labels, ObjectId.Null, e.LayerId);
            return new { success = true, applied = r.apply, handle = e.Handle.ToString(),
                before = new { points = before, angles = oldAngles, Text = oldText },
                properties = new { points = path.Select(XY).ToArray(), angles, Text = value, show_line = show } };
        }
    }
}
