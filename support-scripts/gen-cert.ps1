<#
  Generates a self-signed certificate + private key in PEM format for nginx.
  Usage:
    .\gen-cert.ps1                      # auto-detects this PC's LAN IP
    .\gen-cert.ps1 192.168.1.42         # specific IP
    .\gen-cert.ps1 192.168.1.42,10.0.0.5 -OutDir ..\nginx\conf\ssl
  localhost and 127.0.0.1 are always included.
#>
param(
    [string[]]$IpAddress,
    [string]$OutDir   = "nginx\conf\ssl",
    [string]$CertName = "cert.pem",
    [string]$KeyName  = "key.pem",
    [int]$Days        = 825
)

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Core
Add-Type -AssemblyName System.Net.Primitives -ErrorAction SilentlyContinue

# --- Pick IPs: given ones, or auto-detect the LAN IPv4 address(es) ---
if (-not $IpAddress) {
    $IpAddress = Get-NetIPAddress -AddressFamily IPv4 |
        Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" -and $_.PrefixOrigin -in "Dhcp","Manual" } |
        Select-Object -ExpandProperty IPAddress
    if (-not $IpAddress) { throw "Couldn't detect a LAN IP. Pass one explicitly: .\gen-cert.ps1 192.168.x.y" }
    Write-Host "Detected IP(s): $($IpAddress -join ', ')"
}
$allIps = @("127.0.0.1") + $IpAddress | Select-Object -Unique

# --- Create an exportable 2048-bit RSA key ---
$keyParams = New-Object System.Security.Cryptography.CngKeyCreationParameters
$keyParams.ExportPolicy = [System.Security.Cryptography.CngExportPolicies]::AllowPlaintextExport
$keyParams.Parameters.Add((New-Object System.Security.Cryptography.CngProperty(
    "Length", [BitConverter]::GetBytes(2048), [System.Security.Cryptography.CngPropertyOptions]::None)))
$cngKey = [System.Security.Cryptography.CngKey]::Create([System.Security.Cryptography.CngAlgorithm]::Rsa, [NullString]::Value, $keyParams)
$rsa = New-Object System.Security.Cryptography.RSACng($cngKey)

# --- Build the certificate request ---
$req = New-Object System.Security.Cryptography.X509Certificates.CertificateRequest(
    "CN=$($IpAddress[0])", $rsa,
    [System.Security.Cryptography.HashAlgorithmName]::SHA256,
    [System.Security.Cryptography.RSASignaturePadding]::Pkcs1)

# Subject Alternative Names (this is what browsers actually check)
$san = New-Object System.Security.Cryptography.X509Certificates.SubjectAlternativeNameBuilder
$san.AddDnsName("localhost")
foreach ($ip in $allIps) { $san.AddIpAddress([System.Net.IPAddress]::Parse($ip)) }
$req.CertificateExtensions.Add($san.Build())

$req.CertificateExtensions.Add((New-Object System.Security.Cryptography.X509Certificates.X509BasicConstraintsExtension($false, $false, 0, $true)))
$req.CertificateExtensions.Add((New-Object System.Security.Cryptography.X509Certificates.X509KeyUsageExtension(
    ([System.Security.Cryptography.X509Certificates.X509KeyUsageFlags]::DigitalSignature -bor
     [System.Security.Cryptography.X509Certificates.X509KeyUsageFlags]::KeyEncipherment), $true)))
$eku = New-Object System.Security.Cryptography.OidCollection
[void]$eku.Add((New-Object System.Security.Cryptography.Oid("1.3.6.1.5.5.7.3.1")))   # serverAuth
$req.CertificateExtensions.Add((New-Object System.Security.Cryptography.X509Certificates.X509EnhancedKeyUsageExtension($eku, $false)))

$cert = $req.CreateSelfSigned([DateTimeOffset]::Now.AddDays(-1), [DateTimeOffset]::Now.AddDays($Days))

# --- PEM helpers ---
function ConvertTo-Pem([byte[]]$bytes, [string]$label) {
    $b64 = [Convert]::ToBase64String($bytes)
    $lines = for ($i = 0; $i -lt $b64.Length; $i += 64) { $b64.Substring($i, [Math]::Min(64, $b64.Length - $i)) }
    "-----BEGIN $label-----`n" + ($lines -join "`n") + "`n-----END $label-----`n"
}

$certPem = ConvertTo-Pem $cert.RawData "CERTIFICATE"
$keyPem  = ConvertTo-Pem ($cngKey.Export([System.Security.Cryptography.CngKeyBlobFormat]::Pkcs8PrivateBlob)) "PRIVATE KEY"

# --- Write files (ASCII, no BOM, so nginx/OpenSSL is happy) ---
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$outFull  = (Resolve-Path $OutDir).Path
$certPath = Join-Path $outFull $CertName
$keyPath  = Join-Path $outFull $KeyName
[IO.File]::WriteAllText($certPath, $certPem, [Text.Encoding]::ASCII)
[IO.File]::WriteAllText($keyPath,  $keyPem,  [Text.Encoding]::ASCII)

Write-Host "`nDone. Valid for: localhost, $($allIps -join ', ')"
Write-Host "  Certificate: $certPath"
Write-Host "  Private key: $keyPath"
Write-Host "Expires: $($cert.NotAfter)"