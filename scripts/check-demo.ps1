# Check the demo before an interview: asks 5 test questions through the full pipeline.
#   powershell -ExecutionPolicy Bypass -File scripts\check-demo.ps1
Set-Location (Split-Path $PSScriptRoot -Parent)
uv run python -m eval.smoke
