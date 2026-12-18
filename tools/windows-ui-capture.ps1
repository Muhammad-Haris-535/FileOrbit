# Run only on an authorized interactive Windows test desktop. This script
# records a real FileOrbit window, not a reference animation or simulated frame.
# Opens no executables, changes no install state and never handles SmartScreen.
# In Installer mode, open Setup first, ready to install; start this script in
# a second terminal and click Install once capture begins.
# In Orbit mode, invoke FileOrbit on a synthetic file immediately after
# capture starts. Visible desktop pixels behind the orbit can be recorded.
param(
    [Parameter(Mandatory=$true)][ValidateSet('Installer','Orbit')][string]$Mode,
    [Parameter(Mandatory=$true)][string]$Evidence,
    [ValidateRange(1,30)][int]$Seconds=8,
    [ValidateRange(5,60)][int]$Fps=30,
    [int]$Left=-1, [int]$Top=-1, [int]$Width=0, [int]$Height=0
)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Drawing
Add-Type -ReferencedAssemblies System.Drawing -TypeDefinition @'
using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
public static class FileOrbitWindowsCapture {
    [StructLayout(LayoutKind.Sequential)]
    public struct Rect { public int Left, Top, Right, Bottom; }
    [DllImport("user32.dll", EntryPoint="FindWindowW", CharSet=CharSet.Unicode)]
    public static extern IntPtr FindWindow(string cls,string title);
    [DllImport("user32.dll")]
    public static extern bool GetWindowRect(IntPtr h,out Rect box);
    [DllImport("user32.dll")]
    public static extern bool SetProcessDpiAwarenessContext(IntPtr context);
    [DllImport("user32.dll")]
    public static extern IntPtr GetDC(IntPtr h);
    [DllImport("user32.dll")]
    public static extern int ReleaseDC(IntPtr h,IntPtr dc);
    [DllImport("gdi32.dll")]
    public static extern bool BitBlt(IntPtr dst,int x,int y,int w,int h,IntPtr src,int sx,int sy,uint mode);
    public static Bitmap Frame(int x,int y,int w,int h) {
        Bitmap b=new Bitmap(w,h,PixelFormat.Format24bppRgb);
        var desktop=GetDC(IntPtr.Zero);
        try {
            using(var g=Graphics.FromImage(b)) {
                var dest=g.GetHdc();
                try {
                    if(!BitBlt(dest,0,0,w,h,desktop,x,y,0x40cc0020))
                        throw new Exception("Could not capture pixels.");
                } finally { g.ReleaseHdc(dest); }
            }
        } catch { b.Dispose(); throw; }
        finally { ReleaseDC(IntPtr.Zero,desktop); }
        return b;
    }
}
'@
[void][FileOrbitWindowsCapture]::SetProcessDpiAwarenessContext([IntPtr](-4))
if ($Mode -eq 'Installer') {
    $h=[FileOrbitWindowsCapture]::FindWindow('FileOrbitSetupUX',$null)
    $rect=New-Object FileOrbitWindowsCapture+Rect
    if (-not $h -or -not [FileOrbitWindowsCapture]::GetWindowRect($h,[ref]$rect)) {
        throw 'Open the exact Setup.exe first and leave its window onscreen.'
    }
    $Left=$rect.Left; $Top=$rect.Top; $Width=$rect.Right-$Left; $Height=$rect.Bottom-$Top
}
if ($Width -lt 32 -or $Height -lt 32 -or $Width -gt 2560 -or $Height -gt 1600) {
    throw 'Specify a reasonable test area using -Left/-Top/-Width/-Height.'
}
# Refuse to mix captures from different runs.
if (Test-Path -LiteralPath $Evidence) { throw 'Choose a new output directory per capture.' }
[void](New-Item -ItemType Directory -Path $Evidence)
$Evidence=(Resolve-Path -LiteralPath $Evidence).Path
$timer=[Diagnostics.Stopwatch]::StartNew()
$period=1000.0/$Fps
$log=New-Object System.Collections.Generic.List[string]
$log.Add('file,frame_start_ms,capture_ms,saved_ms')
Write-Host "Capturing $Mode now. Perform the action."
$frames=0; $due=0.0
while($timer.Elapsed.TotalSeconds -lt $Seconds) {
    $started=$timer.Elapsed.TotalMilliseconds
    $b=[FileOrbitWindowsCapture]::Frame($Left,$Top,$Width,$Height)
    $captured=$timer.Elapsed.TotalMilliseconds
    $name='frame-{0:00000}.png' -f $frames
    try { $b.Save((Join-Path $Evidence $name),[Drawing.Imaging.ImageFormat]::Png) }
    finally { $b.Dispose() }
    $log.Add(('{0},{1},{2},{3}' -f $name,[int]$started,[int]($captured-$started),[int]$timer.Elapsed.TotalMilliseconds))
    $frames++
    $due+=$period
    $wait=[int]($due-$timer.Elapsed.TotalMilliseconds)
    if ($wait -gt 0) { Start-Sleep -Milliseconds $wait }
    if ($wait -lt -2*$period) { $due=$timer.Elapsed.TotalMilliseconds }
}
$log | Set-Content -LiteralPath (Join-Path $Evidence 'timings.csv') -Encoding Ascii
"$Mode in fixed screen rectangle $Left,$Top $Width x $Height. Requested $Fps fps. See timings.csv." |
    Set-Content -LiteralPath (Join-Path $Evidence 'capture-notes.txt')
