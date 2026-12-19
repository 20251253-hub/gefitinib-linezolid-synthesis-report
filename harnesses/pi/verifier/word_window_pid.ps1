Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class PiVerifierWordWindow {
    [DllImport("user32.dll")]
    public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint processId);
}
'@

function Get-WordWindowProcessId {
    param($Application)
    [uint32]$owner = 0
    $handle = [IntPtr]([long]$Application.Hwnd)
    if ($handle -ne [IntPtr]::Zero) {
        [void][PiVerifierWordWindow]::GetWindowThreadProcessId($handle, [ref]$owner)
    }
    return $owner
}

function Release-WordComReference {
    param($Reference)
    if ($null -ne $Reference) {
        [void][Runtime.InteropServices.Marshal]::ReleaseComObject($Reference)
    }
}
