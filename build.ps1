$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    if (-not (Get-Command cl.exe -ErrorAction SilentlyContinue)) {
        $vswhere = Join-Path "${env:ProgramFiles(x86)}" 'Microsoft Visual Studio\Installer\vswhere.exe'
        $vs = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
        if (-not $vs) { throw 'MSVC x64 tools are required' }
        & "$vs\Common7\Tools\Launch-VsDevShell.ps1" -Arch amd64 -HostArch amd64 -SkipAutomaticLocation | Out-Null
    }
    New-Item -ItemType Directory -Force -Path build | Out-Null
    cl.exe /nologo /std:c++17 /O2 /EHsc /W4 /LD native\bridge.cpp /Fobuild\bridge.obj /Febuild\quest.dll
    if ($LASTEXITCODE -ne 0) { throw 'Native library build failed' }
    cl.exe /nologo /std:c++17 /O2 /EHsc /W4 native\test_quest.cpp /Fobuild\checks.obj /Febuild\checks.exe
    if ($LASTEXITCODE -ne 0) { throw 'Native tests build failed' }
    & .\build\checks.exe
    if ($LASTEXITCODE -ne 0) { throw 'Native checks failed' }
} finally { Pop-Location }
