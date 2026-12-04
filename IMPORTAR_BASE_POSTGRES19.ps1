$ErrorActionPreference = 'Stop'
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Push-Location $ProjectDir
try {
    $SqlPath = Join-Path $ProjectDir 'carga_municipios_postgresql19.sql'
    if (-not (Test-Path $SqlPath)) { throw "Arquivo SQL não encontrado: $SqlPath" }

    $DbContainer = (& docker compose ps -q db).Trim()
    if ($LASTEXITCODE -ne 0 -or -not $DbContainer) {
        throw 'Container do PostgreSQL não encontrado. Inicie primeiro com: docker compose up -d --build'
    }

    $AppContainer = (& docker compose ps -q app).Trim()
    if ($LASTEXITCODE -ne 0 -or -not $AppContainer) {
        throw 'Container da aplicação não encontrado. Inicie primeiro com: docker compose up -d --build'
    }

    Write-Host 'Copiando o arquivo SQL para o container do PostgreSQL 19...' -ForegroundColor Cyan
    & docker cp $SqlPath "${DbContainer}:/tmp/carga_municipios_postgresql19.sql"
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao copiar o arquivo SQL para o container do banco.' }

    Write-Host 'Executando a carga diretamente no PostgreSQL 19...' -ForegroundColor Cyan
    & docker compose exec -T db psql -v ON_ERROR_STOP=1 -U observa -d observa_pb -f /tmp/carga_municipios_postgresql19.sql
    if ($LASTEXITCODE -ne 0) { throw 'A carga falhou. O PostgreSQL cancelou a transação; verifique a mensagem acima.' }

    Write-Host 'Carga concluída. Os municípios e pontuações já estão no PostgreSQL.' -ForegroundColor Green
}
finally {
    Pop-Location
}
