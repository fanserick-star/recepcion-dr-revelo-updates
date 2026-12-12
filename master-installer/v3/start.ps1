param([Parameter(Mandatory=$true)][string]$PackageDir)
$ErrorActionPreference='Stop'
$env:DR_REVELO_PACKAGE_DIR=$PackageDir
[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12
$root=Join-Path $env:ProgramData 'DrReveloRuntime'
$python=Join-Path $root 'Python312\python.exe'
try {
  New-Item -ItemType Directory -Force $root | Out-Null
  if (!(Test-Path $python)) {
    $tmp=Join-Path $env:TEMP ('drrevelo-python-'+[guid]::NewGuid()+'.exe')
    try {
      Invoke-WebRequest -UseBasicParsing 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe' -OutFile $tmp -TimeoutSec 240
      $sig=Get-AuthenticodeSignature $tmp
      if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Python Software Foundation') {throw 'Firma de Python inválida'}
      $target=Split-Path $python
      $p=Start-Process $tmp -ArgumentList @('/quiet','InstallAllUsers=1','PrependPath=0','Include_test=0','Include_tcltk=1',('TargetDir="'+$target+'"')) -Wait -PassThru
      if ($p.ExitCode -notin @(0,3010) -or !(Test-Path $python)) {throw 'No se instaló Python'}
    } finally {Remove-Item $tmp -Force -ErrorAction SilentlyContinue}
  }
  $venv=Join-Path $root 'RecoveryV3'
  if (!(Test-Path (Join-Path $venv 'Scripts\python.exe'))) { & $python -m venv $venv; if($LASTEXITCODE){throw 'Entorno de recuperación no disponible'} }
  $vp=Join-Path $venv 'Scripts\python.exe'
  & $vp -m pip install --disable-pip-version-check 'python-dotenv>=1,<2'
  if($LASTEXITCODE){throw 'Dependencias de recuperación no disponibles'}
  # Python's venv pythonw is the GUI entry; wait before Inno deletes temporary scripts.
  $p=Start-Process (Join-Path $venv 'Scripts\pythonw.exe') -ArgumentList ('"'+(Join-Path $PSScriptRoot 'recovery.py')+'"') -Wait -PassThru
  exit $p.ExitCode
} catch {
  Add-Type -AssemblyName System.Windows.Forms
  [System.Windows.Forms.MessageBox]::Show('No se pudo preparar el centro de recuperación. No se borraron las bases de datos.','Consultorio Dr. Revelo') | Out-Null
  exit 1
}
