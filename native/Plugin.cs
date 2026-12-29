namespace T20Mcp
{
    using System;
    using System.Collections.Generic;
    using System.Diagnostics;
    using System.Runtime.InteropServices;
    using System.Runtime.InteropServices.ComTypes;
    using System.Text;
    using System.Web.Script.Serialization;
    using Autodesk.AutoCAD.ApplicationServices;
    using Autodesk.AutoCAD.DatabaseServices;
    using Autodesk.AutoCAD.Runtime;
    using Exception = System.Exception;

    // A weak, process-specific ROT entry for already running instances. Do not use
    // ROTFLAGS_ALLOWANYCLIENT or change the interactive desktop's access controls.
    internal static class RunningInstance
    {
        [DllImport("ole32.dll", PreserveSig=false)]
        static extern void GetRunningObjectTable(int reserved, out IRunningObjectTable table);
        [DllImport("ole32.dll", CharSet=CharSet.Unicode, PreserveSig=false)]
        static extern void CreateItemMoniker(string delimiter, string name, out IMoniker moniker);

        internal static readonly int Pid = Process.GetCurrentProcess().Id;
        static int cookie;
        static object app;
        internal static bool Registered { get { return app != null; } }

        internal static void Register()
        {
            if (Registered) return;
            IRunningObjectTable table;
            IMoniker item;
            GetRunningObjectTable(0, out table);
            CreateItemMoniker("!", "T20Mcp.V1." + Pid, out item);
            object instance = Application.AcadApplication;
            cookie = table.Register(0, instance, item);
            app = instance;
        }

        internal static void Revoke()
        {
            if (!Registered) return;
            IRunningObjectTable table;
            GetRunningObjectTable(0, out table);
            table.Revoke(cookie);
            app = null;
        }
    }

    public sealed class Plugin : IExtensionApplication
    {
        internal const string Version = "1.5.0";
        static readonly Dictionary<Document, Watch> watches = new Dictionary<Document, Watch>();
        static DateTime nextCheck;
        static string registrationError;

        static Watch Attach(Document doc)
        {
            Watch watch;
            if (!watches.TryGetValue(doc, out watch))
            {
                watch = new Watch(doc);
                watches.Add(doc, watch);
            }
            return watch;
        }
        static void Created(object sender, DocumentCollectionEventArgs e)
        {
            try { Attach(e.Document); }
            catch (Exception ex) { registrationError = ex.Message; }
        }
        static void Closing(object sender, DocumentCollectionEventArgs e)
        {
            Watch watch;
            if (!watches.TryGetValue(e.Document, out watch)) return;
            watches.Remove(e.Document);
            try { watch.Dispose(); }
            catch (Exception ex) { registrationError = ex.Message; }
        }
        static void Idle(object sender, EventArgs e)
        {
            try
            {
                if (!RunningInstance.Registered && DateTime.UtcNow >= nextCheck)
                {
                    nextCheck = DateTime.UtcNow.AddSeconds(5);
                    if (Kernel.Loaded)
                    {
                        Kernel.RequireHost();
                        RunningInstance.Register();
                        registrationError = null;
                    }
                }
                var doc = Application.DocumentManager.MdiActiveDocument;
                Watch watch;
                if (doc != null && watches.TryGetValue(doc, out watch) && watch.Pending &&
                    String.IsNullOrEmpty(doc.CommandInProgress)) watch.Flush();
            }
            catch (Exception ex) { registrationError = ex.Message; }
        }
        public void Initialize()
        {
            var docs = Application.DocumentManager;
            docs.DocumentCreated += Created;
            docs.DocumentToBeDestroyed += Closing;
            foreach (Document doc in docs) Attach(doc);
            Application.Idle += Idle;
        }
        public void Terminate()
        {
            Application.Idle -= Idle;
            var docs = Application.DocumentManager;
            docs.DocumentCreated -= Created;
            docs.DocumentToBeDestroyed -= Closing;
            foreach (var watch in watches.Values)
                try { watch.Dispose(); } catch (Exception) { /* closing database */ }
            watches.Clear();
            try { RunningInstance.Revoke(); } catch (COMException) { /* ROT already shut down */ }
        }
        internal static object Status(Document doc)
        {
            return new { success = true, version = Version, pid = RunningInstance.Pid,
                rot = RunningInstance.Registered, registration_error = registrationError,
                axis_event_error = Attach(doc).LastError };
        }

        // One closed set of typed operations. Publishing accepts a UUID for a private
        // temp folder, never an arbitrary output path, command or executable text.
        [LispFunction("T20MCPV1")]
        public static ResultBuffer Invoke(ResultBuffer args)
        {
            var json = new JavaScriptSerializer { MaxJsonLength = 524288, RecursionLimit = 16 };
            string output;
            try
            {
                var parts = args == null ? null : args.AsArray();
                if (parts == null || parts.Length != 1 || !(parts[0].Value is string))
                    throw new ArgumentException("Expected a single base64 payload.");
                string raw = (string)parts[0].Value;
                if (raw.Length > 262144) throw new ArgumentException("Payload too large.");
                var r = json.Deserialize<Request>(Encoding.UTF8.GetString(Convert.FromBase64String(raw)));
                var doc = Application.DocumentManager.MdiActiveDocument;
                if (r == null || doc == null || r.pid != RunningInstance.Pid ||
                    !String.Equals(doc.Name, r.target, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidOperationException("Wrong process or drawing. Read tarch_status again.");
                Kernel.RequireHost();
                Attach(doc);
                output = json.Serialize(Bridge.Run(doc, r));
            }
            catch (Exception ex)
            {
                output = json.Serialize(new { success = false, error = ex.Message });
            }
            string s = Convert.ToBase64String(Encoding.UTF8.GetBytes(output));
            var result = new ResultBuffer();
            for (int i = 0; i < s.Length; i += 192)
                result.Add(new TypedValue((int)LispDataType.Text, s.Substring(i, Math.Min(192, s.Length - i))));
            return result;
        }
    }
}
