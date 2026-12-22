using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("Agent Canvas")]
[assembly: AssemblyProduct("Agent Canvas")]

internal static class Launcher
{
    [STAThread]
    private static void Main()
    {
        // build\windows\Agent Canvas.exe stays with this source checkout.
        string root = Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, @"..\.."));
        string python = Path.Combine(root, @".venv\Scripts\pythonw.exe");
        try
        {
            if (!File.Exists(Path.Combine(root, @"win\focus.py")) || !File.Exists(python))
                throw new FileNotFoundException("The Agent Canvas files are missing.");

            Process.Start(new ProcessStartInfo(python, @"-B -X utf8 win\focus.py") {
                WorkingDirectory = root, UseShellExecute = false, CreateNoWindow = true
            });
        }
        catch (Exception error)
        {
            if (!(error is Win32Exception || error is IOException))
                throw;
            MessageBox.Show(error.Message + "\n\nRun AgentCanvas.cmd --install in the project folder.",
                            "Agent Canvas", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}
