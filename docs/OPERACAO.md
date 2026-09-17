# AutoBox 11 — operação local

Guia operacional em pt-BR para subir, parar, atualizar, fazer backup e restaurar a AutoBox 11.  
Powered by Turnfy (créditos legais em `LICENSE` e documentos de especificação — fora da interface).

## Pré-requisitos

- Python 3.13 (recomendado: `py -3.13`)
- PostgreSQL 16 para ambiente próximo de produção (SQLite só para desenvolvimento/testes locais)
- Docker Compose opcional (caminho Linux/containers abaixo); **não verificado nesta máquina Windows atual**

Variáveis de ambiente: copie `.env.example` para `.env` e preencha. **Não versionar `.env`.**  
Campos relevantes: `SECRET_KEY`, `DATABASE_URL`, `APP_BASE_URL`, `TRUST_PROXY`, `AUTOBOX_ADMIN_EMAIL`, `AUTOBOX_ADMIN_PASSWORD`.

### Proxy e hosts confiáveis

- `TRUST_PROXY=false` (padrão): a aplicação **não** aplica `ProxyFix` e **não** confia em `X-Forwarded-*` / `X-Forwarded-Host`.
- `TRUST_PROXY=true`: use somente atrás de um proxy reverso confiável. Configure `APP_BASE_URL` com o host público esperado (ex.: `https://oficina.exemplo.com`). Redirects same-origin aceitam esse host e o `Host` visto pela aplicação após o proxy.

---

## Windows sem Docker

```powershell
# Ambiente
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Schema (PostgreSQL real). Em SQLite de desenvolvimento, veja limitação abaixo.
.\.venv\Scripts\python.exe -m alembic upgrade head

# Administrador local (credenciais só via ambiente; a senha não é impressa)
$env:FLASK_ENV = "development"
$env:AUTOBOX_ADMIN_EMAIL = "admin@autobox11.local"
$env:AUTOBOX_ADMIN_PASSWORD = "troque-por-uma-senha-segura"
.\.venv\Scripts\python.exe -m flask --app wsgi:application seed-admin

# Start
.\.venv\Scripts\python.exe run.py
```

- **Start:** `.\.venv\Scripts\python.exe run.py` (padrão `http://127.0.0.1:5000`)
- **Stop:** `Ctrl+C` no terminal do processo
- **Update (código + schema):** puxe o código, reinstale deps se necessário, depois `alembic upgrade head` e reinicie o processo
- **Health:** `GET http://127.0.0.1:5000/health/live` e `GET http://127.0.0.1:5000/health/ready`

### SQLite / migrations locais

O Alembic de produção é **PostgreSQL-only**. Se `DATABASE_URL` apontar para SQLite e `alembic upgrade head` falhar, use o caminho de desenvolvimento (`run.py` com SQLite) apenas para exploração local e rode a suíte de testes (`pytest`), que cria o schema explicitamente em memória. Não trate SQLite como ambiente de produção.

### Bancos legados

Bancos antigos sem `alembic_version` (ou com schema divergente) **exigem inspeção manual**. Use `alembic stamp` na revision **equivalente** ao schema real antes de `upgrade head`. **Nunca** use `stamp head` às cegas.

---

## Linux / Docker

Os serviços Compose usam o banco `autobox11` / usuário `autobox11`. A execução Docker **não foi verificada** nesta máquina Windows.

```bash
# Start (build + sobe)
docker compose up -d --build

# Stop
docker compose down

# Update (imagens + rebuild)
docker compose pull && docker compose up -d --build

# Backup
docker compose exec -T db pg_dump -U autobox11 autobox11 | gzip > autobox11.sql.gz

# Restore (sobrescreve dados do banco alvo — faça backup antes e use janela de manutenção)
gunzip -c autobox11.sql.gz | docker compose exec -T db psql -U autobox11 autobox11
```

### Seed no container

```bash
docker compose exec app flask seed-admin
```

Informe `AUTOBOX_ADMIN_EMAIL` e `AUTOBOX_ADMIN_PASSWORD` no ambiente do serviço `app`.

### Healthchecks

O Compose declara healthcheck em `/health/ready` para o app e `pg_isready` para o Postgres. Confirme com:

```bash
docker compose ps
curl -fsS http://127.0.0.1:5000/health/live
```

---

## Backup e restauração (resumo)

| Ação | Efeito |
|------|--------|
| Backup | Dump lógico do Postgres; arquivo `.sql.gz` |
| Restore | **Sobrescreve** dados existentes no banco destino |

Sempre: (1) backup atual, (2) janela de manutenção, (3) restore, (4) `health/ready`, (5) login de verificação.

---

## Verificação rápida

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m compileall app config
```

Documentos relacionados: [LICENSE](../LICENSE), [especificação MVP](superpowers/specs/2026-09-16-autobox11-mvp-design.md), [plano de fundação](superpowers/plans/2026-09-16-autobox11-foundation-security.md).
