# Carga direta da base municipal no PostgreSQL 19

## O que será carregado

O CSV `dados/base_municipal_paraiba.csv` contém 223 municípios, nomes únicos, posições de ranking de 1 a 223 e sete colunas de pontuação: Score Geral, Saúde, Educação, Economia, Meio Ambiente, ODS e Segurança. Todas as pontuações estão preenchidas e dentro do intervalo de 0 a 100.

A carga preserva o ranking na coluna `municipalities.ranking_position` e grava os valores recebidos sem recalcular o Score Geral. A aplicação foi ajustada para exibir a posição do ranking na tela Municípios e ordenar a lista por essa posição.

## Antes de carregar

1. Extraia o pacote e abra PowerShell na pasta `observa_pb_sistema`.
2. Configure o `.env` com segredos próprios.
3. Inicie o PostgreSQL 19 e a aplicação: `docker compose up -d --build`.
4. Se o banco já tiver informações importantes, faça backup antes da carga.

## Executar a carga direta

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force
.\IMPORTAR_BASE_POSTGRES19.ps1
```

O PowerShell copia `carga_municipios_postgresql19.sql` para o container `db` e executa `psql` dentro do próprio container. A rotina não passa pela tela de importação nem depende de sessão de administrador; ela escreve diretamente na base `observa_pb`.

## Conferir

```powershell
docker compose exec db psql -U observa -d observa_pb -c "SELECT COUNT(*) AS municipios, MIN(ranking_position) AS primeira_posicao, MAX(ranking_position) AS ultima_posicao FROM municipalities WHERE ranking_position BETWEEN 1 AND 223;"

docker compose exec db psql -U observa -d observa_pb -c "SELECT ranking_position, name, score_general, score_saude, score_educacao, score_economia, score_meio_ambiente, score_ods, score_seguranca FROM municipalities ORDER BY ranking_position LIMIT 10;"
```

O resultado esperado na primeira consulta é 223 registros classificados, primeira posição 1 e última posição 223. Se o banco contiver municípios de outra base fora dessas posições, o total geral poderá ser maior.

## Segurança e repetição

- O SQL abre uma transação, atualiza por `name` com `ON CONFLICT` e confirma as alterações somente ao final.
- A carga pode ser repetida; os 223 nomes correspondentes são atualizados e não duplicados.
- A carga não apaga municípios nem auditorias existentes.
- Um evento `carga_direta_postgresql` é adicionado à trilha de atividades.
- O banco PostgreSQL não precisa ter a porta 5432 publicada no Windows; o comando roda internamente no container.
- O CSV contém os scores agregados por dimensão. Não contém os subindicadores, fotografias, documentos nem observações de visitas.
