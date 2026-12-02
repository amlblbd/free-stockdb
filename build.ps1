param([ValidateSet('Release', 'Debug')][string]$Configuration = 'Release')
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

function Invoke-Checked {
    param([string]$Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed with exit code $LASTEXITCODE" }
}

$vswhere = "${env:ProgramFiles(x86)}/Microsoft Visual Studio/Installer/vswhere.exe"
if (!(Test-Path $vswhere)) { throw 'Install Visual Studio 2022 with Desktop development with C++ first.' }
$vsPath = & $vswhere -latest -version '[17.0,18.0)' -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (!$vsPath) { throw 'Visual Studio 2022 C++ tools were not found.' }
$cmake = Join-Path $vsPath 'Common7/IDE/CommonExtensions/Microsoft/CMake/CMake/bin/cmake.exe'
if (!(Test-Path $cmake)) {
    $cmake = (Get-Command cmake -ErrorAction Stop).Source
}

$vcpkgRoot = Join-Path $PSScriptRoot '.tools/vcpkg'
if (!(Test-Path "$vcpkgRoot/bootstrap-vcpkg.bat")) {
    Invoke-Checked 'git' @('clone', 'https://github.com/microsoft/vcpkg.git', $vcpkgRoot)
    Invoke-Checked 'git' @('-C', $vcpkgRoot, 'checkout', 'ed403b337098c6dab8fbdf4dfdba9ec89612eb27')
}
if (!(Test-Path "$vcpkgRoot/vcpkg.exe")) {
    Invoke-Checked "$vcpkgRoot/bootstrap-vcpkg.bat" @('-disableMetrics')
}
$env:VCPKG_DEFAULT_BINARY_CACHE = Join-Path $PSScriptRoot '.tools/binary-cache'
$env:VCPKG_DOWNLOADS = Join-Path $PSScriptRoot '.tools/downloads'
New-Item -ItemType Directory -Force $env:VCPKG_DEFAULT_BINARY_CACHE | Out-Null
Invoke-Checked "$vcpkgRoot/vcpkg.exe" @('install', 'leveldb[snappy,zstd]', 'curl', 'openssl', '--triplet', 'x64-windows-static', '--disable-metrics', '--recurse')

Invoke-Checked $cmake @('-S', 'cpp', '-B', 'cpp/build', '-G', 'Visual Studio 17 2022', '-A', 'x64',
    "-DCMAKE_GENERATOR_INSTANCE=$vsPath",
    "-DCMAKE_TOOLCHAIN_FILE=$vcpkgRoot/scripts/buildsystems/vcpkg.cmake",
    '-DVCPKG_TARGET_TRIPLET=x64-windows-static',
    '-DCMAKE_MSVC_RUNTIME_LIBRARY=MultiThreaded$<$<CONFIG:Debug>:Debug>')
Invoke-Checked $cmake @('--build', 'cpp/build', '--config', $Configuration, '--parallel')
Write-Host "Executables: $PSScriptRoot/cpp/build/$Configuration"
