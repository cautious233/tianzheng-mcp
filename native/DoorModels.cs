// Only reference installed T20 definitions. The definitions themselves never
// ship with the adapter and no model-space block reference is inserted.
namespace T20Mcp
{
    using System;
    using System.Collections.Generic;
    using System.Globalization;
    using System.IO;
    using System.Linq;
    using System.Runtime.InteropServices;
    using System.Security.Cryptography;
    using System.Text;
    using Autodesk.AutoCAD.DatabaseServices;
    using Autodesk.AutoCAD.Geometry;

    internal static partial class DoorLibrary
    {
        const string ModelDigest = "EA0DEDAD184E9AD69853769F7ECE10E578955A6C825AF0A12CAE790EA6187B83";

        internal sealed class Model
        {
            internal readonly string family, leaves, number, symbol, digest;
            internal Model(string family, string leaves, string number, string digest)
            {
                this.family = family;
                this.leaves = leaves;
                this.number = number;
                this.symbol = number == null ? "$TCHSYS$DOOR3D" : "$WDLib3D$" + number;
                this.digest = digest;
            }
        }

        // The built-in single-leaf reference is recognized as a source only.
        internal static readonly Model[] Models = {
            new Model("system", "single", null,
                "B192295C697A65AC59814A082D19B13BC947C212E1E250443980443A34C41E1D"),
            new Model("panel", "single", "00000165",
                "8B05D37B732F6C33BED4D345F84AF875DD70BE443D35BA352AE6603BC645C219"),
            new Model("panel", "double", "00000246",
                "7AD2E272BB3CA7832770DAC144F64CA617D6DB4939136328A56FD799805CF22C"),
            new Model("glass", "single", "00000067",
                "73654A91CC31238940F3577DC6B90E742A6E2170E002B3104791461DA44D8A5B"),
            new Model("glass", "double", "00000069",
                "2DF00227F358CA448552EEA8A09943B9C21921B286C28914F6061FDE388C795B"),
            new Model("half_glass", "single", "00000068",
                "E07041D4960A237D7A19348C1F32AD41BF3EA9D37C30172ED7542592C952736D"),
            new Model("half_glass", "double", "00000070",
                "060A7424088757DC43DD8029D8AC82825580FC35A29C97B2CBE3BC26E496B055"),
            new Model("partition", "single", "00000231",
                "F4FD2046DF572B3B19B76EC9A931083626D421E7E2409ED37C6974B41E22CC97"),
            new Model("partition", "double", "00000267",
                "F5F7FC3A1B091350852B7EE7BA378D42A025CD3B09FCC6EBB542E58F2EA66EE1"),
            new Model("glass_panel", "single", "00000265",
                "6151C734979A79FCDC2EC113B53F06402C3DEEB44D5D3D9017CB19EA099641FE"),
            new Model("glass_panel", "double", "00000266",
                "3B219368052FC0BE23E6976B31F0A6679D85232413C8E627B5744C93C507BD8D"),
            new Model("rolling", "rolling", "00000364",
                "96E7B966718136FC45560C6A181DE73F7B526E11D55E3EDE92AAAFE67FE8F2CF")
        };

        internal static Model Identify(string name)
        {
            return Models.FirstOrDefault(m => String.Equals(m.symbol, name, StringComparison.OrdinalIgnoreCase));
        }

        internal static string Leaves(string style)
        {
            if (style == null) return null;
            if (style == "rolling_center") return "rolling";
            return style.StartsWith("double", StringComparison.Ordinal) ? "double" : "single";
        }

        internal static Model Choose(string style, string family, Model current)
        {
            string leaves = Leaves(style);
            if (leaves == null) throw new ArgumentException("Cannot infer a model from an unrecognized plan symbol.");
            if (family == "auto" || family == null)
            {
                if (leaves == "rolling") family = "rolling";
                else family = current != null && current.leaves != "rolling" && current.number != null
                    ? current.family : "panel";
            }
            var result = Models.FirstOrDefault(m => m.number != null && m.leaves == leaves && m.family == family);
            if (result == null) throw new ArgumentException("Incompatible 2D door type and 3D door family.");
            return result;
        }

        internal static string ModelPath()
        {
            return VerifiedPath("WDLib3D.DWB", ModelDigest);
        }

        internal static void LoadModel(Database db, string library, Model target)
        {
            if (library == null || target.number == null) throw new NotSupportedException("Unverified T20 3D library.");
            var got = new StringBuilder(1024);
            if (Load(library, target.number, got, db.UnmanagedObject) != 5100 ||
                !String.Equals(got.ToString(), target.symbol, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("Cannot load the requested T20 3D model.");
        }

        // All supported models consist only of finite faces and reference points.
        // Check face order, invisible edges, layer, ACI and visibility as well as position.
        internal static string ModelShape(Transaction tx, BlockTableRecord b)
        {
            if (b.IsFromExternalReference || b.IsLayout || b.IsAnonymous) return null;
            var keys = new List<string>();
            foreach (ObjectId id in b)
            {
                if (keys.Count >= 256 || (id.ObjectClass.Name != "AcDbFace" && id.ObjectClass.Name != "AcDbPoint"))
                    return null;
                Entity e = (Entity)tx.GetObject(id, OpenMode.ForRead);
                var face = e as Face;
                string coords = face == null ? "P" + PointKey(((DBPoint)e).Position)
                    : "F" + String.Join("/", Enumerable.Range(0, 4).Select(i =>
                        PointKey(face.GetVertexAt((short)i)) + (face.IsEdgeVisibleAt((short)i) ? "+" : "-")));
                keys.Add(coords + (e.Visible ? "+" : "-") + "|" + e.Layer.ToUpperInvariant() + "|" +
                         e.ColorIndex.ToString(CultureInfo.InvariantCulture));
            }
            if (keys.Count == 0) return null;
            keys.Sort(StringComparer.Ordinal);
            using (var sha = SHA256.Create())
                return BitConverter.ToString(sha.ComputeHash(Encoding.UTF8.GetBytes(
                    PointKey(b.Origin) + "|" + String.Join("|", keys)))).Replace("-", "");
        }

        [DllImport("tch_kernal.arx", EntryPoint="?GetOriginal3DSize@TDbOpening@@SAHVAcDbObjectId@@AEAVTADSGePoint3d@@@Z", ExactSpelling=true)]
        static extern int NativeSize(IntPtr id, [Out] double[] xyz);
        [DllImport("tch_kernal.arx", EntryPoint="?GetInsert3DScale@TDbOpening@@QEBA?AW4ErrorStatus@Acad@@PEAN00@Z", ExactSpelling=true)]
        static extern int NativeScale(IntPtr obj, out double x, out double y, out double z);

        internal static double[] FittedSize(Entity e, ObjectId definition)
        {
            double x, y, z;
            var size = new double[3];
            if (e.GetRXClass().Name != "TDbOpening" || NativeSize(definition.OldIdPtr, size) != 1 ||
                NativeScale(e.UnmanagedObject, out x, out y, out z) != 0) return null;
            var result = new[] { Math.Abs(x * size[0]), Math.Abs(y * size[1]), Math.Abs(z * size[2]) };
            return result.All(v => v > 0 && !double.IsInfinity(v)) ? result : null;
        }
    }

    internal sealed partial class Bridge
    {
        bool? VerifiedModel(DoorLibrary.Model m)
        {
            if (m == null) return null;
            var table = (BlockTable)tx.GetObject(db.BlockTableId, OpenMode.ForRead);
            if (!table.Has(m.symbol)) return null;
            ObjectId id = table[m.symbol];
            string digest;
            if (!shapeCache.TryGetValue(id, out digest))
            {
                digest = DoorLibrary.ModelShape(tx, (BlockTableRecord)tx.GetObject(id, OpenMode.ForRead));
                shapeCache.Add(id, digest);
            }
            return digest == m.digest;
        }

        sealed class ModelState
        {
            public bool? model_definition_matches { get; set; }
            public bool? model_matches_plan { get; set; }
            public double[] fitted_size_mm { get; set; }
            public bool? model_fits_opening { get; set; }
        }

        ModelState ReadModel(Entity e, OpeningState s)
        {
            if (s.kind != 0) return null;
            var m = DoorLibrary.Identify(s.model);
            var result = new ModelState { model_definition_matches = VerifiedModel(m) };
            if (m == null || result.model_definition_matches != true) return result;
            string style = DoorLibrary.Style(s.symbol);
            if (style != null && VerifiedDoor(s.symbol) == true)
                result.model_matches_plan = DoorLibrary.Leaves(style) == m.leaves;
            var table = (BlockTable)tx.GetObject(db.BlockTableId, OpenMode.ForRead);
            var size = DoorLibrary.FittedSize(e, table[m.symbol]);
            result.fitted_size_mm = size == null ? null : size.Select(v => Math.Round(v, 6)).ToArray();
            result.model_fits_opening = size != null && Math.Abs(s.width - size[0]) <= Kernel.Tol &&
                Math.Abs(s.height - size[2]) <= Kernel.Tol;
            return result;
        }

        void LinkModel(Entity e, string old, DoorLibrary.Model target, string library)
        {
            var table = (BlockTable)tx.GetObject(db.BlockTableId, OpenMode.ForRead);
            if (!table.Has(target.symbol)) DoorLibrary.LoadModel(db, library, target);
            if (VerifiedModel(target) != true)
                throw new InvalidOperationException("T20 3D model differs from the verified library.");
            SwapOne(e, table[old], table[target.symbol]);
        }

        static void SwapOne(Entity e, ObjectId before, ObjectId after)
        {
            using (var map = new IdMapping())
            {
                map.DestinationDatabase = e.Database;
                map.Add(new IdPair(before, after, true, false, true));
                e.SwapReferences(map);
            }
        }
    }
}
