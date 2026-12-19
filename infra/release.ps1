$ErrorActionPreference = "Stop"
$project = "agencyflow-release-" + [guid]::NewGuid().ToString("N")
Push-Location (Split-Path $PSScriptRoot)
try {
    & ./infra/test.ps1 tests/test_release.py -ReleaseProject $project
} catch {
    # Whitelist diagnostics. Never persist raw URLs, payloads or environment values.
    docker compose -f compose.yaml -p $project --profile test ps -a --format "{{.Service}} {{.State}} {{.Health}} {{.ExitCode}}" |
        Set-Content release-failure.log
    docker compose -f compose.yaml -p $project --profile test logs --no-color --tail 200 |
        ForEach-Object {
            if ($_ -match "^([a-z0-9-]+)\s+\|.*HTTP/[0-9.]+'?\x22? ([45][0-9]{2}) ") {
                "$($Matches[1]) HTTP $($Matches[2])"
            } elseif ($_ -match "^([a-z0-9-]+)\s+\|.*\b(ERROR|FATAL|Exception|Traceback)\b") {
                "$($Matches[1]) $($Matches[2])"
            }
        } | Add-Content release-failure.log
    throw
} finally {
    docker compose -f compose.yaml -p $project --profile test down --volumes --rmi local
    Pop-Location
    if ($LASTEXITCODE) { throw "Release project cleanup failed" }
}
