param([string]$TestPath = "tests")
$ErrorActionPreference = "Stop"
$original = $env:N8N_PORT, $env:MAIL_PORT, $env:DASHBOARD_PORT, $env:STACK_INSPECTION
Push-Location (Split-Path $PSScriptRoot)
try {
    $env:N8N_PORT = "0"
    $env:MAIL_PORT = "0"
    $env:DASHBOARD_PORT = "0"
    $project = @("compose", "-f", "compose.yaml", "-p", "agencyflow-test", "--profile", "test")

    function Invoke-TestCompose {
        docker @project @args
        if ($LASTEXITCODE) { exit $LASTEXITCODE }
    }

    $config = Invoke-TestCompose config --format json | ConvertFrom-Json
    Invoke-TestCompose up -d --build --wait --wait-timeout 180
    $ids = Invoke-TestCompose ps -q
    $containers = docker inspect $ids | ConvertFrom-Json
    if ($LASTEXITCODE) { exit $LASTEXITCODE }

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
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
    if ($internal -ne "true") { $routes += $config.networks.default.name }
    $env:STACK_INSPECTION = @{ health = $health; hosts = $hosts; external_routes = $routes } | ConvertTo-Json -Compress
    Invoke-TestCompose exec -T -e STACK_INSPECTION runner python -m pytest -p no:cacheprovider -q $TestPath

} finally {
    $env:N8N_PORT, $env:MAIL_PORT, $env:DASHBOARD_PORT, $env:STACK_INSPECTION = $original
    Pop-Location
}
