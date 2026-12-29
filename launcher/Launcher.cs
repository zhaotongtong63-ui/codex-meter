using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("Codex 用量面板")]
[assembly: AssemblyDescription("打开本机的 Codex 用量面板")]
[assembly: AssemblyProduct("Codex 用量面板")]
[assembly: AssemblyVersion("1.0.0.0")]

internal static class Launcher
{
    private static string FindPython()
    {
        // Use a fully qualified interpreter path, independent of shell aliases.
        string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        string system = Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles);
        foreach (string version in new[] { "3.12", "3.13", "3.14" })
        {
            string subfolder = "Python" + version.Replace(".", "");
            string exe = Path.Combine(local, "Programs", "Python", subfolder, "pythonw.exe");
            if (File.Exists(exe)) return exe;
            exe = Path.Combine(system, subfolder, "pythonw.exe");
            if (File.Exists(exe)) return exe;
            foreach (string root in new[] { "HKEY_CURRENT_USER", "HKEY_LOCAL_MACHINE" })
            {
                string key = root + @"\Software\Python\PythonCore\" + version + @"\InstallPath";
                string folder = Registry.GetValue(key, "", null) as string;
                if (String.IsNullOrEmpty(folder) || !Path.IsPathRooted(folder)) continue;
                exe = Path.Combine(folder, "pythonw.exe");
                if (File.Exists(exe)) return exe;
            }
        }
        return null;
    }

    private static int Report(string message)
    {
        MessageBox.Show(message, "Codex 用量面板", MessageBoxButtons.OK, MessageBoxIcon.Warning);
        return 1;
    }

    [STAThread]
    private static int Main()
    {
        try
        {
            string folder = AppDomain.CurrentDomain.BaseDirectory;
            string script = Path.Combine(folder, "server.py");
            if (!File.Exists(script))
                return Report("找不到 server.py。请完整解压面板文件夹，并将启动程序与 server.py 放在同一目录。");

            string python = FindPython();
            if (python == null)
                return Report("未找到 Python 3.12、3.13 或 3.14。请安装包含 pythonw.exe 的 Windows 版 Python 3.12 后重试。");

            var info = new ProcessStartInfo
            {
                FileName = python,
                Arguments = "-I -B -X utf8 \"" + script + "\" --open",
                WorkingDirectory = folder,
                UseShellExecute = false,
                CreateNoWindow = true
            };
            using (var server = Process.Start(info))
            {
                if (server == null) return Report("无法启动本地服务，请检查 Python 安装。");
                if (server.WaitForExit(2200) && server.ExitCode != 0)
                    return Report("面板启动失败（退出码 " + server.ExitCode +
                        "）。请在面板目录打开终端，运行以下命令查看原因。\r\n\r\n" +
                        "& \"" + Path.Combine(Path.GetDirectoryName(python), "python.exe") +
                        "\" -I -B -X utf8 .\\server.py --open");
            }
            return 0;
        }
        catch (Exception ex)
        {
            return Report("无法打开本地面板。\r\n\r\n" + ex.Message);
        }
    }
}
