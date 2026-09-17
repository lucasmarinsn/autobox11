# AutoBox 11 Foundation and Security Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tornar a base Flask reproduzível, executável e segura o suficiente para receber os domínios operacionais da AutoBox 11.

**Architecture:** Preservar Flask, SQLAlchemy, Jinja e Bootstrap. Centralizar autenticação, tenant e CSRF em limites fail-closed, executar schema somente por Alembic e oferecer PostgreSQL por Docker Compose com fallback local documentado em SQLite.

**Tech Stack:** Python 3.13 local, Flask 3.1, SQLAlchemy 2, Alembic, PostgreSQL 16, pytest, Gunicorn e Docker Compose.

**Spec:** `docs/superpowers/specs/2026-09-16-autobox11-mvp-design.md`

## Global Constraints

- AutoBox 11 é a marca principal; “Powered by Turnfy” é discreto.
- SyncChain e RepairOS não aparecem na interface.
- Interface, erros e documentação operacional são pt-BR.
- Banco de produção é PostgreSQL 16; SQLite é permitido em desenvolvimento local e testes.
- Datas persistem em UTC e são exibidas em `America/Sao_Paulo`.
- O `.env` existente não pode ser lido, alterado, sobrescrito ou versionado.
- Nenhuma credencial real entra no repositório.
- Mudanças de schema usam Alembic; `db.create_all()` não é permitido no startup.
- Toda consulta operacional sem tenant válido falha.
- Nenhum commit será criado sem solicitação explícita do usuário.
- Docker não está instalado na máquina atual; os arquivos serão validados estaticamente e a execução Docker ficará marcada como não verificada até existir Docker.

---

## Mapa de arquivos

Arquivos novos:

- `Dockerfile`: imagem de produção sem privilégios.
- `docker-compose.yml`: aplicação e PostgreSQL com healthchecks e volumes.
- `docker/entrypoint.sh`: espera o banco, aplica migrations e inicia o servidor.
- `.dockerignore`: exclui ambiente, segredos, cache e dados locais.
- `app/views/health.py`: endpoints de vida e prontidão.
- `app/commands.py`: comandos Flask para seed administrativo seguro.
- `tests/unit/test_config.py`: validações de configuração.
- `tests/integration/test_health.py`: vida e prontidão.
- `tests/integration/test_auth_local.py`: login por senha e sessão.
- `tests/integration/test_tenant_isolation.py`: isolamento real entre dois tenants.
- `tests/integration/test_route_security.py`: autenticação, permissão e CSRF.
- `docs/OPERACAO.md`: execução Windows/Linux, backup e restauração.

Arquivos modificados:

- `requirements.txt` e `pyproject.toml`: uma lista coerente de dependências.
- `.env.example`: variáveis locais e de produção sem valores reais.
- `app/__init__.py`: inicialização, blueprints, comandos, CSRF e migrations.
- `config/base.py`: configuração por ambiente e validação fail-fast.
- `app/models/base.py`: escopo tenant obrigatório.
- `app/models/user.py`: senha Werkzeug e sessão local.
- `app/models/customer.py`, `job.py`, `service.py`, `part.py`, `inventory.py`: usar o mixin tenant correto.
- `app/middleware/tenant.py`: resolver tenant somente com membership válido.
- `app/utils/security.py`: CSRF global e headers.
- `app/utils/decorators.py`: autenticação e autorização centralizadas.
- `app/views/auth.py`: remover bypass e implementar login local.
- `app/views/main.py`: proteger dados de clientes.
- templates de login e formulários: token CSRF e textos pt-BR mínimos.
- testes legados: fixtures com usuários, memberships e tenants reais.

---

### Task 1: Ambiente Python e dependências coerentes

**Files:**
- Modify: `requirements.txt`
- Modify: `pyproject.toml:24-40`
- Modify: `.env.example`
- Create: `tests/unit/test_config.py`

**Interfaces:**
- Produces: `get_config(name: str)` com configuração determinística.
- Produces: conjunto único de dependências de runtime nos dois manifestos.

- [ ] **Step 1: Recriar o ambiente virtual migrado**

Run:

```powershell
py -3.13 -m venv --clear .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Expected: `python.exe` resolve para `C:\...\turnfy-oficina-repair-os\.venv\Scripts\python.exe`, sem referência a `C:\Users\lucas`.

- [ ] **Step 2: Escrever testes de configuração que falham**

```python
def test_development_defaults_to_local_sqlite(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    import config.base
    module = importlib.reload(config.base)
    assert module.DevelopmentConfig.SQLALCHEMY_DATABASE_URI.startswith("sqlite:///")


def test_production_rejects_short_secret(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "curta")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db/app")
    import config.base
    module = importlib.reload(config.base)
    with pytest.raises(module.ConfigurationError, match="SECRET_KEY"):
        module.ProductionConfig.validate_config()
```

- [ ] **Step 3: Confirmar a falha**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_config.py -q
```

Expected: FAIL porque produção ainda aceita chave curta e as classes capturam ambiente no import.

- [ ] **Step 4: Alinhar os manifestos**

Usar em `pyproject.toml` o mesmo runtime de `requirements.txt`: Flask, Flask-SQLAlchemy, SQLAlchemy, psycopg2-binary, Alembic, PyJWT, requests, python-dotenv, Gunicorn, bcrypt e Stripe. Remover `mysql-connector-python`, adicionar o classificador Python 3.13 e manter ferramentas de teste em `project.optional-dependencies.dev`.

- [ ] **Step 5: Tornar a configuração testável**

```python
@classmethod
def validate_config(cls) -> None:
    secret = os.environ.get("SECRET_KEY", "")
    database_url = os.environ.get("DATABASE_URL", "")
    errors = []
    if len(secret) < 32:
        errors.append("SECRET_KEY deve ter pelo menos 32 caracteres")
    if not database_url.startswith(("postgresql://", "postgresql+psycopg2://")):
        errors.append("DATABASE_URL PostgreSQL é obrigatória em produção")
    if errors:
        raise ConfigurationError("; ".join(errors))
```

- [ ] **Step 6: Atualizar `.env.example`**

Declarar `FLASK_ENV`, `SECRET_KEY`, `DATABASE_URL`, `DB_SSLMODE`, `APP_BASE_URL`, `TRUST_PROXY`, `DEMO_SEED_ENABLED`, `AUTOBOX_ADMIN_EMAIL`, `AUTOBOX_ADMIN_PASSWORD`, `UPLOAD_FOLDER`, `MAX_UPLOAD_MB`, `TZ` e opções externas desativadas por padrão. Não copiar o `.env` atual.

- [ ] **Step 7: Executar testes**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_config.py -q
.\.venv\Scripts\python.exe -m pip check
```

Expected: PASS e nenhuma dependência quebrada.

---

### Task 2: Startup, migrations, healthcheck e contêineres

**Files:**
- Create: `app/views/health.py`
- Create: `tests/integration/test_health.py`
- Create: `Dockerfile`
- Create: `docker-compose.yml`
- Create: `docker/entrypoint.sh`
- Create: `.dockerignore`
- Create: `migrations/versions/000_create_legacy_schema.py`
- Modify: `migrations/versions/001_create_multitenant_tables.py`
- Create: `migrations/versions/005_reconcile_user_schema.py`
- Modify: `app/__init__.py:101-165`

**Interfaces:**
- Produces: `GET /health/live -> {"status": "ok"}`.
- Produces: `GET /health/ready -> {"status": "ready"}` ou HTTP 503.

- [ ] **Step 1: Escrever testes de healthcheck**

```python
def test_liveness_does_not_require_database(client):
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_readiness_checks_database(client):
    response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ready"}
```

- [ ] **Step 2: Confirmar a falha**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/integration/test_health.py -q
```

Expected: FAIL com 404.

- [ ] **Step 3: Implementar blueprint de saúde**

```python
health_bp = Blueprint("health", __name__)

@health_bp.get("/live")
def live():
    return jsonify(status="ok")

@health_bp.get("/ready")
def ready():
    try:
        db.session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return jsonify(status="unavailable"), 503
    return jsonify(status="ready")
```

Registrar em `/health`. Remover `db.create_all()` de `init_extensions`; testes criam e removem schema explicitamente nas fixtures.

- [ ] **Step 4: Corrigir a baseline Alembic**

Criar a revision `000` antes da `001` com as tabelas legadas `user`, `customer`, `service`, `part`, `job`, `job_service` e `job_part`, na ordem das dependências. A `001` passa a declarar `down_revision = "000"`. A baseline não antecipa colunas adicionadas pelas revisions seguintes.

Criar a revision `005` após a `004` para adicionar `user.neon_auth_user_id` e seu índice único, reconciliando a cadeia com o modelo atual. Não normalizar outras nulabilidades de dados legados nesta tarefa; registrar essa limitação.

Para bancos legados sem `alembic_version`, documentar na Task 6 que o operador deve validar o schema e usar `alembic stamp` na revision equivalente antes de `upgrade head`; nunca usar `stamp head` sem inspeção.

- [ ] **Step 5: Criar imagem e Compose**

`Dockerfile` usa `python:3.13-slim`, instala como root, cria usuário `app`, copia o código e executa `docker/entrypoint.sh`.

`docker-compose.yml` define:

```yaml
services:
  db:
    image: postgres:16-alpine
    environment:
      POSTGRES_DB: autobox11
      POSTGRES_USER: autobox11
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:?Defina POSTGRES_PASSWORD}
    volumes:
      - postgres_data:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U autobox11 -d autobox11"]
  app:
    build: .
    environment:
      FLASK_ENV: production
      SECRET_KEY: ${SECRET_KEY:?Defina SECRET_KEY}
      DATABASE_URL: postgresql://autobox11:${POSTGRES_PASSWORD}@db:5432/autobox11
    depends_on:
      db:
        condition: service_healthy
    ports:
      - "${PORT:-5000}:5000"
    volumes:
      - uploads:/app/instance/uploads
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/health/ready')"]
volumes:
  postgres_data:
  uploads:
```

- [ ] **Step 6: Implementar entrypoint**

```sh
#!/bin/sh
set -eu
alembic upgrade head
exec gunicorn wsgi:application --bind 0.0.0.0:5000 --workers "${WEB_CONCURRENCY:-2}" --timeout 120
```

- [ ] **Step 7: Verificar sem Docker**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/integration/test_health.py -q
.\.venv\Scripts\python.exe -c "from app import create_app; print(create_app('testing').url_map)"
```

Expected: testes PASS e `/health/live` e `/health/ready` aparecem no mapa. Registrar Docker como não verificado nesta máquina.

---

### Task 3: Autenticação local sem bypass

**Files:**
- Modify: `app/models/user.py`
- Modify: `app/services/auth_service.py`
- Modify: `app/views/auth.py:25-191`
- Modify: `app/templates/auth/login.html`
- Create: `app/commands.py`
- Create: `tests/integration/test_auth_local.py`

**Interfaces:**
- Produces: `User.set_password(password: str) -> None`.
- Produces: `User.check_password(password: str) -> bool`.
- Produces: `POST /auth/login` com `email`, `password` e CSRF.
- Produces: `ensure_autobox_admin(email: str, password: str) -> tuple[Tenant, User, TenantMembership]`.
- Produces: `flask seed-admin`.

- [ ] **Step 1: Escrever testes de senha e login**

```python
def test_password_is_hashed(app, user_factory):
    user = user_factory(email="admin@autobox11.local", password="SenhaDemo123!")
    assert user.password_hash != "SenhaDemo123!"
    assert user.check_password("SenhaDemo123!")


def test_neon_callback_rejects_unverified_client_identity(client):
    response = client.post(
        "/auth/neon-callback",
        json={"token": "invalido", "user": {"id": "atacante", "email": "x@x.com"}},
    )
    assert response.status_code == 401


def test_dev_login_does_not_exist(client):
    assert client.get("/auth/dev-login").status_code == 404
```

- [ ] **Step 2: Confirmar a falha**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/integration/test_auth_local.py -q
```

Expected: FAIL porque não há login local seguro e o callback aceita identidade do corpo.

- [ ] **Step 3: Implementar senha Werkzeug**

```python
def set_password(self, password: str) -> None:
    if len(password) < 12:
        raise ValueError("Use uma senha com pelo menos 12 caracteres")
    self.password_hash = generate_password_hash(password, method="scrypt")

def check_password(self, password: str) -> bool:
    return bool(self.password_hash) and check_password_hash(self.password_hash, password)
```

- [ ] **Step 4: Remover autenticação insegura**

Excluir `/auth/dev-login` e o fallback `client_user` de `/auth/neon-callback`. Falha de verificação sempre retorna 401. Respostas 500 não retornam `str(e)`.

- [ ] **Step 5: Implementar login local**

Buscar usuário ativo por e-mail, verificar senha, buscar membership ativo padrão e estabelecer sessão. Em falha, responder “E-mail ou senha inválidos” sem revelar qual campo existe.

- [ ] **Step 6: Implementar comando administrativo**

```python
@click.command("seed-admin")
@with_appcontext
def seed_admin():
    email = os.environ["AUTOBOX_ADMIN_EMAIL"].strip().lower()
    password = os.environ["AUTOBOX_ADMIN_PASSWORD"]
    tenant, user, membership = ensure_autobox_admin(email, password)
    click.echo(f"Administrador preparado para {tenant.name}: {user.email}")
```

O comando deve ser idempotente e nunca imprimir senha.

- [ ] **Step 7: Executar testes**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/integration/test_auth_local.py -q
```

Expected: PASS.

---

### Task 4: Isolamento multiempresa fail-closed

**Files:**
- Modify: `app/models/base.py:95-159`
- Modify: `app/models/customer.py`
- Modify: `app/models/job.py`
- Modify: `app/models/service.py`
- Modify: `app/models/part.py`
- Modify: `app/models/inventory.py`
- Modify: `app/middleware/tenant.py`
- Modify: `app/utils/decorators.py:192-307`
- Create: `tests/integration/test_tenant_isolation.py`

**Interfaces:**
- Produces: `TenantContextError`.
- Produces: `TenantScopedMixin.current_tenant_id() -> int`.
- Produces: `permission_required(permission: str)`.

- [ ] **Step 1: Criar teste real com dois tenants**

```python
def test_customer_lookup_cannot_cross_tenant(app, tenant_factory, customer_factory):
    tenant_a = tenant_factory("A")
    tenant_b = tenant_factory("B")
    customer_b = customer_factory(tenant_b, "Cliente B")
    with app.test_request_context():
        g.current_tenant_id = tenant_a.tenant_id
        assert Customer.find_by_id(customer_b.customer_id) is None


def test_query_without_tenant_fails(app):
    with app.test_request_context():
        g.current_tenant_id = None
        with pytest.raises(TenantContextError):
            Customer.find_all()
```

- [ ] **Step 2: Confirmar a falha**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/integration/test_tenant_isolation.py -q
```

Expected: FAIL; o MRO atual usa `BaseModelMixin.find_by_id` e ausência de tenant retorna todos.

- [ ] **Step 3: Corrigir o mixin e o MRO**

```python
class TenantContextError(RuntimeError):
    pass

class TenantScopedMixin(BaseModelMixin):
    @classmethod
    def current_tenant_id(cls) -> int:
        tenant_id = getattr(g, "current_tenant_id", None)
        if not tenant_id:
            raise TenantContextError("Contexto da oficina não foi definido")
        return int(tenant_id)

    @classmethod
    def find_by_id(cls, pk_value):
        tenant_id = cls.current_tenant_id()
        primary_key = inspect(cls).primary_key[0]
        return db.session.execute(
            db.select(cls).where(cls.tenant_id == tenant_id, primary_key == pk_value)
        ).scalar_one_or_none()
```

Modelos tenant usam o mixin antes da base declarativa, por exemplo `class Customer(TenantScopedMixin, TimestampMixin, db.Model)`; remover `BaseModelMixin` duplicado. Essa ordem garante que `find_by_id`, `find_all`, `count` e `save` resolvam primeiro para `TenantScopedMixin`.

- [ ] **Step 4: Validar membership no middleware**

Resolver tenant por sessão ou slug, carregar membership ativo do usuário autenticado e abortar 403 se não existir. Remover suporte a `X-Tenant-ID` das páginas de sessão. APIs futuras devem usar autenticação própria antes de aceitar tenant.

- [ ] **Step 5: Consolidar decorators**

`login_required`, `tenant_required` e `permission_required` devem recarregar usuário e membership do banco; não confiar em `current_role` da sessão para autorizar. Superadmin continua exigindo tenant selecionado.

- [ ] **Step 6: Executar testes**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/integration/test_tenant_isolation.py tests/unit/test_multitenant.py -q
```

Expected: PASS e nenhuma leitura cruzada.

---

### Task 5: CSRF global e proteção das rotas existentes

**Files:**
- Modify: `app/utils/security.py`
- Modify: `app/__init__.py:168-202`
- Modify: `app/views/main.py:139-353`
- Modify: `app/views/technician.py`
- Modify: `app/views/administrator.py`
- Modify: `app/views/onboarding.py`
- Modify: templates com formulários POST
- Create: `tests/integration/test_route_security.py`

**Interfaces:**
- Produces: `CSRFProtection.protect_request() -> None`.
- Produces: `csrf_exempt(view: Callable) -> Callable`.

- [ ] **Step 1: Escrever testes negativos**

```python
def test_customers_require_login(client):
    assert client.get("/customers").status_code == 302
    assert client.get("/api/customers/1").status_code in (401, 302)


def test_post_without_csrf_is_rejected(admin_client):
    response = admin_client.post("/customers", data={"family_name": "Teste"})
    assert response.status_code == 403


def test_technician_cannot_open_admin_billing(technician_client):
    assert technician_client.get("/administrator/billing").status_code == 403
```

- [ ] **Step 2: Confirmar a falha**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/integration/test_route_security.py -q
```

Expected: FAIL nas rotas públicas e nos POSTs sem token.

- [ ] **Step 3: Implementar CSRF global**

```python
def protect_request() -> None:
    if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
        return
    view = current_app.view_functions.get(request.endpoint)
    if view and getattr(view, "_csrf_exempt", False):
        return
    token = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
    if not CSRFProtection.validate_token(token):
        abort(403, description="Token de segurança inválido")
```

Registrar em `before_request`. Isentar somente webhook Stripe depois de validar a assinatura Stripe.

- [ ] **Step 4: Proteger rotas por permissão**

- clientes: `manage_customers`;
- serviços e OS: `manage_jobs`;
- catálogo: `manage_catalog`;
- estoque: `manage_inventory`;
- cobrança: `manage_billing`;
- relatórios: `view_reports`;
- equipe e configurações: `manage_users` ou `manage_org`.

Aplicar proteção em GET e POST; adicionar `<input type="hidden" name="csrf_token" value="{{ csrf_token() }}">` a todos os formulários.

- [ ] **Step 5: Corrigir tratamento de erros**

`handle_database_errors` não pode retornar `None`. HTML redireciona para uma tela segura com mensagem pt-BR; JSON retorna `{"error": "Não foi possível concluir a operação"}`, 500. Logs usam `logger.exception` sem dados de formulário.

- [ ] **Step 6: Executar a suíte de segurança**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/integration/test_route_security.py tests/unit/test_security.py -q
```

Expected: PASS.

---

### Task 6: Configuração de produção, documentação e baseline verde

**Files:**
- Modify: `app/utils/security.py`
- Modify: `app/__init__.py`
- Modify: `README.md`
- Create: `docs/OPERACAO.md`
- Modify: `tests/conftest.py`
- Modify: testes legados que usam sessões fictícias sem usuário no banco

**Interfaces:**
- Produces: comandos documentados `start`, `stop`, `update`, `backup`, `restore`.
- Produces: baseline de testes que usa tenants e memberships reais.

- [ ] **Step 1: Corrigir fixtures**

Criar e remover tabelas por teste ou transação. `admin_client`, `reception_client` e `technician_client` devem persistir `User`, `Tenant` e `TenantMembership`; a sessão contém IDs inteiros reais.

- [ ] **Step 2: Endurecer produção**

Ativar `ProxyFix` somente quando `TRUST_PROXY=true`. Aplicar:

```python
response.headers.setdefault("X-Content-Type-Options", "nosniff")
response.headers.setdefault("X-Frame-Options", "DENY")
response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
```

HSTS somente em produção HTTPS. Remover `X-XSS-Protection`.

- [ ] **Step 3: Documentar operação**

`docs/OPERACAO.md` inclui:

```powershell
# Windows sem Docker
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe run.py
```

```bash
# Linux/Docker
docker compose up -d --build
docker compose down
docker compose pull && docker compose up -d --build
docker compose exec -T db pg_dump -U autobox11 autobox11 | gzip > autobox11.sql.gz
gunzip -c autobox11.sql.gz | docker compose exec -T db psql -U autobox11 autobox11
```

Explicar que restauração sobrescreve dados e deve ocorrer com backup e janela de manutenção.

- [ ] **Step 4: Corrigir README**

Remover alegações não verificadas de produção pronta, links inválidos e mistura de português/inglês. Referenciar `LICENSE`, a especificação, o plano e `docs/OPERACAO.md`. Manter créditos legais fora da interface.

- [ ] **Step 5: Executar verificação completa**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m compileall app config
```

Expected: toda a suíte PASS, dependências consistentes e compilação sem erro.

- [ ] **Step 6: Teste manual local**

Run:

```powershell
$env:FLASK_ENV="development"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe run.py
```

Verificar:

- `GET http://127.0.0.1:5000/health/live` retorna 200;
- login inválido não cria sessão;
- `/customers` redireciona sem login;
- usuário de um tenant recebe 403 ao acessar slug de outro;
- POST sem CSRF retorna 403;
- logs não contêm senha, token ou corpo de formulário.

Expected: baseline segura e executável, pronta para o plano do fluxo operacional.

---

## Self-review

- Cobertura: ambiente, dependências, migrations, healthcheck, Docker, login, tenant, RBAC, CSRF, headers, logs e documentação estão atribuídos a tarefas.
- Limite: clientes/veículos/orçamento/OS pertencem ao segundo plano; estoque/financeiro/relatórios/acabamento pertencem ao terceiro.
- Tipos: `TenantContextError`, `current_tenant_id`, `set_password`, `check_password`, endpoints de saúde e comandos são definidos antes do uso posterior.
- Verificação local: Python 3.13 está disponível; Docker não está instalado; `.venv` está quebrado por referência ao perfil migrado.
