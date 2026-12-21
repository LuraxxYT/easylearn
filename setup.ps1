$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path "E:\\")) { throw "The master requires an E: drive for VM storage." }
New-Item -ItemType Directory -Force -Path "E:\\EasyLearn\\VMs" | Out-Null
if (-not (Get-Command py -ErrorAction SilentlyContinue)) { throw "Python 3.11+ is required." }
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not $env:EL_ADMIN_PASSWORD) { throw "Set EL_ADMIN_PASSWORD in the service environment before starting." }
if (-not $env:EL_APP_SECRET -or $env:EL_APP_SECRET.Length -lt 32) { throw "Set EL_APP_SECRET to a unique secret of at least 32 characters." }
.\.venv\Scripts\python.exe -m uvicorn easylearn.main:app --host 0.0.0.0 --port 8000
