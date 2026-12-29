// Only read ADS data. Keep the T20 object, its host and the shared symbol
// definitions intact. SwapReferences acts on the chosen opening alone.
namespace T20Mcp
{
    using System;
    using System.Collections.Generic;
    using System.IO;
    using System.Linq;
    using System.Reflection;
    using System.Runtime.InteropServices;
    using System.Security.Cryptography;
    using System.Text;
    using Autodesk.AutoCAD.DatabaseServices;
    using Autodesk.AutoCAD.Geometry;

    public sealed class OpeningSymbol
    {
        public string handle { get; set; }
        public string mark { get; set; }
        public bool? mark_visible { get; set; }
        public double? mark_height { get; set; }
        public string door_style { get; set; }
        public string door_model { get; set; }
        public string mirror { get; set; }
        public string expected_mark { get; set; }
        public string expected_symbol { get; set; }
        public string expected_model_symbol { get; set; }
        public int? expected_flags { get; set; }
        public double? expected_angle_deg { get; set; }
    }

    internal static partial class DoorLibrary
    {
        internal const string Prefix = "$DorLib2D$";
        // Directory and names are fixed. No paths, DLLs or raw library entries from a client.
        const string Known = "B0432324BC26E004AE8A1B81DE3DD3377C755630E7159A391648B73F3C20FC9D";
        internal static readonly Dictionary<string, string> Symbols = new Dictionary<string, string> {
            {"single","00000001"}, {"double","00000002"},
            {"single_60","00000228"}, {"double_60","00000231"},
            {"single_half","00000114"}, {"double_half","00000116"},
            {"rolling_center","00000037"}
        };

        [DllImport("tch_kernal.arx", EntryPoint="?LoadDwbBlock@TchExport@@YAHPEB_W0PEA_WPEAVAcDbDatabase@@@Z",
            ExactSpelling=true, CharSet=CharSet.Unicode)]
        static extern int Load(string library, string item, [Out] StringBuilder actual, IntPtr database);

        internal static readonly Dictionary<string, string> Shapes = new Dictionary<string, string> {
            {"single", "8BB69A6C6250CE0FA3050041E9811AEA780EA060962963417C8FCA1E48BE80E6"},
            {"double", "F34C300E9D989FFEA4C27DDF801F5C25DE6A1AA4C875785D70019C95EFD81216"},
            {"single_60", "32437140BAA1386F70585B48890A25549BA1F5B5AD629F2B1AE3C9EEA00CEB14"},
            {"double_60", "314E7E4C608CF2EA9AE357B8AD904FE5AFD08375BA71A7DC6920ADC1767E333D"},
            {"single_half", "A3D772F37C3A1DC9C632EA236104DFA1668F095BC560C3F884FA3F4E16C06BC3"},
            {"double_half", "4718A15B0085EA9B5A6378331F3DEAA1619D724461E0EF6B6EE26B1A3D276F44"},
            {"rolling_center", "7D7BF88AB2A462FADF56E0157B03AC873B00CE911288C60697D9E8E3B7FFA288"}
        };

        // Validate the definition in this drawing too. A project may redefine a
        // standard-looking name without changing the installed library file.
        static string PointKey(Point3d p)
        {
            return String.Join(",", new[] {p.X, p.Y, p.Z}.Select(x =>
                Math.Round(x * 1000000).ToString("0", System.Globalization.CultureInfo.InvariantCulture)));
        }

        internal static string Shape(Transaction tx, BlockTableRecord definition)
        {
            if (definition.IsFromExternalReference || definition.IsLayout || definition.IsAnonymous) return null;
            var parts = new List<string>();
            foreach (ObjectId id in definition)
            {
                if (parts.Count >= 10) return null;
                var obj = tx.GetObject(id, OpenMode.ForRead);
                var line = obj as Line;
                var arc = obj as Arc;
                var point = obj as DBPoint;
                string value;
                if (line != null) value = "L" + PointKey(line.StartPoint) + "/" + PointKey(line.EndPoint);
                else if (arc != null) value = "A" + PointKey(arc.Center) + "/" + PointKey(arc.StartPoint)
                    + "/" + PointKey(arc.GetPointAtParameter((arc.StartParam + arc.EndParam) / 2)) + "/" + PointKey(arc.EndPoint);
                else if (point != null) value = "P" + PointKey(point.Position);
                else return null;
                parts.Add(value + (((Entity)obj).Visible ? "+" : "-"));
            }
            if (parts.Count == 0) return null;
            parts.Sort(StringComparer.Ordinal);
            var raw = Encoding.ASCII.GetBytes(PointKey(definition.Origin) + "|" + String.Join("|", parts));
            using (var sha = SHA256.Create())
                return BitConverter.ToString(sha.ComputeHash(raw)).Replace("-", "");
        }

        internal static string PathIfKnown()
        {
            return VerifiedPath("DorLib2D.DWB", Known);
        }

        static string VerifiedPath(string file, string digest)
        {
            Kernel.RequireHost();
            var path = Path.Combine(Kernel.InstallRoot, "Dwb", file);
            if (!File.Exists(path) || path.Length > 240) return null;
            using (var f = File.OpenRead(path))
            using (var sha = SHA256.Create())
                return BitConverter.ToString(sha.ComputeHash(f)).Replace("-", "") == digest ? path : null;
        }

        internal static string Style(string symbol)
        {
            return Symbols.FirstOrDefault(x => String.Equals(Prefix + x.Value, symbol,
                StringComparison.OrdinalIgnoreCase)).Key;
        }

        internal static string Symbol(string style)
        {
            string item;
            if (!Symbols.TryGetValue(style, out item)) throw new ArgumentException("Unknown door style.");
            return Prefix + item;
        }

        internal static void Ensure(Database db, string style, string library)
        {
            if (library == null) throw new NotSupportedException("Unverified T20 2D door library.");
            var got = new StringBuilder(1024);
            string wanted = Symbol(style);
            if (Load(library, Symbols[style], got, db.UnmanagedObject) != 5100 ||
                !String.Equals(got.ToString(), wanted, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("Could not load " + wanted + " from the installed T20 library.");
        }
    }

    internal sealed partial class Bridge
    {
        [StructLayout(LayoutKind.Sequential)]
        struct AdsName { public long one, two; }

        [DllImport("acdb24.dll", EntryPoint="?acdbGetAdsName@@YA?AW4ErrorStatus@Acad@@AEAY01_JVAcDbObjectId@@@Z", ExactSpelling=true)]
        static extern int Ads(out AdsName name, IntPtr id);

        [DllImport("accore.dll", EntryPoint="?acdbEntGet@@YAPEAUresbuf@@QEB_J@Z", ExactSpelling=true)]
        static extern IntPtr ReadData(ref AdsName name);

        static TypedValue[] Data(ObjectId id)
        {
            AdsName n;
            if (Ads(out n, id.OldIdPtr) != 0) throw new InvalidOperationException("Cannot resolve the native entity.");
            IntPtr p = ReadData(ref n);
            if (p == IntPtr.Zero) throw new InvalidOperationException("No native entity data.");
            using (var rb = ResultBuffer.Create(p, true)) return rb.AsArray();
        }

        static ObjectId[] Connections(TypedValue[] record)
        {
            return record.Where(t => t.TypeCode == 330 && t.Value is ObjectId)
                .Select(t => (ObjectId)t.Value).Where(id => !id.IsNull && id.IsValid && !id.IsErased).ToArray();
        }

        static double Degrees(double a)
        {
            double angle = (a * 180.0 / Math.PI % 360 + 360) % 360;
            return angle >= 359.99999999 ? 0 : angle;
        }

        static bool SameAngle(double a, double b)
        {
            return Math.Abs(Math.IEEERemainder(a - b, 360)) < 1e-6;
        }

        sealed class OpeningState
        {
            internal readonly string mark, symbol, model;
            internal readonly Point3d center;
            internal readonly int flags, kind;
            internal readonly bool visible;
            internal readonly double angle, height, width, textHeight;
            internal readonly ObjectId[] links;

            internal OpeningState(Entity e)
            {
                var data = Data(e.ObjectId);
                Func<int, object> read = code => data.First(v => v.TypeCode == code).Value;
                mark = (string)read(302);
                symbol = (string)read(1);
                model = (string)read(2);
                center = (Point3d)read(10);
                angle = (double)read(50);
                flags = Convert.ToInt32(read(70));
                kind = Convert.ToInt32(read(71));
                width = (double)read(40);
                height = (double)read(41);
                visible = (Convert.ToInt32(read(90)) & 1) == 0;
                textHeight = (double)read(140);
                links = Connections(data);
            }

            internal object Info()
            {
                var m = kind == 0 ? DoorLibrary.Identify(model) : null;
                return new { mark, mark_visible = visible, mark_height = textHeight,
                    plan_symbol = symbol, door_style = kind == 0 ? DoorLibrary.Style(symbol) : null,
                    model_symbol = model, door_model = m == null ? null : m.family,
                    flags, angle_deg = Degrees(angle) };
            }

            internal bool SameHost(OpeningState after)
            {
                return after.kind == kind &&
                    after.center.DistanceTo(center) <= Kernel.Tol &&
                    Math.Abs(width - after.width) <= Kernel.Tol && Math.Abs(height - after.height) <= Kernel.Tol &&
                    after.links.OrderBy(v => v.Handle.Value).SequenceEqual(links.OrderBy(v => v.Handle.Value));
            }
        }

        readonly Dictionary<ObjectId, string> shapeCache = new Dictionary<ObjectId, string>();

        bool? VerifiedDoor(string symbol)
        {
            string style = DoorLibrary.Style(symbol);
            if (style == null) return null;
            var table = (BlockTable)tx.GetObject(db.BlockTableId, OpenMode.ForRead);
            if (!table.Has(symbol)) return null;
            ObjectId id = table[symbol];
            string shape;
            if (!shapeCache.TryGetValue(id, out shape))
            {
                shape = DoorLibrary.Shape(tx, (BlockTableRecord)tx.GetObject(id, OpenMode.ForRead));
                shapeCache.Add(id, shape);
            }
            return shape == DoorLibrary.Shapes[style];
        }

        object DoorStyles()
        {
            var table = (BlockTable)tx.GetObject(db.BlockTableId, OpenMode.ForRead);
            return new { success = true, library_verified = DoorLibrary.PathIfKnown() != null,
                model_library_verified = DoorLibrary.ModelPath() != null,
                models = DoorLibrary.Models.Where(m => m.number != null).Select(m => new {
                    door_model = m.family, m.leaves, model_symbol = m.symbol, in_drawing = table.Has(m.symbol),
                    definition_matches = VerifiedModel(m) }).ToArray(),
                styles = DoorLibrary.Symbols.Select(s => new { door_style = s.Key, plan_symbol = DoorLibrary.Prefix + s.Value,
                    leaves = DoorLibrary.Leaves(s.Key), default_model_symbol = DoorLibrary.Choose(s.Key, "auto", null).symbol,
                    in_drawing = table.Has(DoorLibrary.Prefix + s.Value),
                    definition_matches = VerifiedDoor(DoorLibrary.Prefix + s.Value) }).ToArray() };
        }

        object OpeningInfo(Request r)
        {
            if (r.handles == null || r.handles.Length < 1 || r.handles.Length > 256)
                throw new ArgumentException("Supply 1–256 opening handles.");
            var results = new List<object>();
            foreach (string handle in r.handles)
            {
                var e = Find(handle, "TDbOpening", false);
                try
                {
                    var s = new OpeningState(e);
                    results.Add(new { handle = e.Handle.ToString(), properties = s.Info(), kind = s.kind,
                        definition_matches = VerifiedDoor(s.symbol), model_check = ReadModel(e, s),
                        width = s.width, height = s.height, point = XY(s.center) });
                }
                catch (System.Exception)
                {
                    // Nonstandard records must not be silently counted as ordinary doors.
                    results.Add(new { handle = e.Handle.ToString(), unreadable = true });
                }
            }
            return new { success = true, items = results };
        }

        ObjectId CheckWall(Entity e, OpeningState s)
        {
            var refs = s.links.Where(id => id.ObjectClass.Name == "TDbWall").ToArray();
            if (refs.Length != 1 || !Connections(Data(refs[0])).Contains(e.ObjectId))
                throw new InvalidOperationException("A reciprocal host wall is required.");
            var wall = (Entity)tx.GetObject(refs[0], OpenMode.ForRead);
            if (wall.OwnerId != space.ObjectId) throw new InvalidOperationException("Wrong host space.");
            Layer(wall.Layer);
            Layer(e.Layer);
            return wall.ObjectId;
        }

        static void PutMark(Entity e, string key, object value)
        {
            var obj = e.AcadObject;
            obj.GetType().InvokeMember(key, BindingFlags.SetProperty, null, obj, new[] {value});
        }

        void LinkDoor(Entity e, string old, string target, string style, string library)
        {
            var table = (BlockTable)tx.GetObject(db.BlockTableId, OpenMode.ForRead);
            if (!old.StartsWith(DoorLibrary.Prefix, StringComparison.OrdinalIgnoreCase) || !table.Has(old))
                throw new InvalidOperationException("Only installed-library 2D door references can be exchanged.");
            if (!table.Has(target)) DoorLibrary.Ensure(db, style, library);
            if (!table.Has(target)) throw new InvalidOperationException("Missing T20 door definition.");
            if (VerifiedDoor(target) != true)
                throw new InvalidOperationException("T20 door definition differs from the verified library.");
            SwapOne(e, table[old], table[target]);
        }

        static void ReflectDoor(Entity e, OpeningState s, bool across)
        {
            var v = new Vector3d(Math.Cos(s.angle), Math.Sin(s.angle), 0);
            using (var plane = new Plane(s.center, across ? v : Vector3d.ZAxis.CrossProduct(v)))
                e.TransformBy(Matrix3d.Mirroring(plane));
        }

        object EditOpenings(Request r)
        {
            if (r.openings == null || r.openings.Length < 1 || r.openings.Length > 80)
                throw new ArgumentException("Supply 1–80 opening symbol changes.");
            var seen = new HashSet<ObjectId>();
            var rows = new List<object>();
            string library = r.openings.Any(x => x != null && x.door_style != null) ? DoorLibrary.PathIfKnown() : null;
            string models = r.openings.Any(x => x != null && x.door_model != "keep" &&
                (x.door_style != null || x.door_model != null)) ? DoorLibrary.ModelPath() : null;
            var table = (BlockTable)tx.GetObject(db.BlockTableId, OpenMode.ForRead);
            foreach (var edit in r.openings)
            {
                if (edit == null || (edit.door_style == null && (edit.door_model == null || edit.door_model == "keep") &&
                                     edit.mirror == null && edit.mark == null &&
                                     edit.mark_height == null && edit.mark_visible == null))
                    throw new ArgumentException("Specify an opening edit.");
                var e = Find(edit.handle, "TDbOpening", false);
                if (!seen.Add(e.ObjectId)) throw new ArgumentException("Duplicate opening handle.");
                var s = new OpeningState(e);
                var wall = CheckWall(e, s);
                if ((s.kind != 0 && s.kind != 1) || (s.kind != 0 &&
                    (edit.door_style != null || edit.door_model != null || edit.mirror != null)))
                    throw new ArgumentException("Door style and reflection apply only to ordinary doors.");
                if ((edit.expected_mark != null && edit.expected_mark != s.mark) ||
                    (edit.expected_symbol != null && edit.expected_symbol != s.symbol) ||
                    (edit.expected_model_symbol != null && edit.expected_model_symbol != s.model) ||
                    (edit.expected_flags.HasValue && edit.expected_flags.Value != s.flags) ||
                    (edit.expected_angle_deg.HasValue && !SameAngle(edit.expected_angle_deg.Value, Degrees(s.angle))))
                    throw new InvalidOperationException("Opening changed since selection: " + edit.handle);
                string mark = edit.mark ?? s.mark;
                if (edit.mark != null && mark.Length > 0) Text(mark, 64);
                double size = edit.mark_height ?? s.textHeight;
                if (!(size > 0 && size <= 100)) throw new ArgumentException("Invalid opening mark height.");
                bool visible = edit.mark_visible ?? s.visible;
                string symbol = edit.door_style == null ? s.symbol : DoorLibrary.Symbol(edit.door_style);
                bool change = !String.Equals(symbol, s.symbol, StringComparison.OrdinalIgnoreCase);
                if (edit.door_style != null && VerifiedDoor(symbol) == false)
                    throw new InvalidOperationException("An existing door definition has been customized. No overwrite.");
                if (change && (!s.symbol.StartsWith(DoorLibrary.Prefix, StringComparison.OrdinalIgnoreCase) ||
                               !table.Has(s.symbol) || library == null))
                    throw new InvalidOperationException("Expected a verified door library and an existing 2D library reference.");
                bool sync = edit.door_model != "keep" && (edit.door_style != null || edit.door_model != null);
                var model = s.kind == 0 ? DoorLibrary.Identify(s.model) : null;
                string modelName = s.model;
                if (sync)
                {
                    if (VerifiedModel(model) != true)
                        throw new InvalidOperationException("Custom or unverified 3D source. Preserve with door_model=keep.");
                    if (!change && VerifiedDoor(symbol) != true)
                        throw new InvalidOperationException("Cannot infer 3D from an unverified 2D definition.");
                    model = DoorLibrary.Choose(DoorLibrary.Style(symbol), edit.door_model, model);
                    modelName = model.symbol;
                    if (models == null || VerifiedModel(model) == false)
                        throw new InvalidOperationException("Missing or unverified 3D library or modified target definition.");
                }
                bool changeModel = !String.Equals(s.model, modelName, StringComparison.OrdinalIgnoreCase);
                if (edit.mirror != null && edit.mirror != "wall" && edit.mirror != "normal" && edit.mirror != "both")
                    throw new ArgumentException("Expected wall, normal or both.");
                bool along = edit.mirror == "wall" || edit.mirror == "both";
                bool across = edit.mirror == "normal" || edit.mirror == "both";
                double deg = Degrees(s.angle + (across ? Math.PI : 0));
                int flags = (along != across) ? s.flags ^ 3 : s.flags;
                bool reuse = change && table.Has(symbol);
                bool reuseModel = changeModel && table.Has(modelName);
                ModelState modelCheck = null;
                if (r.apply)
                {
                    tx.GetObject(e.ObjectId, OpenMode.ForWrite);
                    if (change) LinkDoor(e, s.symbol, symbol, edit.door_style, library);
                    if (changeModel) LinkModel(e, s.model, model, models);
                    if (along) ReflectDoor(e, s, false);
                    if (across) ReflectDoor(e, s, true);
                    if (edit.mark != null) PutMark(e, "Label", mark);
                    if (edit.mark_height.HasValue) PutMark(e, "TextHeight", size);
                    if (edit.mark_visible.HasValue) PutMark(e, "HideLabel", visible ? "否" : "是");
                    e.RecordGraphicsModified(true);
                    var after = new OpeningState(e);
                    if (!s.SameHost(after) || CheckWall(e, after) != wall || after.mark != mark ||
                        after.visible != visible || Math.Abs(after.textHeight - size) > Kernel.Tol ||
                        !String.Equals(after.symbol, symbol, StringComparison.OrdinalIgnoreCase) ||
                        !String.Equals(after.model, modelName, StringComparison.OrdinalIgnoreCase) ||
                        after.flags != flags || !SameAngle(Degrees(after.angle), deg))
                        throw new InvalidOperationException("Opening failed readback: " + edit.handle);
                    if (sync)
                    {
                        modelCheck = ReadModel(e, after);
                        if (modelCheck.model_matches_plan != true || modelCheck.model_fits_opening != true)
                            throw new InvalidOperationException("Door model failed plan or fitted-size check: " + edit.handle);
                    }
                }
                rows.Add(new { handle = e.Handle.ToString(), wall_handle = wall.Handle.ToString(), before = s.Info(),
                    after = new { mark, mark_visible = visible, mark_height = size, plan_symbol = symbol,
                        model_symbol = modelName, door_model = model == null ? null : model.family,
                        door_style = s.kind == 0 ? DoorLibrary.Style(symbol) : null, angle_deg = deg, flags },
                    reused_drawing_definition = reuse, reused_model_definition = reuseModel,
                    sync_model = sync, model_changed = changeModel, model_check = modelCheck });
            }
            return new { success = true, applied = r.apply, count = rows.Count, rows };
        }
    }
}
