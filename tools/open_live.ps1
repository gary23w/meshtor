# Start one diskless guest from the checkout or an extracted preview.
[CmdletBinding()]
param(
    [Parameter(Position=0)][string]$Iso,
    [switch]$TwoD,
    [switch]$Gaming,
    [ValidateSet('AMD','Intel','NVIDIA')][string]$GpuVendor,
    [switch]$BasePages,
    [switch]$Clipboard,
    [switch]$Offline,
    [switch]$NoAudio,
    [switch]$SpreadVcpus,
    [ValidateRange(512,65536)][int]$MemoryMiB = 2048
)
$ErrorActionPreference = 'Stop'
if ($Gaming -and $TwoD) { throw 'Choose either -Gaming or -TwoD.' }
if ($GpuVendor -and -not $Gaming) { throw 'Use -GpuVendor together with -Gaming.' }
if ($Gaming -and -not $PSBoundParameters.ContainsKey('MemoryMiB')) { $MemoryMiB = 4096 }
$wsl = Join-Path $env:SystemRoot 'System32\wsl.exe'
function ConvertTo-WslPath([string]$File) {
    if (-not (Test-Path -LiteralPath $File -PathType Leaf)) { throw "Missing file $File" }
    $full = (Get-Item -LiteralPath $File).FullName
    $linux = & $wsl --exec /usr/bin/wslpath -a -u $full
    if ($LASTEXITCODE -ne 0 -or "$linux" -notmatch '^/') {
        throw "Cannot access $full from the default WSL distribution."
    }
    return "$linux"
}
if ($Iso) {
    if ([IO.Path]::GetExtension($Iso) -ne '.iso') { throw 'Choose a MeshTor OS ISO file.' }
    $image = ConvertTo-WslPath $Iso
    $helper = ConvertTo-WslPath (Join-Path $PSScriptRoot 'live_pair.py')
    & $wsl --exec /usr/bin/which qemu-system-x86_64 | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw 'Install qemu-system-x86 and qemu-system-gui in the default WSL distribution. See docs/build.md.'
    }
} elseif ($Gaming -or $BasePages -or $Clipboard -or $Offline -or $NoAudio -or $SpreadVcpus -or $PSBoundParameters.ContainsKey('MemoryMiB') -or
          -not (Test-Path -LiteralPath './launch/start.sh' -PathType Leaf)) {
    throw 'Use -Iso with the path to your downloaded MeshTor OS ISO.'
}

function Get-LinuxNumber([string[]]$Command) {
    $number = & $wsl --exec @Command
    if ($LASTEXITCODE -ne 0 -or "$number" -notmatch '^[0-9]+$') {
        throw 'The default WSL distribution must support Linux users and KVM.'
    }
    return [uint32]$number
}

$userId = Get-LinuxNumber @('/usr/bin/id', '-u')
if ($userId -eq 0) { throw 'The default WSL user must be a regular user.' }
$arguments = @('--exec')
& $wsl --exec /usr/bin/test -w /dev/kvm
if ($LASTEXITCODE -ne 0) {
    # Only setpriv runs as root. It drops privileges before starting the
    # launcher and grants the actual device group to this process alone.
    $groupId = Get-LinuxNumber @('/usr/bin/id', '-g')
    $deviceGroup = Get-LinuxNumber @('/usr/bin/stat', '-c', '%g', '/dev/kvm')
    $groupName = & $wsl --exec /usr/bin/stat -c '%G' /dev/kvm
    if ($LASTEXITCODE -ne 0 -or $deviceGroup -eq 0 -or $groupName -ne 'kvm') {
        throw 'A working KVM device is required in the default WSL distribution.'
    }
    $arguments = @('--user', 'root', '--exec', '/usr/bin/setpriv', "--reuid=$userId",
                   "--regid=$groupId", "--groups=$groupId,$deviceGroup", '--no-new-privs', '--reset-env')
}
$arguments += '/usr/bin/env'
# Preserve the standard WSLg playback socket across setpriv --reset-env.
if ($arguments -contains '--reset-env') {
    $arguments += @('PULSE_SERVER=unix:/mnt/wslg/PulseServer', 'DISPLAY=:0', "XDG_RUNTIME_DIR=/run/user/$userId")
}
if (-not $TwoD -and -not $GpuVendor) {
    # An optional hint for the verified WSL software-to-hardware fallback.
    # Never guess between multiple active adapters or persist device names.
    try {
        $active = @(Get-CimInstance -ClassName Win32_VideoController -OperationTimeoutSec 3 |
            Where-Object { $_.CurrentHorizontalResolution -gt 0 -and $_.CurrentVerticalResolution -gt 0 })
        if ($active.Count -eq 1 -and $active[0].Name -match '^[\p{L}\p{N} ().,+_/-]{1,160}$') {
            $arguments += "MESHTOR_HOST_DISPLAY=$($active[0].Name)"
        }
    } catch {
        Write-Verbose 'The graphics driver will choose an adapter.'
    }
}
if ($Iso) {
    $arguments += @('/usr/bin/python3', '-B', $helper, $image, '--single', '--memory-mib', "$MemoryMiB")
    if ($Gaming) { $arguments += '--gaming' }
    elseif (-not $TwoD) { $arguments += '--auto-graphics' }
    if ($GpuVendor) { $arguments += @('--gpu-vendor', $GpuVendor) }
    if ($Clipboard) { $arguments += '--clipboard' }
    if ($Offline) { $arguments += '--offline' }
    if ($NoAudio) { $arguments += '--no-audio' }
    if ($SpreadVcpus) { $arguments += '--spread-vcpus' }
    if ($BasePages) { $arguments += '--base-pages' }
} else {
    $arguments += @('/bin/bash', './launch/start.sh')
    if ($TwoD) { $arguments += '2d' }
}
& $wsl @arguments
exit $LASTEXITCODE
