namespace T20Mcp
{
    using System;
    using System.Collections.Generic;
    using System.Linq;
    using Autodesk.AutoCAD.DatabaseServices;
    using Autodesk.AutoCAD.Geometry;

    internal static partial class Links
    {
        static bool Has(Transaction tx, Entity e, string key)
        {
            if (e.ExtensionDictionary.IsNull) return false;
            var dict = tx.GetObject(e.ExtensionDictionary, OpenMode.ForRead) as DBDictionary;
            return dict != null && dict.Contains(key);
        }
        internal static bool IsParkingText(Transaction tx, Entity e) { return Has(tx, e, Bay); }
        internal static bool HasEnd(Transaction tx, Line l, int side) { return Has(tx, l, Key(side)); }
        internal static bool HasNumber(Transaction tx, Polyline p) { return Has(tx, p, Number); }

        internal static bool IsOrphan(Transaction tx, Entity e, bool axis)
        {
            var key = axis ? Back : Bay;
            if (!Has(tx, e, key)) return false;
            var id = Read(tx, e, key);
            if (id.IsNull || id.IsErased) return true;
            if (axis)
            {
                var line = tx.GetObject(id, OpenMode.ForRead) as Line;
                if (line == null || line.OwnerId != e.OwnerId) return true;
                return Read(tx, line, Start) != e.ObjectId && Read(tx, line, End) != e.ObjectId;
            }
            var poly = tx.GetObject(id, OpenMode.ForRead) as Polyline;
            return poly == null || poly.OwnerId != e.OwnerId || Read(tx, poly, Number) != e.ObjectId;
        }
    }

    internal sealed partial class Bridge
    {
        sealed class Page
        {
            readonly int skip, limit;
            internal int matched;
            internal List<object> items = new List<object>();
            internal Page(Request r, int max)
            {
                skip = r.skip;
                limit = r.limit ?? 50;
                if (skip < 0 || limit <= 0 || limit > max) throw new ArgumentException("Invalid page bounds.");
            }
            internal bool Take() { return matched++ >= skip && items.Count < limit; }
            internal int? Next { get { return matched - skip > items.Count ? (int?)(skip + items.Count) : null; } }
        }

        object FindText(Request r, bool writable)
        {
            var page = new Page(r, 100);
            if (r.points != null && (r.points.Length != 2 ||
                Point(r.points[0]).X == Point(r.points[1]).X || Point(r.points[0]).Y == Point(r.points[1]).Y))
                throw new ArgumentException("Expected two opposite corners of a nonempty window.");
            var mode = r.match_case ? StringComparison.Ordinal : StringComparison.OrdinalIgnoreCase;
            foreach (ObjectId id in space)
            {
                string type = id.ObjectClass.Name;
                if (type != Kernel.Text && type != "AcDbText" && type != "AcDbMText") continue;
                var e = (Entity)tx.GetObject(id, OpenMode.ForRead);
                if (r.layer != null && !e.Layer.Equals(r.layer, StringComparison.OrdinalIgnoreCase)) continue;
                string text;
                Point3d p;
                double? height = null;
                bool native = type == Kernel.Text;
                if (native)
                {
                    text = Kernel.TextContent(e);
                    p = Kernel.TextPoint(e);
                    height = Kernel.PaperHeight(e);
                }
                else if (e is DBText)
                {
                    text = ((DBText)e).TextString;
                    p = ((DBText)e).Position;
                }
                else
                {
                    text = ((MText)e).Text;
                    p = ((MText)e).Location;
                }
                if (text == null || (r.contains != null && text.IndexOf(r.contains, mode) < 0)) continue;
                if (r.points != null)
                {
                    var a = Point(r.points[0]);
                    var b = Point(r.points[1]);
                    if (p.X < Math.Min(a.X,b.X) || p.X > Math.Max(a.X,b.X) ||
                        p.Y < Math.Min(a.Y,b.Y) || p.Y > Math.Max(a.Y,b.Y)) continue;
                }
                if (!page.Take()) continue;
                bool parking = native && Links.IsParkingText(tx, e);
                bool truncated = text.Length > 1024;
                int cut = truncated && char.IsHighSurrogate(text[1023]) ? 1023 : 1024;
                var layer = (LayerTableRecord)tx.GetObject(e.LayerId, OpenMode.ForRead);
                page.items.Add(new { handle = e.Handle.ToString(), type, layer = e.Layer, point = XY(p),
                    height, text = truncated ? text.Substring(0, cut) : text, truncated, parking,
                    editable = writable && native && !parking && !truncated && !String.IsNullOrWhiteSpace(text)
                        && !text.Any(Char.IsControl) && !layer.IsOff && !layer.IsLocked && !layer.IsFrozen });
            }
            return new { success = true, page.matched, page.items, next_skip = page.Next };
        }

        object AuditLinks(Request r)
        {
            var page = new Page(r, 256);
            var totals = new Dictionary<string, int>();
            var states = new Dictionary<string, int>();
            var kinds = new[] { "axes", "parking", "all" };
            if (r.kind != null && !kinds.Contains(r.kind)) throw new ArgumentException("Unknown audit type.");
            int issues = 0;
            foreach (ObjectId id in space)
            {
                string type = id.ObjectClass.Name;
                bool axis = type == "AcDbLine" || type == Kernel.Axis;
                if (!axis && type != "AcDbPolyline" && type != Kernel.Text) continue;
                if ((r.kind == "axes" && !axis) || (r.kind == "parking" && axis)) continue;
                var e = (Entity)tx.GetObject(id, OpenMode.ForRead);
                var line = e as Line;
                var bay = e as Polyline;
                string state = "ok", kind = axis ? "axis" : "parking";
                var numbers = new List<string>();
                try
                {
                    if (line != null)
                    {
                        bool dote = line.Layer.Equals("DOTE", StringComparison.OrdinalIgnoreCase);
                        if (!dote && !Links.HasEnd(tx,line,0) && !Links.HasEnd(tx,line,1)) continue;
                        Links.Planar(line.StartPoint, line.EndPoint);
                        string firstStyle = null;
                        bool mixedStyle = false;
                        for (int side = 0; side < 2; side++)
                        {
                            var label = Links.Partner(tx, line, side);
                            if (label == null)
                            {
                                if (Links.HasEnd(tx,line,side)) state = "broken";
                                continue;
                            }
                            numbers.Add(Kernel.ReadLabel(label));
                            string style = AxisTextStyle(label);
                            if (firstStyle == null) firstStyle = style;
                            else mixedStyle = !String.Equals(firstStyle, style, StringComparison.OrdinalIgnoreCase);
                            var a = side == 0 ? line.StartPoint : line.EndPoint;
                            var b = side == 0 ? line.EndPoint : line.StartPoint;
                            if (state == "ok" && !Kernel.Matches(label,a,b)) state = "misaligned";
                        }
                        if (state == "ok" && numbers.Count == 0) state = "unlinked";
                        if (state == "ok" && numbers.Distinct().Count() > 1) state = "different_ends";
                        if (state == "ok" && mixedStyle) state = "different_styles";
                        if (!dote) state = "wrong_layer";
                    }
                    else if (bay != null)
                    {
                        if (!bay.Layer.StartsWith("PKNG", StringComparison.OrdinalIgnoreCase)
                            && !Links.HasNumber(tx, bay)) continue;
                        var center = Links.BayCenter(bay);
                        var num = Links.NumberOf(tx, bay);
                        if (num == null) state = Links.HasNumber(tx, bay) ? "broken" : "unlinked";
                        else
                        {
                            numbers.Add(Kernel.TextContent(num));
                            if (center.DistanceTo(Links.CenterOf(num)) > 0.05) state = "misaligned";
                        }
                    }
                    else
                    {
                        if (!Links.IsOrphan(tx, e, axis)) continue;
                        kind += "_label";
                        state = "orphan";
                    }
                }
                catch (ArgumentException) { state = "unsupported"; }
                catch (InvalidOperationException) { state = "unreadable"; }
                catch (Autodesk.AutoCAD.Runtime.Exception) { state = "unreadable"; }
                totals[kind] = totals.ContainsKey(kind) ? totals[kind] + 1 : 1;
                states[state] = states.ContainsKey(state) ? states[state] + 1 : 1;
                if (state != "ok") issues++;
                else if (!r.include_ok) continue;
                if (page.Take())
                    page.items.Add(new { handle = e.Handle.ToString(), kind, state, numbers });
            }
            return new { success = true, issues, totals, states, page.matched, page.items, next_skip = page.Next };
        }
    }
}
