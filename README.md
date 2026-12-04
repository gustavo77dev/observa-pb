# Observa PB — Portal de Auditoria Municipal

Aplicação web responsiva para consulta da base municipal, planejamento de visitas, conferência dos seis indicadores, registro de evidências textuais e acompanhamento de divergências.

## Funcionalidades

- Login individual, com criação do primeiro administrador na configuração inicial.
- Perfis de administrador e auditor. O auditor consulta e edita suas próprias auditorias; o administrador visualiza todos os registros, importa/atualiza a base e gerencia os usuários.
- Importação CSV com detecção de separador `;` ou `,`, cabeçalhos em português, números decimais com vírgula e campos vazios/hífen.
- Atualização dos municípios existentes e inclusão de novos registros.
- Consulta dos scores geral e por indicador, com posição do ranking importada e preservada.
- Visita com data, objetivo, observações gerais, foco de análise baixo/médio/alto, resultado da conferência, constatação, evidência/fonte e encaminhamento por indicador.
- O score na base é gravado como fotografia do valor existente no momento da visita.
- Painel, filtros de auditoria, exportação CSV, backup JSON e trilha de atividades.
- SQLite no modo local e PostgreSQL 19 no Docker Compose para uso centralizado pela equipe.

## Rodar localmente (modo de teste)

Requer Python 3.10 ou superior.

```bash
cd observa_pb_sistema
python -m venv .venv
# Windows PowerShell:
.venv\\Scripts\\Activate.ps1
# macOS/Linux:
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app:app --reload --host 127.0.0.1 --port 8000
```

Abra `http://127.0.0.1:8000`. Na primeira abertura, crie o usuário administrador. O banco SQLite fica em `instance/observa_pb.db`.

## Uso com a equipe (PostgreSQL 19 / Docker)

1. Instale Docker e Docker Compose no servidor. O projeto utiliza a imagem oficial `postgres:19-alpine3.24`.
2. Copie `.env.example` para `.env`.
3. Troque `SECRET_KEY` e `POSTGRES_PASSWORD` por valores fortes e exclusivos (não use os exemplos).
4. Mantenha `COOKIE_SECURE=1` quando usar Tailscale Serve ou Cloudflare Tunnel com HTTPS.
5. A porta da aplicação é vinculada a `127.0.0.1` no host: não abra a porta 8000 no roteador nem publique 5432. Use um proxy/túnel HTTPS para os acessos.
6. O PostgreSQL 19 utiliza `PGDATA=/var/lib/postgresql/19/docker` e volume persistente em `/var/lib/postgresql`. O volume deste projeto chama-se `observa_db19` para não reutilizar acidentalmente um volume criado por PostgreSQL 16 ou anterior.
7. Inicie:

```bash
docker compose up -d --build
```

Acesse a URL HTTPS gerada pelo Tailscale Serve ou pelo Cloudflare Tunnel para criar o primeiro administrador. Para conferir a versão, execute `docker compose exec db psql -U observa -d observa_pb -c "SELECT version();"`. O acesso direto por IP e HTTP não é habilitado no perfil de implantação segura.

## Formato do CSV

Uma linha por município. Colunas aceitas no modelo:

```csv
município;score geral;score saúde;score educação;score economia;score meio ambiente;score ods;score segurança
```

A coluna `município` é obrigatória. Deve haver ao menos uma coluna de pontuação. Se `score geral` não for fornecido, o sistema calcula uma média ponderada dos scores presentes, renormalizando os pesos disponíveis para aquela linha. Scores fornecidos pela base não são recalculados. Campos vazios ou com `-` são tratados como ausentes.

Pesos: Saúde 25%; Educação 25%; Economia 13%; Meio ambiente 12%; ODS 10%; Segurança 15%. A prioridade escolhida para a visita não modifica esses pesos.

## Segurança e limites da versão

- Senhas são armazenadas com PBKDF2-HMAC-SHA256 e sal aleatório; não há senha padrão.
- Sessões assinadas, cookie HttpOnly/SameSite Lax e verificação CSRF nas operações de escrita.
- A aplicação registra eventos operacionais e restringe as auditorias de cada auditor ao próprio usuário.
- O protótipo registra evidências como texto, referência ou URL. Upload/armazenamento de fotografias e documentos ainda precisa ser implementado para um fluxo documental completo.
- Para produção, utilize HTTPS, segredos fortes, backups testados, monitoramento e política institucional de retenção de dados. Faça revisão de segurança e adequação à LGPD antes de abrir o acesso externo.
- A importação é restrita ao administrador e atualiza os scores dos municípios com base nas colunas encontradas no CSV. Faça backup antes de substituir a base.

## Estrutura

- `app.py` — API FastAPI, autenticação, regras e persistência SQLAlchemy.
- `templates/index.html` — página inicial.
- `static/styles.css` — layout responsivo.
- `static/app.js` — interface e integração com a API.
- `instance/` — banco SQLite local (não versionar nem compartilhar publicamente).
- `docker-compose.yml` / `Dockerfile` — execução com PostgreSQL.

## Carga direta da base enviada (223 municípios)

O pacote contém o CSV recebido em `dados/base_municipal_paraiba.csv` e um arquivo SQL idempotente em `carga_municipios_postgresql19.sql`. Ele grava diretamente no PostgreSQL 19, preservando o ranking e os sete scores. A operação atualiza municípios já existentes pelo nome exato, cria os ausentes e não apaga municípios nem auditorias.

Depois de iniciar os containers (`docker compose up -d --build`), abra PowerShell nesta pasta e execute:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force
.\IMPORTAR_BASE_POSTGRES19.ps1
```

O script copia o arquivo SQL para o container `db` e o executa com `psql` diretamente no banco `observa_pb`. Não é necessário instalar o `psql` no Windows nem informar usuário/senha manualmente, pois a rotina usa as credenciais do serviço PostgreSQL no Docker Compose.

Para conferir o resultado:

```powershell
docker compose exec db psql -U observa -d observa_pb -c "SELECT COUNT(*) AS municipios, MIN(ranking_position) AS primeira_posicao, MAX(ranking_position) AS ultima_posicao FROM municipalities WHERE ranking_position BETWEEN 1 AND 223;"
docker compose exec db psql -U observa -d observa_pb -c "SELECT ranking_position, name, score_general, score_saude, score_educacao, score_economia, score_meio_ambiente, score_ods, score_seguranca FROM municipalities ORDER BY ranking_position LIMIT 10;"
```

O arquivo original contém 223 municípios, ranking de 1 a 223 e as sete pontuações preenchidas. O `Score Geral` não é recalculado: tanto ele quanto os seis indicadores são gravados como vieram no CSV, convertendo a vírgula decimal em ponto numérico. A coluna `Ranking` é preservada em `municipalities.ranking_position` e a tela Municípios é ordenada por essa posição.

A carga pode ser executada novamente: o `ON CONFLICT (name) DO UPDATE` atualiza os registros correspondentes em vez de duplicá-los. A transação é integral; se uma instrução falhar, as alterações da carga não são confirmadas. O SQL não apaga municípios nem auditorias que já estejam no banco.

Faça backup do banco antes da primeira execução caso ele já contenha dados importantes.
