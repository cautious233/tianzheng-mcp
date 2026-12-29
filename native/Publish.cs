namespace T20Mcp
{
    using System;
    using System.Collections.Generic;
    using System.IO;
    using System.Linq;
    using Autodesk.AutoCAD.ApplicationServices;
    using Autodesk.AutoCAD.DatabaseServices;
    using Autodesk.AutoCAD.Geometry;
    using Autodesk.AutoCAD.PlottingServices;
    using PlotType = Autodesk.AutoCAD.DatabaseServices.PlotType;

    public sealed class SheetSpec
    {
        public double[][] window { get; set; }
        public string media { get; set; }
        public double? scale { get; set; }
    }

    // Temporary plot settings only. Never copy an override back into the DWG.
    internal static class Publish
    {
        const string Device = "DWG To PDF.pc3";

        static string Stage(string ticket)
        {
            Guid id;
            if (!Guid.TryParseExact(ticket, "N", out id))
                throw new ArgumentException("Expected a private plot ticket.");
            var dir = new DirectoryInfo(Path.Combine(Path.GetTempPath(), "T20Plot-" + id.ToString("N")));
            if (!dir.Exists || (dir.Attributes & FileAttributes.ReparsePoint) != 0 ||
                dir.GetFileSystemInfos().Length != 0)
                throw new ArgumentException("Missing or invalid private staging directory.");
            return dir.FullName;
        }

        static void DeviceSettings(PlotSettingsValidator v, PlotSettings ps)
        {
            v.SetPlotConfigurationName(ps, Device, null);
            v.RefreshLists(ps);
        }

        static Point3d Corner(double[] xy)
        {
            if (xy == null || xy.Length != 2 || !xy.All(x => Math.Abs(x) < 1e12))
                throw new ArgumentException("Expected two finite XY coordinates.");
            return new Point3d(xy[0], xy[1], 0);
        }

        static object Setup(PlotSettingsValidator v, PlotSettings ps, SheetSpec sheet, Matrix3d toDcs,
                            string style, string[] media)
        {
            if (sheet == null || (sheet.window != null && sheet.window.Length != 2))
                throw new ArgumentException("Expected two WCS corners per sheet.");
            string paper = media.FirstOrDefault(m => String.Equals(sheet.media, m, StringComparison.OrdinalIgnoreCase));
            if (String.IsNullOrEmpty(paper))
                throw new ArgumentException("Unknown canonical media name. Call list_plot_media.");
            v.SetCanonicalMediaName(ps, paper);
            v.SetPlotPaperUnits(ps, PlotPaperUnit.Millimeters);
            v.SetPlotRotation(ps, PlotRotation.Degrees000);
            var size = ps.PlotPaperSize;
            var margins = ps.PlotPaperMargins;
            double x = size.X - margins.MinPoint.X - margins.MaxPoint.X;
            double y = size.Y - margins.MinPoint.Y - margins.MaxPoint.Y;
            if (Math.Min(x, y) <= 0) throw new InvalidOperationException("Invalid printable dimensions.");
            bool rotate = false;
            double fit = 0;
            if (sheet.window != null)
            {
                var p = Corner(sheet.window[0]).TransformBy(toDcs);
                var q = Corner(sheet.window[1]).TransformBy(toDcs);
                var width = Math.Abs(p.X - q.X);
                var height = Math.Abs(p.Y - q.Y);
                if (Math.Min(width, height) < 0.001)
                    throw new ArgumentException("Empty plot rectangle.");
                v.SetPlotWindowArea(ps, new Extents2d(Math.Min(p.X, q.X), Math.Min(p.Y, q.Y),
                                                     Math.Max(p.X, q.X), Math.Max(p.Y, q.Y)));
                v.SetPlotType(ps, PlotType.Window);
                rotate = (width > height) != (x > y);
                if (rotate) v.SetPlotRotation(ps, PlotRotation.Degrees090);
                fit = Math.Max(width / (rotate ? y : x), height / (rotate ? x : y));
            }
            else
            {
                if (sheet.scale.HasValue) throw new ArgumentException("Fixed scale requires a plot window.");
                v.SetPlotType(ps, PlotType.Extents);
            }
            if (sheet.scale.HasValue)
            {
                double scale = sheet.scale.Value;
                if (!(scale > 0 && scale <= 1e7) || scale + 1e-6 < fit)
                    throw new ArgumentException("Requested scale would clip the sheet; minimum denominator: " +
                                                fit.ToString("0.#####", System.Globalization.CultureInfo.InvariantCulture));
                v.SetUseStandardScale(ps, false);
                v.SetCustomPrintScale(ps, new CustomScale(1.0, scale));
            }
            else
            {
                v.SetUseStandardScale(ps, true);
                v.SetStdScaleType(ps, StdScaleType.ScaleToFit);
            }
            v.SetPlotCentered(ps, true);
            if (style != "")
            {
                v.SetCurrentStyleSheet(ps, style);
                ps.PlotPlotStyles = true;
            }
            else ps.PlotPlotStyles = false;
            ps.PrintLineweights = true;
            return new { media = paper, window = sheet.window, paper_mm = new[] {rotate ? size.Y : size.X, rotate ? size.X : size.Y},
                sheet.scale, fit_denominator = fit == 0 ? (double?)null : fit, rotation = rotate ? 90 : 0 };
        }

        static void SinglePage(Document doc, PlotInfo info, string output)
        {
            using (var engine = PlotFactory.CreatePublishEngine())
            using (var page = new PlotPageInfo())
            {
                engine.BeginPlot(null, null);
                try
                {
                    engine.BeginDocument(info, doc.Name, null, 1, true, output);
                    try
                    {
                        engine.BeginPage(page, info, true, null);
                        try
                        {
                            engine.BeginGenerateGraphics(null);
                            engine.EndGenerateGraphics(null);
                        }
                        finally { engine.EndPage(null); }
                    }
                    finally { engine.EndDocument(null); }
                }
                finally { engine.EndPlot(null); }
            }
        }

        static void Plot(Document doc, IList<PlotInfo> pages, string directory)
        {
            object original = Application.GetSystemVariable("BACKGROUNDPLOT");
            try
            {
                if (Convert.ToInt32(original) != 0)
                    Application.SetSystemVariable("BACKGROUNDPLOT", 0);
                if (Convert.ToInt32(Application.GetSystemVariable("BACKGROUNDPLOT")) != 0)
                    throw new InvalidOperationException("Foreground plotting unavailable.");
                // AutoCAD can reject a change of medium inside BeginDocument, even
                // when every PlotInfo validated. Keep each native job one page.
                for (int i = 0; i < pages.Count; i++)
                {
                    string output = Path.Combine(directory, (i + 1).ToString("D2") + ".pdf");
                    if (File.Exists(output)) throw new InvalidOperationException("Plot target already exists.");
                    SinglePage(doc, pages[i], output);
                }
            }
            finally
            {
                if (Convert.ToInt32(original) != 0)
                    Application.SetSystemVariable("BACKGROUNDPLOT", original);
                if (Convert.ToInt32(Application.GetSystemVariable("BACKGROUNDPLOT")) != Convert.ToInt32(original))
                    throw new InvalidOperationException("Check BACKGROUNDPLOT: restoration failed.");
            }
        }

        internal static object Run(Document doc, Request r)
        {
            var v = PlotSettingsValidator.Current;
            if (!v.GetPlotDeviceList().Cast<string>().Contains(Device, StringComparer.OrdinalIgnoreCase))
                throw new InvalidOperationException("DWG To PDF.pc3 not available.");
            string[] media;
            string[] styles;
            using (var test = new PlotSettings(true))
            {
                DeviceSettings(v, test);
                media = v.GetCanonicalMediaNameList(test).Cast<string>().ToArray();
                styles = v.GetPlotStyleSheetList().Cast<string>().ToArray();
            }
            if (r.action == "list_plot_media")
                return new { success = true, device = Device, media, styles };
            if (!doc.Database.TileMode || r.sheets == null || r.sheets.Length < 1 || r.sheets.Length > 24)
                throw new ArgumentException("Open model space and supply 1–24 sheets.");
            if (PlotFactory.ProcessPlotState != ProcessPlotState.NotPlotting)
                throw new InvalidOperationException("Another plot is still active.");
            string style = r.plot_style ?? "monochrome.ctb";
            if (style != "" && (!styles.Contains(style, StringComparer.OrdinalIgnoreCase)
                || style != Path.GetFileName(style)))
                throw new ArgumentException("Unknown plot style. Call list_plot_media.");
            Matrix3d toDcs;
            using (var view = doc.Editor.GetCurrentView())
            {
                if (view.PerspectiveEnabled || !view.ViewDirection.GetNormal().IsEqualTo(Vector3d.ZAxis)
                    || Math.Abs(view.ViewTwist) > 1e-9)
                    throw new ArgumentException("Use a non-twisted top view before plotting WCS windows.");
                toDcs = Matrix3d.Displacement(Point3d.Origin - view.Target);
            }
            ObjectId layout = LayoutManager.Current.GetLayoutId("Model");
            var settings = new List<PlotSettings>();
            var pages = new List<PlotInfo>();
            var report = new List<object>();
            try
            {
                using (var tx = doc.Database.TransactionManager.StartOpenCloseTransaction())
                using (var validator = new PlotInfoValidator { MediaMatchingPolicy = MatchingPolicy.MatchEnabled })
                {
                    var source = (Layout)tx.GetObject(layout, OpenMode.ForRead);
                    foreach (var sheet in r.sheets)
                    {
                        var ps = new PlotSettings(true);
                        settings.Add(ps);
                        ps.CopyFrom(source);
                        DeviceSettings(v, ps);
                        report.Add(Setup(v, ps, sheet, toDcs, style, media));
                        var item = new PlotInfo { Layout = layout, OverrideSettings = ps };
                        pages.Add(item);
                        try { validator.Validate(item); }
                        catch (Autodesk.AutoCAD.Runtime.Exception error)
                        {
                            throw new InvalidOperationException("Sheet " + pages.Count + " (" + ps.CanonicalMediaName +
                                ") validation failed: " + error.Message);
                        }
                        if (!item.IsValidated || item.ValidatedSettings.CanonicalMediaName != ps.CanonicalMediaName)
                            throw new InvalidOperationException("Plot validation changed the requested paper.");
                    }
                    tx.Commit();
                }
                if (r.apply) Plot(doc, pages, Stage(r.ticket));
                return new { success = true, applied = r.apply, device = Device, plot_style = style,
                    page_count = pages.Count, sheets = report };
            }
            finally
            {
                foreach (var item in pages) item.Dispose();
                foreach (var ps in settings) ps.Dispose();
            }
        }
    }
}
