namespace T20Mcp
{
    using System;
    using System.Collections.Generic;
    using Autodesk.AutoCAD.ApplicationServices;
    using Autodesk.AutoCAD.DatabaseServices;
    using Autodesk.AutoCAD.Geometry;

    // Reciprocal soft pointers are translated by COPY/WBLOCK. A one-sided copy
    // cannot take ownership of, move or erase the original's partner.
    internal static partial class Links
    {
        const string Start = "T20MCP_START_V1", End = "T20MCP_END_V1", Back = "T20MCP_LINE_V1";
        static string Key(int side) { return side == 0 ? Start : End; }

        static ObjectId Read(Transaction tx, DBObject owner, string key)
        {
            if (owner.ExtensionDictionary.IsNull) return ObjectId.Null;
            var dict = tx.GetObject(owner.ExtensionDictionary, OpenMode.ForRead, true) as DBDictionary;
            if (dict == null || !dict.Contains(key)) return ObjectId.Null;
            var rec = tx.GetObject(dict.GetAt(key), OpenMode.ForRead, true) as Xrecord;
            if (rec == null) return ObjectId.Null;
            using (var data = rec.Data)
            {
                if (data == null) return ObjectId.Null;
                var v = data.AsArray();
                if (v.Length != 1 || v[0].TypeCode != (int)DxfCode.SoftPointerId ||
                    !(v[0].Value is ObjectId)) return ObjectId.Null;
                var id = (ObjectId)v[0].Value;
                return !id.IsNull && id.IsValid && id.Database == owner.Database ? id : ObjectId.Null;
            }
        }

        static void Write(Transaction tx, DBObject owner, string key, ObjectId other)
        {
            if (owner.ExtensionDictionary.IsNull) owner.CreateExtensionDictionary();
            var dict = (DBDictionary)tx.GetObject(owner.ExtensionDictionary, OpenMode.ForWrite);
            Xrecord rec;
            if (dict.Contains(key))
                rec = (Xrecord)tx.GetObject(dict.GetAt(key), OpenMode.ForWrite);
            else
            {
                rec = new Xrecord();
                dict.SetAt(key, rec);
                tx.AddNewlyCreatedDBObject(rec, true);
            }
            rec.XlateReferences = true;
            using (var data = new ResultBuffer(new TypedValue((int)DxfCode.SoftPointerId, other)))
                rec.Data = data;
        }

        internal static void Connect(Transaction tx, Line line, Entity label, int side)
        {
            Write(tx, line, Key(side), label.ObjectId);
            Write(tx, label, Back, line.ObjectId);
            if (Partner(tx, line, side) == null) throw new InvalidOperationException("Link did not persist.");
        }

        internal static Entity Partner(Transaction tx, Line line, int side)
        {
            ObjectId id = Read(tx, line, Key(side));
            if (id.IsNull || id.IsErased || id.ObjectClass.Name != Kernel.Axis) return null;
            var label = tx.GetObject(id, OpenMode.ForRead) as Entity;
            if (label == null || label.OwnerId != line.OwnerId || Read(tx, label, Back) != line.ObjectId)
                return null;
            return label;
        }

        internal static void Planar(Point3d a, Point3d b)
        {
            if (Math.Abs(a.Z) > 1e-7 || Math.Abs(b.Z) > 1e-7 || !(a.DistanceTo(b) > Kernel.Tol))
                throw new ArgumentException("Expected a non-zero axis at WCS Z=0.");
        }

        internal static bool Sync(Transaction tx, Line line, bool erase)
        {
            bool changed = false;
            for (int side = 0; side < 2; side++)
            {
                var e = Partner(tx, line, side);
                if (e == null) continue;
                Kernel.ReadLabel(e);
                if (erase)
                {
                    if (!e.IsWriteEnabled) e.UpgradeOpen();
                    e.Erase();
                    changed = true;
                    continue;
                }
                var a = side == 0 ? line.StartPoint : line.EndPoint;
                var b = side == 0 ? line.EndPoint : line.StartPoint;
                Planar(a, b);
                if (Kernel.Matches(e, a, b)) continue;
                if (!e.IsWriteEnabled) e.UpgradeOpen();
                Kernel.SetAxis(e, a, b, null, 0, 0, ObjectId.Null, ObjectId.Null);
                changed = true;
            }
            return changed;
        }

        internal static object Inspect(Transaction tx, Line line)
        {
            var labels = new List<object>();
            bool ok = true;
            for (int side = 0; side < 2; side++)
            {
                var e = Partner(tx, line, side);
                if (e == null) continue;
                var a = side == 0 ? line.StartPoint : line.EndPoint;
                var b = side == 0 ? line.EndPoint : line.StartPoint;
                Planar(a, b);
                bool aligned = Kernel.Matches(e, a, b);
                ok &= aligned;
                labels.Add(new { bubble = e.Handle.ToString(), label = Kernel.ReadLabel(e),
                    text_style = Bridge.AxisTextStyle(e),
                    endpoint = side == 0 ? "start" : "end", center = Bridge.XY(Kernel.Circle(e, 0)), aligned });
            }
            return new { axis = line.Handle.ToString(), start = Bridge.XY(line.StartPoint),
                end = Bridge.XY(line.EndPoint), linked = labels.Count > 0, aligned = labels.Count > 0 && ok, labels };
        }
    }

    // First try inside the source command's undo group. Recheck after a compound
    // command (e.g. MOVE selecting line AND label), never post commands or keystrokes.
    internal sealed class Watch : IDisposable
    {
        readonly Document doc;
        readonly Database db;
        readonly HashSet<ObjectId> queue = new HashSet<ObjectId>();
        bool busy;
        internal bool Pending { get { return queue.Count != 0; } }
        internal string LastError { get; private set; }

        internal Watch(Document document)
        {
            doc = document;
            db = doc.Database;
            db.ObjectModified += OnModified;
            db.ObjectErased += OnErased;
            doc.CommandEnded += OnEnd;
            doc.CommandCancelled += OnEnd;
            doc.CommandFailed += OnEnd;
        }
        public void Dispose()
        {
            db.ObjectModified -= OnModified;
            db.ObjectErased -= OnErased;
            doc.CommandEnded -= OnEnd;
            doc.CommandCancelled -= OnEnd;
            doc.CommandFailed -= OnEnd;
            queue.Clear();
        }
        void OnModified(object sender, ObjectEventArgs e) { Changed(e.DBObject as Entity, false); }
        void OnErased(object sender, ObjectErasedEventArgs e)
        {
            if (e.Erased) Changed(e.DBObject as Entity, true);
        }

        void Changed(Entity host, bool erase)
        {
            if (busy || (!(host is Line) && !(host is Polyline))) return;
            try
            {
                if (host.IsUndoing || host.IsNewObject || host.ExtensionDictionary.IsNull ||
                    doc.IsReadOnly || !Kernel.Loaded || host.OwnerId != SymbolUtilityServices.GetBlockModelSpaceId(db))
                    return;
                busy = true;
                if (!erase) queue.Add(host.ObjectId);
                using (var tx = db.TransactionManager.StartOpenCloseTransaction())
                {
                    Links.Follow(tx, host, erase);
                    tx.Commit();
                }
            }
            catch (Exception ex) { LastError = ex.Message; }
            finally { busy = false; }
        }
        void OnEnd(object sender, CommandEventArgs e) { Flush(); }
        internal void Flush()
        {
            if (busy || queue.Count == 0) return;
            busy = true;
            try
            {
                if (doc != Application.DocumentManager.MdiActiveDocument || doc.IsReadOnly) return;
                using (var guard = doc.LockDocument())
                using (var tx = db.TransactionManager.StartOpenCloseTransaction())
                {
                    foreach (var id in queue)
                    {
                        if (!id.IsValid || id.IsErased) continue;
                        var host = tx.GetObject(id, OpenMode.ForRead) as Entity;
                        if (host != null) Links.Follow(tx, host, false);
                    }
                    tx.Commit();
                    LastError = null;
                }
            }
            catch (Exception ex) { LastError = ex.Message; }
            finally { queue.Clear(); busy = false; }
        }
    }
}
