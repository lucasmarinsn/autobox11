# AutoBox 11

Sistema de oficina AutoBox 11 — gestão multiempresa de clientes, ordens de serviço, catálogo e equipe.

Powered by Turnfy (crédito discreto; créditos legais em [LICENSE](LICENSE), fora da interface).

## Estado atual

Núcleo operacional local disponível: autenticação, multi-tenant, CSRF, clientes/veículos, orçamento com aprovação pública, ordens de serviço, Pix e relatório do dia.  
**Não** alegamos deploy de produção pronto. Docker/PostgreSQL 16 real ainda **não verificados** nesta máquina Windows.

## Documentação

| Documento | Conteúdo |
|-----------|----------|
| [docs/OPERACAO.md](docs/OPERACAO.md) | Start/stop/update/backup/restore (Windows e Docker) |
| [docs/superpowers/specs/2026-09-16-autobox11-mvp-design.md](docs/superpowers/specs/2026-09-16-autobox11-mvp-design.md) | Especificação do MVP |
| [docs/superpowers/plans/2026-09-16-autobox11-foundation-security.md](docs/superpowers/plans/2026-09-16-autobox11-foundation-security.md) | Plano de fundação e segurança |
| [docs/superpowers/plans/2026-09-16-autobox11-operational-core.md](docs/superpowers/plans/2026-09-16-autobox11-operational-core.md) | Plano do núcleo operacional |
| [LICENSE](LICENSE) | Licença e créditos legais |

## Stack

- Python 3.13, Flask, SQLAlchemy 2, Alembic
- PostgreSQL 16 (produção/Compose); SQLite em memória para testes
- Bootstrap 5 + assets estáticos (sem bundler)

## Início rápido (Windows)

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
# Edite .env: SECRET_KEY, DATABASE_URL, AUTOBOX_ADMIN_*
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe run.py
```

Detalhes, Docker, backup e limitações: [docs/OPERACAO.md](docs/OPERACAO.md).

## Testes

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

## Identidade na interface

- Marca principal: **AutoBox 11**
- “Powered by Turnfy” apenas de forma discreta (login/rodapé/configurações)
- SyncChain / RepairOS não aparecem na UI
