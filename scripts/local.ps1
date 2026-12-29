$root = Split-Path $PSScriptRoot -Parent
if (Test-Path "$root/.tools/node-v24.14.0-win-x64") {
  $env:Path = "$root\.tools\node-v24.14.0-win-x64;$env:Path"
  $env:UV_PYTHON_INSTALL_DIR = "$root\.tools\python"
  $env:PLAYWRIGHT_BROWSERS_PATH = "$root\.tools\browsers"
}
$env:PYTHONUTF8 = '1'
