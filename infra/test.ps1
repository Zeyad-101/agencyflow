param([string]$TestPath = "tests", [string]$ReleaseProject)
if ($TestPath -eq "tests/test_release.py" -and !$ReleaseProject) {
    & "$PSScriptRoot/release.ps1"
    return
}
$ErrorActionPreference = "Stop"
$original = $env:N8N_PORT, $env:MAIL_PORT, $env:DASHBOARD_PORT, $env:STACK_INSPECTION
Push-Location (Split-Path $PSScriptRoot)
try {
    $env:N8N_PORT = "0"
    $env:MAIL_PORT = "0"
    $env:DASHBOARD_PORT = "0"
    $project = @("compose", "-f", "compose.yaml", "-p", "agencyflow-test", "--profile", "test")

    $targets = @($TestPath, "--ignore=tests/test_release.py")
    if ($ReleaseProject) {
        if ($ReleaseProject -notmatch "^agencyflow-release-[a-f0-9]{32}$") { throw "Invalid project" }
        $project = @("compose", "-f", "compose.yaml", "-f", "infra/release.yaml",
                     "-p", $ReleaseProject, "--profile", "test")
        $targets = @("tests/test_release.py", "tests/test_controls.py::test_walkthrough",
                     "tests/test_onboarding.py::test_validation", "tests/test_enrollment.py::test_enroll_once",
                     "tests/test_triage.py::test_n8n_interested_replay", "tests/test_optout.py::test_unsubscribe_during_retry",
                     "tests/test_recovery.py::test_retry_same_operation_and_checkpoint")
    }

    function Invoke-TestCompose {
        docker @project @args
        if ($LASTEXITCODE) { throw "Docker failed with exit code $LASTEXITCODE" }
    }

    $config = Invoke-TestCompose config --format json | ConvertFrom-Json
    Invoke-TestCompose up -d --build --wait --wait-timeout 180
    $ids = Invoke-TestCompose ps -q
    $containers = docker inspect $ids | ConvertFrom-Json
    if ($LASTEXITCODE) { throw "Docker failed with exit code $LASTEXITCODE" }

    # Forward only health, published addresses and routable network names.
    $health = @{}
    $hosts = @()
    $routes = @()
    foreach ($container in $containers) {
        $service = $container.Config.Labels.'com.docker.compose.service'
        $health[$service] = $container.State.Health.Status
        foreach ($port in $container.NetworkSettings.Ports.PSObject.Properties) {
            foreach ($binding in $port.Value) {
                $hosts += $binding.HostIp
            }
        }
        foreach ($network in $container.NetworkSettings.Networks.PSObject.Properties.Name) {
            if ($service -eq "proxy" -and $network -eq $config.networks.ingress.name) {
                # The proxy removes its default route before listening.
                $defaultRoute = Invoke-TestCompose exec -T proxy ip route show | Select-String "^default"
                if ($defaultRoute) { $routes += $network }
                continue
            }
            if ($network -ne $config.networks.default.name -or !$config.networks.default.internal) {
                $routes += $network
            }
        }
    }
    $internal = docker network inspect $config.networks.default.name --format '{{.Internal}}'
    if ($LASTEXITCODE) { throw "Docker failed with exit code $LASTEXITCODE" }
    if ($internal -ne "true") { $routes += $config.networks.default.name }
    $env:STACK_INSPECTION = @{ health = $health; hosts = $hosts; external_routes = $routes } | ConvertTo-Json -Compress
    Invoke-TestCompose exec -T -e STACK_INSPECTION -e "RELEASE_PROJECT=$ReleaseProject" runner python -m pytest -p no:cacheprovider -q @targets

} finally {
    $env:N8N_PORT, $env:MAIL_PORT, $env:DASHBOARD_PORT, $env:STACK_INSPECTION = $original
    Pop-Location
}
