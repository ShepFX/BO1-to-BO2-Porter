using System;
using System.Diagnostics;
using System.Linq;
using Husky;
using PhilLibX.IO;

// Minimal CLI around Husky's Black Ops (T5 SP/zombies) exporter that also accepts
// Plutonium's bootstrapper process, which hosts the retail BlackOps.exe image.
static class Program
{
    static int Main(string[] args)
    {
        var names = new[] { "plutonium-bootstrapper-win32", "BlackOps" };
        var proc = Process.GetProcesses().FirstOrDefault(p => names.Contains(p.ProcessName, StringComparer.OrdinalIgnoreCase));
        if (proc == null)
        {
            Console.WriteLine("BO1 (Plutonium t5sp) is not running.");
            return 1;
        }
        Console.WriteLine($"Attaching to {proc.ProcessName} (pid {proc.Id})");
        try
        {
            var game = new GameDefinition(0xB741B8, 0xB73EF8, "sp", BlackOps.ExportBSPData);
            game.Export(new ProcessReader(proc), o => Console.WriteLine(o));
            return 0;
        }
        catch (Exception e)
        {
            Console.WriteLine(e);
            return 2;
        }
    }
}
