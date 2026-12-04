# Guia de implantação — Observa PB com PostgreSQL 19

## O que foi adaptado

O `docker-compose.yml` utiliza a imagem oficial `postgres:19-alpine3.24`.

No PostgreSQL 18 e posteriores, a imagem oficial mudou o caminho padrão de dados: `PGDATA` passa a ser específico da versão e o volume persistente deve ser montado em `/var/lib/postgresql`. Por isso, esta configuração usa:

- `PGDATA=/var/lib/postgresql/19/docker`
- volume Docker `observa_db19:/var/lib/postgresql`
- banco `observa_pb`, usuário `observa`
- porta 5432 disponível somente na rede interna do Docker
- aplicação publicada apenas em `127.0.0.1:8000` no computador servidor

A instalação PostgreSQL 19 que já existe no Windows é independente do PostgreSQL 19 executado pelo Docker. Ela não será removida, sobrescrita nem utilizada automaticamente pela aplicação. Como a porta 5432 do container não é publicada no Windows, em regra não há conflito com o serviço local.

## 1. Preparar o ambiente

1. Extraia o ZIP e abra a pasta `observa_pb_sistema`.
2. Abra PowerShell nessa pasta.
3. Confira Docker e Compose:

```powershell
docker version
docker compose version
```

4. Crie o arquivo de ambiente:

```powershell
Copy-Item .env.example .env
notepad .env
```

5. Gere dois segredos diferentes:

```powershell
$rng = [Security.Cryptography.RandomNumberGenerator]::Create()
$b1 = New-Object byte[] 48
$rng.GetBytes($b1)
$secret = ([BitConverter]::ToString($b1)).Replace('-', '')
$b2 = New-Object byte[] 32
$rng.GetBytes($b2)
$password = ([BitConverter]::ToString($b2)).Replace('-', '')
$rng.Dispose()
"SECRET_KEY=$secret"
"POSTGRES_PASSWORD=$password"
```

Copie os resultados para `.env`, substituindo os valores ilustrativos. Mantenha:

```env
COOKIE_SECURE=1
PORT=8000
```

Não compartilhe o `.env`, não o envie por e-mail e não o coloque em repositórios.

## 2. Iniciar PostgreSQL 19 e Observa PB

Ainda na pasta do `docker-compose.yml`, execute:

```powershell
docker compose config --quiet
docker compose pull db
docker compose up -d --build
docker compose ps
```

A primeira execução baixa a imagem do PostgreSQL 19, cria o volume `observa_db19`, inicializa o banco e inicia a aplicação. A aplicação cria suas tabelas na inicialização.

Consulte os logs:

```powershell
docker compose logs --tail=100 db
docker compose logs --tail=100 app
```

Confira a versão real em execução:

```powershell
docker compose exec db psql -U observa -d observa_pb -c "SELECT version();"
```

O resultado deve começar com `PostgreSQL 19`.

Acesse o sistema por meio do endereço HTTPS escolhido (Tailscale Serve ou Cloudflare Tunnel) e crie o primeiro administrador.

## 3. Importante: já havia iniciado o projeto anterior com PostgreSQL 16?

**Não reutilize diretamente o volume de dados do PostgreSQL 16 no PostgreSQL 19.** Os arquivos de dados de versões principais diferentes não são intercambiáveis. Esta versão usa deliberadamente o volume novo `observa_db19`, mantendo eventual volume antigo `observa_db` intacto.

### Caso ainda não tenha cadastrado dados no PostgreSQL 16

Basta usar este pacote atualizado. Não é necessário migrar nada.

### Caso já tenha dados no PostgreSQL 16

Faça uma cópia lógica antes de trocar a versão. Na pasta do projeto antigo (o `docker-compose.yml` que usava `postgres:16-alpine`), execute:

```powershell
cmd /c "docker compose exec -T db pg_dump -U observa -d observa_pb -Fc > backup_observa_pb_pg16.dump"
```

Confirme que `backup_observa_pb_pg16.dump` foi criado e tem tamanho maior que zero. Copie esse arquivo para a pasta do projeto novo. Não apague o volume antigo e não execute `docker compose down -v`.

No projeto novo, configure o `.env` e inicie os serviços:

```powershell
docker compose up -d --build
docker compose ps
```

Pare temporariamente a aplicação para evitar acesso durante a restauração:

```powershell
docker compose stop app
```

Restaure o backup no banco PostgreSQL 19 recém-criado:

```powershell
cmd /c "docker compose exec -T db pg_restore -U observa -d observa_pb --clean --if-exists --no-owner --no-privileges --exit-on-error < backup_observa_pb_pg16.dump"
```

Depois, inicie a aplicação:

```powershell
docker compose start app
docker compose logs --tail=100 app
```

Confira a versão e acesse o sistema para verificar usuários, municípios e auditorias. Mantenha o backup e o volume antigo até validar a migração e testar uma nova cópia de segurança. Em caso de erro no `pg_restore`, não apague os dados antigos; guarde a mensagem de erro para diagnóstico.

## 4. Acesso remoto

A aplicação escuta no host somente em `127.0.0.1:8000`. Não abra nem encaminhe as portas 8000 ou 5432 no roteador.

### Tailscale Serve

Com Tailscale instalado e conectado no computador servidor, MagicDNS e HTTPS Certificates habilitados e políticas de acesso definidas:

```powershell
tailscale serve --bg 8000
tailscale serve status
```

Compartilhe o endereço HTTPS apenas com os auditores autorizados. Todos os dispositivos precisam estar conectados à rede Tailscale.

### Cloudflare Tunnel + Access

Com aprovação da TI e domínio configurado, crie primeiro uma política Cloudflare Access restrita aos e-mails/provedor institucional. Em seguida, crie um túnel e uma rota de aplicação apontando para `http://localhost:8000`. Teste em janela anônima e confirme que a autenticação Access aparece antes da página de login do Observa PB. Não publique uma rota sem política de autorização e não abra portas de entrada no roteador.

## 5. Operação, backup e segurança

Estado e logs:

```powershell
docker compose ps
docker compose logs --tail=100 db
docker compose logs --tail=100 app
```

Reiniciar sem apagar os dados:

```powershell
docker compose restart
```

Backup PostgreSQL:

```powershell
cmd /c "docker compose exec -T db pg_dump -U observa -d observa_pb > backup_observa_pb.sql"
```

Guarde o backup fora do computador servidor e teste periodicamente a restauração em ambiente separado. Não use `docker compose down -v` como rotina: isso remove volumes persistentes e pode apagar o banco.

- Não exponha a porta 5432.
- Não compartilhe contas de auditor.
- Restrinja o acesso remoto com identidade individual e política de menor privilégio.
- Mantenha Windows, Docker, imagem PostgreSQL e dependências atualizados.
- Configure o computador para não suspender enquanto atuar como servidor e utilize nobreak quando possível.
- Antes de produção, faça revisão de segurança, política de retenção, análise LGPD e aprovação da TI.
