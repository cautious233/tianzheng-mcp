namespace T20Mcp
{
    using System;
    using System.Collections.Generic;
    using System.Globalization;
    using System.Linq;
    using Autodesk.AutoCAD.ApplicationServices;
    using Autodesk.AutoCAD.DatabaseServices;
    using Autodesk.AutoCAD.Geometry;
    using Autodesk.AutoCAD.Runtime;

    public sealed class AxisSpec
    {
        public string handle { get; set; }
        public double[] start { get; set; }
        public double[] end { get; set; }
        public string label { get; set; }
        public int endpoint { get; set; }
    }

    public sealed class Request
    {
        public int pid { get; set; }
        public string target { get; set; }
        public string action { get; set; }
        public string handle { get; set; }
        public string[] handles { get; set; }
        public AxisSpec[] axes { get; set; }
        public BindingSpec[] bindings { get; set; }
        public bool apply { get; set; }
        public double[][] points { get; set; }
        public double[] direction { get; set; }
        public string text { get; set; }
        public double? height { get; set; }
        public bool? corner_labels { get; set; }
        public bool? show_line { get; set; }
        public double radius { get; set; }
        public double offset { get; set; }
        public double width { get; set; }
        public double depth { get; set; }
        public double rotation_deg { get; set; }
        public double top { get; set; }
        public string[] labels { get; set; }
        public double ltscale { get; set; }
        public string[] expected { get; set; }
        public int skip { get; set; }
        public int? limit { get; set; }
        public bool include_ok { get; set; }
        public string kind { get; set; }
        public string layer { get; set; }
        public string contains { get; set; }
        public bool match_case { get; set; }
        public bool flip { get; set; }
        public VertexEdit[] edits { get; set; }
        public TextChange[] changes { get; set; }
        public OpeningSymbol[] openings { get; set; }
        public SheetSpec[] sheets { get; set; }
        public string ticket { get; set; }
        public string plot_style { get; set; }
        public string text_style { get; set; }
    }

    internal sealed partial class Bridge
    {
        readonly Database db;
        readonly Transaction tx;
        readonly BlockTableRecord space;

        Bridge(Database db, Transaction tx)
        {
            this.db = db;
            this.tx = tx;
            space = (BlockTableRecord)tx.GetObject(SymbolUtilityServices.GetBlockModelSpaceId(db), OpenMode.ForRead);
        }

        internal static object Run(Document doc, Request r)
        {
            if (r.action == "status") return Plugin.Status(doc);
            if (r.action == "list_plot_media" || r.action == "export_sheets")
                return Publish.Run(doc, r);
            var db = doc.Database;
            bool read = r.action == "axis_links" || r.action == "read_section" || r.action == "parking_links"
                || r.action == "audit_links" || r.action == "find_text"
                || r.action == "opening_info" || r.action == "list_door_styles" || r.action == "column_info"
                || (!r.apply && r.action == "edit_opening_symbols_v2")
                || (!r.apply && (r.action == "axis_bind" || r.action == "renumber_axes" ||
                    r.action == "renumber_parking_spaces" || r.action == "edit_native_text" ||
                    r.action == "edit_section" || r.action == "sync_parking"));
            if (!read && (doc.IsReadOnly || !db.TileMode))
                throw new InvalidOperationException("Open a writable model-space drawing.");
            using (var tx = db.TransactionManager.StartTransaction())
            {
                var op = new Bridge(db, tx);
                object result;
                switch (r.action)
                {
                    case "native_text": result = op.SingleText(r); break;
                    case "find_text": result = op.FindText(r, !doc.IsReadOnly && db.TileMode); break;
                    case "edit_native_text": result = op.EditText(r); break;
                    case "audit_links": result = op.AuditLinks(r); break;
                    case "opening_info": result = op.OpeningInfo(r); break;
                    case "column_create":
                    case "column_create_grid": result = op.Columns(r); break;
                    case "column_info": result = op.ColumnInfo(r); break;
                    case "list_door_styles": result = op.DoorStyles(); break;
                    case "edit_opening_symbols_v2": result = op.EditOpenings(r); break;
                    case "renumber_axes":
                    case "sync_parking":
                    case "renumber_parking_spaces": result = op.Renumber(r); break;
                    case "edit_section": result = op.EditSection(r); break;
                    case "beam_create": result = op.Beam(r); break;
                    case "parking_links":
                    case "number_parking_spaces": result = op.Parking(r); break;
                    case "axis_create":
                    case "number_axes": result = op.Number(r); break;
                    case "axis_bind": result = op.Bind(r); break;
                    case "axis_links":
                    case "sync_axes":
                    case "axis_update": result = op.Axes(r); break;
                    case "native_section":
                    case "read_section": result = op.Section(r); break;
                    default: throw new ArgumentException("Unknown operation.");
                }
                tx.Commit();
                return result;
            }
        }

        internal static double[] XY(Point3d p) { return new[] { p.X, p.Y }; }
        static Point3d Point(double[] xy)
        {
            if (xy == null || xy.Length != 2 || !(Math.Abs(xy[0]) < 1e12 && Math.Abs(xy[1]) < 1e12))
                throw new ArgumentException("Expected a finite WCS XY point.");
            return new Point3d(xy[0], xy[1], 0);
        }

        static void Text(string value, int max)
        {
            if (String.IsNullOrWhiteSpace(value) || value.Length > max || value.Any(Char.IsControl))
                throw new ArgumentException("Expected single-line text of 1 to " + max + " characters.");
        }

        ObjectId Layer(string name)
        {
            var table = (LayerTable)tx.GetObject(db.LayerTableId, OpenMode.ForRead);
            if (!table.Has(name))
            {
                tx.GetObject(db.LayerTableId, OpenMode.ForWrite);
                var added = new LayerTableRecord { Name = name };
                table.Add(added);
                tx.AddNewlyCreatedDBObject(added, true);
            }
            var entry = (LayerTableRecord)tx.GetObject(table[name], OpenMode.ForRead);
            if (entry.IsOff || entry.IsLocked || entry.IsFrozen)
                throw new InvalidOperationException("Unavailable layer: " + name);
            return entry.ObjectId;
        }

        ObjectId Style(string preferred)
        {
            var table = (TextStyleTable)tx.GetObject(db.TextStyleTableId, OpenMode.ForRead);
            foreach (string name in new[] { preferred, "_TCH_DIM", "_TCH_LABEL", "Standard" })
                if (table.Has(name)) return table[name];
            return db.Textstyle;
        }

        internal static string AxisTextStyle(Entity label)
        {
            string name = Data(label.ObjectId).Where(v => v.TypeCode == 7)
                .Select(v => v.Value as string).FirstOrDefault();
            if (String.IsNullOrWhiteSpace(name))
                throw new InvalidOperationException("Cannot read axis text style: " + label.Handle);
            return name;
        }

        ObjectId ExistingTextStyle(string name)
        {
            Text(name, 255);
            var table = (TextStyleTable)tx.GetObject(db.TextStyleTableId, OpenMode.ForRead);
            if (!table.Has(name)) throw new ArgumentException("Missing drawing text style: " + name);
            var entry = (TextStyleTableRecord)tx.GetObject(table[name], OpenMode.ForRead);
            if (entry.IsShapeFile || entry.IsDependent)
                throw new ArgumentException("Expected a local text style: " + name);
            return entry.ObjectId;
        }

        void ApplyAxisStyle(Entity label, ObjectId style)
        {
            string expected = ((TextStyleTableRecord)tx.GetObject(style, OpenMode.ForRead)).Name;
            if (String.Equals(AxisTextStyle(label), expected, StringComparison.OrdinalIgnoreCase)) return;
            var center = Kernel.Circle(label, 0);
            string number = Kernel.ReadLabel(label);
            Layer(label.Layer);
            tx.GetObject(label.ObjectId, OpenMode.ForWrite);
            Kernel.ChangeAxisStyle(label, style);
            if (!String.Equals(AxisTextStyle(label), expected, StringComparison.OrdinalIgnoreCase) ||
                Kernel.ReadLabel(label) != number || Kernel.Circle(label, 0).DistanceTo(center) > Kernel.Tol)
                throw new InvalidOperationException("Axis style did not round-trip: " + label.Handle);
        }

        Entity Find(string handle, string kind, bool write)
        {
            long n;
            ObjectId id;
            if (!long.TryParse(handle, NumberStyles.AllowHexSpecifier, CultureInfo.InvariantCulture, out n) ||
                n <= 0 || !db.TryGetObjectId(new Handle(n), out id) || id.IsErased || id.ObjectClass.Name != kind)
                throw new ArgumentException("Expected " + kind + " handle: " + handle);
            var e = (Entity)tx.GetObject(id, OpenMode.ForRead);
            if (e.OwnerId != space.ObjectId) throw new ArgumentException("Not a model-space object.");
            if (write)
            {
                Layer(e.Layer);
                tx.GetObject(id, OpenMode.ForWrite);
            }
            return e;
        }

        static Entity New(string type)
        {
            var cls = SystemObjects.ClassDictionary.At(type) as RXClass;
            if (cls == null) throw new NotSupportedException("Missing T20 class: " + type);
            return (Entity)cls.Create();
        }

        void Append(Entity e)
        {
            if (!space.IsWriteEnabled) tx.GetObject(space.ObjectId, OpenMode.ForWrite);
            space.AppendEntity(e);
            tx.AddNewlyCreatedDBObject(e, true);
        }

        Line Axis(string handle, bool write)
        {
            var line = (Line)Find(handle, "AcDbLine", write);
            if (!line.Layer.Equals("DOTE", StringComparison.OrdinalIgnoreCase))
                throw new ArgumentException("Expected DOTE axis line: " + handle);
            Links.Planar(line.StartPoint, line.EndPoint);
            return line;
        }

        object Number(Request r)
        {
            bool create = r.action == "axis_create";
            if (r.axes == null || r.axes.Length < 1 || r.axes.Length > 256 ||
                !(r.radius > 0 && r.radius <= r.offset && r.offset <= 1e7))
                throw new ArgumentException("Provide 1–256 axes and offset >= radius > 0.");
            var layer = Layer("AXIS");
            var text = Layer("AXIS_TEXT");
            var dote = Layer("DOTE");
            var defaults = new List<KeyValuePair<ObjectId, ObjectId>>();
            var types = (LinetypeTable)tx.GetObject(db.LinetypeTableId, OpenMode.ForRead);
            var layerRecord = (LayerTableRecord)tx.GetObject(dote, OpenMode.ForRead);
            bool centerLine = create && layerRecord.LinetypeObjectId == db.ContinuousLinetype && types.Has("CENTERX2");
            var handles = new List<string>();
            var labels = new List<object>();
            var centers = new List<Point3d>();
            var occupied = new List<Extents3d>();
            foreach (ObjectId id in space)
            {
                if (id.ObjectClass.Name != Kernel.Axis) continue;
                var entity = (Entity)tx.GetObject(id, OpenMode.ForRead);
                if (entity.Bounds.HasValue) occupied.Add(entity.Bounds.Value);
            }
            foreach (var spec in r.axes)
            {
                Text(spec.label, 32);
                if (spec.endpoint != 0 && spec.endpoint != 1)
                    throw new ArgumentException("Invalid axis endpoint.");
                Point3d start = Point(spec.start), end = Point(spec.end);
                Links.Planar(start, end);
                Line line;
                if (create)
                {
                    line = new Line(start, end);
                    line.SetDatabaseDefaults(db);
                    line.LayerId = dote;
                    if (centerLine)
                    {
                        line.LinetypeId = types["CENTERX2"];
                        line.LinetypeScale = r.ltscale;
                    }
                    Append(line);
                }
                else line = Axis(spec.handle, true);
                if (start.DistanceTo(line.StartPoint) > Kernel.Tol || end.DistanceTo(line.EndPoint) > Kernel.Tol)
                    throw new InvalidOperationException("Axis moved since selection. Re-read its coordinates.");
                if (Links.Partner(tx, line, spec.endpoint) != null)
                    throw new ArgumentException("Endpoint already numbered: " + line.Handle);
                Point3d a = spec.endpoint == 0 ? start : end;
                Point3d b = spec.endpoint == 0 ? end : start;
                var p = a + (a - b).GetNormal() * r.offset;
                if (centers.Any(q => p.DistanceTo(q) < 2 * r.radius - Kernel.Tol) ||
                    occupied.Any(box => box.MinPoint.X <= p.X && p.X <= box.MaxPoint.X &&
                                       box.MinPoint.Y <= p.Y && p.Y <= box.MaxPoint.Y))
                    throw new ArgumentException("Overlapping axis label center.");
                centers.Add(p);
                using (var e = New(Kernel.Axis))
                {
                    e.SetDatabaseDefaults(db);
                    e.LayerId = layer;
                    // A new document may acquire _TCH_DIM only when its first T20
                    // label is initialized. Never cache Standard before this point.
                    var opposite = Links.Partner(tx, line, 1 - spec.endpoint);
                    var style = opposite == null ? Style("_TCH_AXIS") : ExistingTextStyle(AxisTextStyle(opposite));
                    Kernel.SetAxis(e, a, b, spec.label, r.radius, r.offset, style, text);
                    Append(e);
                    if (opposite == null) defaults.Add(new KeyValuePair<ObjectId, ObjectId>(e.ObjectId, style));
                    Links.Connect(tx, line, e, spec.endpoint);
                    var actual = Kernel.Circle(e, 0);
                    if (p.DistanceTo(actual) > Kernel.Tol) throw new InvalidOperationException("Unexpected label offset.");
                    handles.Add(line.Handle.ToString());
                    labels.Add(new { axis = line.Handle.ToString(), bubble = e.Handle.ToString(),
                        label = Kernel.ReadLabel(e), center = XY(actual), endpoint = spec.endpoint == 0 ? "start" : "end" });
                }
            }
            var finalStyle = Style("_TCH_AXIS");
            foreach (var item in defaults)
                if (item.Value != finalStyle)
                    ApplyAxisStyle((Entity)tx.GetObject(item.Key, OpenMode.ForRead), finalStyle);
            return new { success = true, linked = true, entity_type = "TCH_AXIS_LABEL",
                axis_handles = handles, labels };
        }

        object SingleText(Request r)
        {
            if (r.points == null || r.points.Length != 1)
                throw new ArgumentException("Provide one text insertion point.");
            Point3d p = Point(r.points[0]);
            double h = r.height ?? 3.5;
            using (var e = New(Kernel.Text))
            {
                MakeText(e, p, r.text, h);
                return new { success = true, handle = e.Handle.ToString(), entity_type = "TCH_TEXT",
                    properties = new { Text = Kernel.TextContent(e), Height = h, point = XY(p) } };
            }
        }

        void MakeText(Entity e, Point3d p, string value, double h)
        {
            Text(value, 1024);
            if (!(h > 0 && h <= 100)) throw new ArgumentException("Invalid paper text height.");
            e.SetDatabaseDefaults(db);
            e.LayerId = Layer("PUB_TEXT");
            Kernel.SetTextEntity(e, p, value, h, Style("_TCH_DIM"));
            Append(e);
        }

        object Beam(Request r)
        {
            if (r.points == null || r.points.Length != 2 || !(r.width > 0 && r.width <= 1e6 &&
                r.depth > 0 && r.depth <= 1e6 && Math.Abs(r.top) <= 1e9))
                throw new ArgumentException("Invalid beam dimensions.");
            double bottom = r.top - r.depth;
            Vector3d z = Vector3d.ZAxis * bottom;
            Point3d a = Point(r.points[0]) + z, b = Point(r.points[1]) + z;
            if (a.DistanceTo(b) <= Kernel.Tol) throw new ArgumentException("Invalid beam endpoints.");
            using (var e = New(Kernel.Beam))
            {
                e.SetDatabaseDefaults(db);
                e.LayerId = Layer("BEAM");
                Kernel.SetBeam(e, a, b, r.width, r.depth);
                Append(e);
                return new { success = true, handle = e.Handle.ToString(), entity_type = "TCH_VERTSLAB",
                    layer = e.Layer, length = a.DistanceTo(b), r.width, r.depth, top_elevation = r.top,
                    bottom_elevation = bottom };
            }
        }

        object Axes(Request r)
        {
            bool edit = r.action == "axis_update";
            bool restyle = r.action == "sync_axes" && r.text_style != null;
            var style = restyle ? ExistingTextStyle(r.text_style) : ObjectId.Null;
            string[] handles = edit ? new[] { r.handle } : r.handles;
            if (handles == null || handles.Length < 1 || handles.Length > 256)
                throw new ArgumentException("Provide 1–256 model-space axis handles.");
            var rows = new List<object>();
            foreach (string handle in handles)
            {
                var line = Axis(handle, edit || restyle);
                if (restyle)
                {
                    int count = 0;
                    for (int side = 0; side < 2; side++)
                    {
                        var label = Links.Partner(tx, line, side);
                        if (label != null) { ApplyAxisStyle(label, style); count++; }
                        else if (Links.HasEnd(tx, line, side))
                            throw new InvalidOperationException("Broken axis link: " + handle);
                    }
                    if (count == 0) throw new ArgumentException("No linked axis label: " + handle);
                }
                if (edit && r.points == null && r.text == null)
                    throw new ArgumentException("Supply new endpoints or a new axis label.");
                if (edit && r.text != null)
                {
                    Text(r.text, 32);
                    int count = 0;
                    for (int side = 0; side < 2; side++)
                    {
                        var label = Links.Partner(tx, line, side);
                        if (label == null) continue;
                        tx.GetObject(label.ObjectId, OpenMode.ForWrite);
                        Kernel.Rename(label, r.text);
                        count++;
                    }
                    if (count == 0) throw new ArgumentException("No linked label to rename.");
                }
                if (edit && r.points != null)
                {
                    if (r.points.Length != 2)
                        throw new ArgumentException("Provide both endpoints.");
                    Point3d a = Point(r.points[0]), b = Point(r.points[1]);
                    Links.Planar(a, b);
                    line.StartPoint = a;
                    line.EndPoint = b;
                }
                if (r.action != "axis_links") Links.Sync(tx, line, false);
                rows.Add(Links.Inspect(tx, line));
            }
            return new { success = true, axes = rows };
        }

        static double Normal(Point3d a, Point3d b, double side)
        {
            return (Math.Atan2(b.Y - a.Y, b.X - a.X) + Math.Sign(side) * Math.PI / 2 + Math.PI * 2) % (Math.PI * 2);
        }

        object Section(Request r)
        {
            bool read = r.action == "read_section";
            bool create = !read && r.handle == null;
            using (var e = create ? New(Kernel.Section) : Find(r.handle, Kernel.Section, !read))
            {
                if (!read)
                {
                    Text(r.text, 64);
                    // V9 accepts 256 vertices in memory but reopens that DWG with zero.
                    if (r.points == null || r.points.Length < 2 || r.points.Length > 255)
                        throw new ArgumentException("Expected 2–255 ordered section points, including both ends.");
                    var path = r.points.Select(Point).ToArray();
                    int n = path.Length;
                    for (int i = 1; i < n; i++)
                        if (path[i].DistanceTo(path[i - 1]) <= Kernel.Tol)
                            throw new ArgumentException("Coincident consecutive section vertices.");
                    var view = Point(r.direction) - path[0];
                    double side = (path[1] - path[0]).GetNormal().CrossProduct(view).Z;
                    if (Math.Abs(side) <= Kernel.Tol) throw new ArgumentException("Direction lies on first section line.");
                    if (r.height.HasValue && !(r.height.Value > 0 && r.height.Value <= 100))
                        throw new ArgumentException("Paper height must be in (0,100].");
                    if (create)
                    {
                        e.SetDatabaseDefaults(db);
                        e.LayerId = Layer("DIM_SYMB");
                    }
                    Kernel.SetSection(e, path, Normal(path[0], path[1], side), Normal(path[n-2], path[n-1], side),
                        r.text, create ? (r.height ?? 5.0) : r.height,
                        create ? (r.show_line ?? n > 2) : r.show_line, r.corner_labels,
                        create ? Style("_TCH_LABEL") : ObjectId.Null, e.LayerId);
                    if (create) Append(e);
                }
                var points = Kernel.SectionPath(e).Select(XY).ToArray();
                return new { success = true, handle = e.Handle.ToString(), entity_type = "TCH_SYMB_SECTION",
                    properties = new { Text = Kernel.ReadSectionText(e), points, angles = Kernel.Angles(e),
                        show_line = Kernel.SectionShown(e), mode = read ? "read" : create ? "native" : "edit" } };
            }
        }
    }
}
