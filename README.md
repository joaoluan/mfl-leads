# mfl-leads

Esteira local de leads do MyFoodLink. Ver `docs/SPEC.md`.

## Uso

    uv sync
    make seed CSV=contatos.csv   # colunas: nome,telefone,categoria,bairro
    make export                  # data/export/leads-<data>.csv
    make test

Banco em `db/leads.db` (ou `MFL_DB`), logs em `logs/<job>.jsonl` (ou `MFL_LOGS`).

## WhatsApp (Evolution, só leitura)

    docker compose up -d                 # Evolution + Postgres (segredos no .env, ver .env.example)
    systemctl --user start mfl-webhook   # receptor (ops/mfl-webhook.service)
    uv run mfl evo-conectar              # abre o QR; ler em Aparelhos conectados
    uv run mfl evo-status
    uv run mfl grupos                    # nomes e tamanhos
    uv run mfl grupo-importar "Nome exato do grupo"

A Evolution não grava mensagens. O webhook só grava as de números que já são lead
(envio vira toque, resposta vira reply com sugestão de classificação, "SAIR" vira opt-out permanente).
Firewall: `sudo ufw allow in on mfl-evo to 172.31.250.1 port 8001 proto tcp`.

## UI

    systemctl --user start mfl-ui        # http://127.0.0.1:8000 (ops/mfl-ui.service)
    uv run mfl marcar 51999990000 cliente

Telas: fila do dia, ficha (/lead/<id>), respostas, painel e config (tetos, pesos e textos em `cfg/`).

## Rotina noturna

Timer das **00h00** (`mfl maps-noturno`): Maps por bairro, até 20 bairros, sem iniciar bairro novo depois das 04h.
Instagram roda às 04h e score/backup às 05h. O iFood não é raspado: "vende no iFood" vem dos links e menções no Maps/Instagram.

O CNPJ consulta a publicação do mês às 23h. Se ainda não saiu, mantém a última base importada e tenta no dia seguinte.
Quando sair, retoma downloads parciais e reutiliza ZIPs completos; só apaga os ZIPs após importar o mês e recalcular o score.
Para aplicar o recorte atual ao Parquet que já está no disco, sem baixar nada, use `uv run mfl cnpj-icp`.
Na carga mensal, registros CNPJ alterados são atualizados; campos corrigidos manualmente são preservados.
