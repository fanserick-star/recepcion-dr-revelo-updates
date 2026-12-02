# One-time signing setup. Run on a trusted PC with GitHub CLI and Java keytool.
# No private key is committed or printed. Keep an encrypted backup of the key and password.
$ErrorActionPreference = 'Stop'
$repo = 'fanserick-star/recepcion-dr-revelo-updates'
$gh = (Get-Command gh -ErrorAction Stop).Source
$keytool = Get-Command keytool -ErrorAction SilentlyContinue
if ($keytool) { $keytool = $keytool.Source } else {
    $keytool = Join-Path $env:ProgramFiles 'Android\Android Studio\jbr\bin\keytool.exe'
    if (!(Test-Path $keytool)) { throw 'Install Java JDK or Android Studio before continuing.' }
}
& $gh auth status
if ($LASTEXITCODE -ne 0) { throw 'Sign in with gh auth login using your GitHub account.' }
$dir = Join-Path $env:LOCALAPPDATA 'DrReveloTVSigning'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$keystore = Join-Path $dir 'dr-revelo-tv.p12'
$secure = Read-Host 'Permanent keystore password (at least 12 characters; save it securely)' -AsSecureString
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
try {
    $env:TV_STORE_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
    if ($env:TV_STORE_PASSWORD.Length -lt 12) { throw 'Password too short.' }
    if (!(Test-Path $keystore)) {
        & $keytool -genkeypair -keystore $keystore -storetype PKCS12 -storepass:env TV_STORE_PASSWORD -keypass:env TV_STORE_PASSWORD -alias drrevelotv -keyalg RSA -keysize 3072 -validity 10000 -dname 'CN=Dr Revelo TV'
        if ($LASTEXITCODE -ne 0) { throw 'Key generation failed.' }
    }
    & $keytool -list -keystore $keystore -storepass:env TV_STORE_PASSWORD -alias drrevelotv | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Incorrect password or missing alias.' }
    $secrets = @{
        TV_SIGNING_KEYSTORE_B64 = [Convert]::ToBase64String([IO.File]::ReadAllBytes($keystore))
        TV_STORE_PASSWORD = $env:TV_STORE_PASSWORD
        TV_KEY_PASSWORD = $env:TV_STORE_PASSWORD
        TV_KEY_ALIAS = 'drrevelotv'
    }
    foreach ($name in $secrets.Keys) {
        $secrets[$name] | & $gh secret set $name --repo $repo
        if ($LASTEXITCODE -ne 0) { throw "Could not set secret $name. Repository admin access is required." }
    }
    Write-Host 'Signing secrets configured. Keep the local keystore and password in a secure backup.'
} finally {
    Remove-Item Env:TV_STORE_PASSWORD -ErrorAction SilentlyContinue
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
    $secrets = $null
}
