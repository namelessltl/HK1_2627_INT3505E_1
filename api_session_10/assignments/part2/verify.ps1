param(
    [string]$BaseUrl = 'http://127.0.0.1:5000',
    [string]$OutputPath = ''
)

$ErrorActionPreference = 'Stop'
$targetUri = [Uri]$BaseUrl
if ($targetUri.Scheme -notin @('http', 'https') -or $targetUri.Host -notin @('127.0.0.1', 'localhost')) {
    throw 'This lab script accepts a localhost HTTP(S) URL only.'
}
if ([string]::IsNullOrWhiteSpace($env:LAB_PASSWORD)) {
    throw 'Set LAB_PASSWORD in this terminal to the same value used by the server.'
}
$BaseUrl = $BaseUrl.TrimEnd('/')
$evidence = [System.Collections.Generic.List[string]]::new()

function Write-Evidence([string]$Message) {
    $evidence.Add($Message)
    Write-Output $Message
}

function Invoke-LabCurl {
    param([string]$Method, [string]$Path, [string]$Token = '', [string]$Body = '')
    $curlArguments = @('--silent', '--show-error', '--insecure', '--noproxy', '*',
        '--include', '--connect-timeout', '3', '--max-time', '10', '--request', $Method)
    if ($Token) { $curlArguments += @('--header', "Authorization: Bearer $Token") }
    if ($Body) {
        $curlArguments += @('--header', 'Content-Type: application/json', '--data-binary', '@-')
    }
    $curlArguments += "$BaseUrl$Path"
    if ($Body) { $lines = @($Body | & curl.exe @curlArguments) }
    else { $lines = @(& curl.exe @curlArguments) }
    if ($LASTEXITCODE -ne 0) { throw "curl failed for $Method $Path (exit $LASTEXITCODE)." }
    $raw = ($lines -join "`n").Replace("`r", '')
    $separator = $raw.IndexOf("`n`n")
    $statusMatch = [regex]::Match($raw, '^HTTP/\S+\s+(\d{3})')
    if (-not $statusMatch.Success) {
        throw "Unexpected HTTP response for $Method $Path."
    }
    $status = [int]$statusMatch.Groups[1].Value
    if ($separator -ge 0) {
        $headerText = $raw.Substring(0, $separator)
        $responseBody = $raw.Substring($separator + 2)
    } elseif ($status -eq 204) {
        # Native command output can lose the final blank line on an empty 204.
        $headerText = $raw
        $responseBody = ''
    } else {
        throw "Unexpected HTTP response for $Method $Path."
    }
    $headers = @{}
    foreach ($line in ($headerText -split "`n" | Select-Object -Skip 1)) {
        $parts = $line -split ':', 2
        if ($parts.Count -eq 2) { $headers[$parts[0].ToLowerInvariant()] = $parts[1].Trim() }
    }
    [PSCustomObject]@{ Status = $status; Headers = $headers; Body = $responseBody }
}

function Assert-Status($Response, [int]$Expected, [string]$Label) {
    if ($Response.Status -ne $Expected) {
        throw "$Label expected HTTP $Expected, received $($Response.Status). Wait for quotas to reset before rerunning."
    }
    Write-Evidence "PASS $Label -> HTTP $Expected"
}

function Login {
    $body = @{ username = 'student'; password = $env:LAB_PASSWORD } | ConvertTo-Json -Compress
    $response = Invoke-LabCurl -Method POST -Path '/login' -Body $body
    if ($response.Status -ne 200) { throw "Login failed (HTTP $($response.Status))." }
    $access = ($response.Body | ConvertFrom-Json).access_token
    if (-not $access) { throw 'No access token returned.' }
    return $access
}

Write-Evidence ('Assignment part 2 curl evidence - ' + [DateTimeOffset]::Now.ToString('o'))
$protected = Invoke-LabCurl -Method GET -Path '/items'
Assert-Status $protected 401 'missing JWT'
foreach ($header in @('content-security-policy', 'x-content-type-options', 'x-frame-options')) {
    if (-not $protected.Headers.ContainsKey($header)) { throw "Missing security header $header." }
    Write-Evidence "PASS header ${header}: $($protected.Headers[$header])"
}
if ($targetUri.Scheme -eq 'https') {
    if (-not $protected.Headers.ContainsKey('strict-transport-security')) { throw 'Missing HSTS on HTTPS.' }
    Write-Evidence "PASS header strict-transport-security: $($protected.Headers['strict-transport-security'])"
}
Assert-Status (Invoke-LabCurl -Method GET -Path '/items' -Token 'invalid.jwt.token') 401 'invalid JWT'
$accessToken = Login
Write-Evidence 'PASS student authenticated; token and credential values omitted'

$created = Invoke-LabCurl -Method POST -Path '/items' -Token $accessToken -Body '{"name":"assignment book"}'
Assert-Status $created 201 'create item'
$createdItem = $created.Body | ConvertFrom-Json
if ($createdItem.name -ne 'assignment book') { throw 'Incorrect created item.' }
$itemPath = '/items/' + $createdItem.id
Assert-Status (Invoke-LabCurl -Method GET -Path '/items' -Token $accessToken) 200 'list items'
Assert-Status (Invoke-LabCurl -Method GET -Path $itemPath -Token $accessToken) 200 'read item'
$updated = Invoke-LabCurl -Method PUT -Path $itemPath -Token $accessToken -Body '{"name":"updated book"}'
Assert-Status $updated 200 'update item'
if (($updated.Body | ConvertFrom-Json).name -ne 'updated book') { throw 'Item update was not applied.' }
Assert-Status (Invoke-LabCurl -Method POST -Path '/items' -Token $accessToken -Body '{"name":""}') 400 'input validation'
Assert-Status (Invoke-LabCurl -Method DELETE -Path $itemPath -Token $accessToken) 204 'delete item'
Assert-Status (Invoke-LabCurl -Method GET -Path $itemPath -Token $accessToken) 404 'deleted item absent'

$quotaItems = @()
for ($requestNumber = 3; $requestNumber -le 5; $requestNumber++) {
    $response = Invoke-LabCurl -Method POST -Path '/items' -Token $accessToken -Body '{"name":"quota check"}'
    if ($response.Status -ne 201) { throw "POST quota request $requestNumber returned HTTP $($response.Status)." }
    $quotaItems += ($response.Body | ConvertFrom-Json).id
}
Write-Evidence 'PASS POST requests 1-5 within quota (including validation request)'
Assert-Status (Invoke-LabCurl -Method POST -Path '/items' -Token $accessToken -Body '{"name":"limited"}') 429 'POST request 6 rate limited'
foreach ($quotaItem in $quotaItems) {
    $cleanup = Invoke-LabCurl -Method DELETE -Path ('/items/' + $quotaItem) -Token $accessToken
    if ($cleanup.Status -ne 204) { throw 'Cannot clean up quota test item.' }
}
Write-Evidence 'PASS all four protections: authentication, security headers, input validation, rate limit'

if ($OutputPath) {
    if (-not [IO.Path]::IsPathRooted($OutputPath)) { $OutputPath = Join-Path (Get-Location).Path $OutputPath }
    $directory = [IO.Path]::GetDirectoryName($OutputPath)
    [IO.Directory]::CreateDirectory($directory) | Out-Null
    [IO.File]::WriteAllLines($OutputPath, $evidence, [Text.UTF8Encoding]::new($false))
    Write-Output "Evidence saved: $OutputPath"
}
