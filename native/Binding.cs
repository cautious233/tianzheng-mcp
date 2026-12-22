namespace T20Mcp
{
    using System;
    using System.Collections.Generic;
    using System.Runtime.InteropServices;
    using Autodesk.AutoCAD.DatabaseServices;
    using Autodesk.AutoCAD.Geometry;
    using P = System.IntPtr;

    public sealed class BindingSpec
    {
        public string axis { get; set; }
        public string bubble { get; set; }
        public string endpoint { get; set; }
        public string text_handle { get; set; }
        public bool cad_circle { get; set; }
    }

    internal static partial class Kernel
    {
        [DllImport(kernel, EntryPoint="?IsHideAllAxisText@TDbAxisLabelSet@@QEBAHXZ", ExactSpelling=true)]
        static extern int Hidden(P obj);
        [DllImport(kernel, EntryPoint="?SetAllAxisTextHide@TDbAxisLabelSet@@QEAAXH@Z", ExactSpelling=true)]
        static extern void SetHidden(P obj, int hidden);

        internal static string BindingText(Entity e, Point3d a, Point3d b, Entity detached)
        {
            string current = ReadLabel(e);  // guards count and visible side before indexing
            P obj = Checked(e, Axis);
            double radius = GetRadius(obj, 0);
            double offset = radius + GetLeader(obj, 0, 0);
            var center = Circle(e, 0);
            if (!(radius > 0 && offset >= radius) ||
                center.DistanceTo(a + (a - b).GetNormal() * offset) > 0.1)
                throw new ArgumentException("Axis label is not centered beyond this endpoint.");
            // The localized COM switch is inverted on some V9 objects. Older
            // drawings can have an empty circle OR two numbers on top of each other.
            if (Hidden(obj) != 0 && detached == null)
                throw new ArgumentException("Provide text_handle for a hidden axis number.");
            if (detached == null) return current;
            var box = detached.GeometricExtents;
            if (!detached.Layer.Equals("AXIS_TEXT", StringComparison.OrdinalIgnoreCase) ||
                center.DistanceTo(Links.CenterOf(detached)) > 0.1 ||
                box.MinPoint.DistanceTo(box.MaxPoint) > 2 * radius + Tol)
                throw new ArgumentException("Expected centered T20 text on the axis text layer, fitting inside this circle.");
            return TextContent(detached);
        }

        internal static void ShowLabel(Entity e, string value)
        {
            Rename(e, value);
            P obj = Checked(e, Axis);
            SetHidden(obj, 0);
            if (Hidden(obj) != 0 || ReadLabel(e) != value)
                throw new InvalidOperationException("Failed to restore the embedded axis number.");
        }
    }

    internal static partial class Links
    {
        internal static bool HasOwner(Transaction tx, Entity label)
        {
            var id = Read(tx, label, Back);
            if (id.IsNull || id.IsErased) return false;
            var line = tx.GetObject(id, OpenMode.ForRead) as Line;
            return line != null && (Read(tx, line, Start) == label.ObjectId || Read(tx, line, End) == label.ObjectId);
        }
        internal static bool HasParkingReference(Transaction tx, Entity text)
        {
            return !Read(tx, text, Bay).IsNull;
        }
    }

    internal sealed partial class Bridge
    {
        // Earlier axis_create versions drew a tangent circle with a centered
        // DBText on AXIS_TEXT. Accept only that exact arrangement on explicit opt-in.
        object ConvertCircle(BindingSpec spec, Line line, int side, bool apply, HashSet<ObjectId> used)
        {
            var circle = (Circle)Find(spec.bubble, "AcDbCircle", apply);
            var text = (DBText)Find(spec.text_handle, "AcDbText", apply);
            var a = side == 0 ? line.StartPoint : line.EndPoint;
            var b = side == 0 ? line.EndPoint : line.StartPoint;
            double radius = circle.Radius;
            var target = a + (a - b).GetNormal() * radius;
            if (!used.Add(circle.ObjectId) || !used.Add(text.ObjectId) ||
                !circle.Layer.Equals("AXIS_TEXT", StringComparison.OrdinalIgnoreCase) ||
                text.LayerId != circle.LayerId || !circle.Normal.IsEqualTo(Vector3d.ZAxis) ||
                !text.Normal.IsEqualTo(Vector3d.ZAxis) || text.Justify != AttachmentPoint.MiddleCenter ||
                text.HasFields || !circle.ExtensionDictionary.IsNull || !text.ExtensionDictionary.IsNull ||
                !(radius > 0 && radius < 1e7) || circle.Center.DistanceTo(target) > 0.1 ||
                text.AlignmentPoint.DistanceTo(target) > 0.1)
                throw new ArgumentException("Expected an unannotated legacy AXIS_TEXT circle and centered TEXT tangent to the specified axis.");
            string value = text.TextString;
            Text(value, 32);
            string bubble = null;
            if (apply)
            {
                using (var label = New(Kernel.Axis))
                {
                    label.SetDatabaseDefaults(db);
                    label.LayerId = Layer("AXIS");
                    Kernel.SetAxis(label, a, b, value, radius, radius, Style("_TCH_AXIS"), text.LayerId);
                    Append(label);
                    Links.Connect(tx, line, label, side);
                    if (Kernel.Circle(label, 0).DistanceTo(target) > Kernel.Tol || Kernel.ReadLabel(label) != value)
                        throw new InvalidOperationException("Legacy circle conversion did not round-trip.");
                    bubble = label.Handle.ToString();
                    text.Erase();
                    circle.Erase();
                }
            }
            return new { axis = line.Handle.ToString(), bubble, previous_bubble = spec.bubble, spec.endpoint,
                label = value, detached_text = spec.text_handle, will_erase_text = true,
                will_replace_circle = true, applied = apply };
        }

        // Explicit handles only. Never infer which labels to consume by scanning nearby text.
        object Bind(Request r)
        {
            if (r.bindings == null || r.bindings.Length < 1 || r.bindings.Length > 80)
                throw new ArgumentException("Provide 1–80 explicit bindings.");
            var endpoints = new HashSet<string>();
            var referenced = new HashSet<ObjectId>();
            var rows = new List<object>();
            foreach (var spec in r.bindings)
            {
                if (spec == null || (spec.endpoint != "start" && spec.endpoint != "end"))
                    throw new ArgumentException("Specify start or end for each binding.");
                int side = spec.endpoint == "start" ? 0 : 1;
                var line = Axis(spec.axis, r.apply);
                if (!endpoints.Add(line.Handle + "/" + spec.endpoint) || Links.Partner(tx, line, side) != null)
                    throw new ArgumentException("Axis endpoint already assigned.");
                if (spec.cad_circle)
                {
                    rows.Add(ConvertCircle(spec, line, side, r.apply, referenced));
                    continue;
                }
                var label = Find(spec.bubble, Kernel.Axis, r.apply);
                if (!referenced.Add(label.ObjectId) || Links.HasOwner(tx, label))
                    throw new ArgumentException("Axis endpoint or bubble already assigned.");
                Entity old = null;
                if (spec.text_handle != null)
                {
                    old = Find(spec.text_handle, Kernel.Text, r.apply);
                    if (!referenced.Add(old.ObjectId) || Links.HasParkingReference(tx, old))
                        throw new ArgumentException("The selected text is already in use.");
                }
                var a = side == 0 ? line.StartPoint : line.EndPoint;
                var b = side == 0 ? line.EndPoint : line.StartPoint;
                string number = Kernel.BindingText(label, a, b, old);
                Text(number, 32);
                if (r.apply)
                {
                    Kernel.SetAxis(label, a, b, null, 0, 0, ObjectId.Null, ObjectId.Null);
                    if (old != null) Kernel.ShowLabel(label, number);
                    Links.Connect(tx, line, label, side);
                    if (!Kernel.Matches(label, a, b) || Kernel.ReadLabel(label) != number)
                        throw new InvalidOperationException("Binding did not round-trip.");
                    if (old != null) old.Erase();
                }
                rows.Add(new { axis = line.Handle.ToString(), bubble = label.Handle.ToString(),
                    spec.endpoint, label = number, detached_text = spec.text_handle,
                    will_erase_text = old != null, will_replace_circle = false, applied = r.apply });
            }
            return new { success = true, applied = r.apply, bindings = rows };
        }
    }
}
