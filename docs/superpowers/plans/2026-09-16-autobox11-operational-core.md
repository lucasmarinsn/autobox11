# AutoBox 11 Operational Core Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Entregar o núcleo operacional da AutoBox 11 em pt-BR: identidade visual, clientes/veículos, orçamento, aprovação pública, ordem de serviço, pagamento Pix simples e relatório do dia — sobre a fundação já aprovada.

**Architecture:** Preservar Flask/SQLAlchemy/Jinja/Bootstrap. Adicionar entidades `Vehicle`, `Estimate`, `WorkOrder` e pagamentos operacionais com isolamento tenant já existente. UI no modo Operate (clareza, velocidade, acessibilidade).

**Tech Stack:** Python 3.13, Flask 3.1, SQLAlchemy 2, Alembic (PostgreSQL), pytest, Bootstrap 5.

**Spec:** `docs/superpowers/specs/2026-09-16-autobox11-mvp-design.md`  
**Foundation:** `docs/superpowers/plans/2026-09-16-autobox11-foundation-security.md` (concluída)

## Global Constraints

- AutoBox 11 é a marca principal; “Powered by Turnfy” discreto; SyncChain/RepairOS/Turnfy Hub fora da UI.
- Todo texto de interface e erro em pt-BR; fuso `America/Sao_Paulo`; moeda `R$`.
- Não implementar NF-e/NFS-e.
- Schema só via Alembic em PostgreSQL; testes SQLite com schema explícito.
- Sem commits não solicitados; não ler/alterar `.env`.
- Docker/PostgreSQL real continuam não verificados nesta máquina até existir Docker.

---

### Task 1: Identidade AutoBox 11 e pt-BR na UI base

**Files:**
- Modify: `app/templates/base/layout.html`, `index.html`, `about.html`, `help.html`, auth/technician/administrator/customers/onboarding/errors
- Modify: `run.py`, banners e textos estáticos restantes
- Create/Modify: assets placeholder `static/images/autobox11-logo.svg` e CSS Operate
- Create: `tests/integration/test_branding_ptbr.py`

- [ ] Step 1: Testes que falham se “Turnfy Hub Oficina”, SyncChain ou RepairOS aparecerem em telas autenticadas/login/layout; `lang="pt-BR"`; rodapé com Powered by Turnfy discreto.
- [ ] Step 2: Substituir marca e textos principais por AutoBox 11 / termos de oficina.
- [ ] Step 3: Aplicar tokens Operate (contraste, foco, tipografia legível) sem landing ornamental.
- [ ] Step 4: `pytest tests/integration/test_branding_ptbr.py -q` PASS.

### Task 2: Clientes e veículos

**Files:**
- Create: `app/models/vehicle.py`, migration `007_...`
- Modify: `app/models/customer.py`, views/templates de clientes
- Create: testes de cadastro PF/PJ, múltiplos veículos, placa/WhatsApp, histórico

- [ ] Step 1: Modelos e migration com tenant_id, validações pt-BR.
- [ ] Step 2: CRUD com `manage_customers`, CSRF e isolamento.
- [ ] Step 3: Histórico por cliente/veículo (OS/orçamentos quando existirem).
- [ ] Step 4: Testes PASS.

### Task 3: Orçamento, itens e aprovação pública

**Files:**
- Create: Estimate/EstimateItem/EstimateDecision + token público
- Create: rota pública segura `/orcamento/<token>`
- Create: geração de mensagem WhatsApp preenchida
- Create: testes de aprovação/recusa item a item e isolamento

- [ ] Step 1: Schema e serviços.
- [ ] Step 2: Fluxo interno criar/editar/aprovar itens.
- [ ] Step 3: Página pública fail-closed, WhatsApp, log de decisão.
- [ ] Step 4: PDF/impressão com identidade AutoBox 11 (mínimo).
- [ ] Step 5: Testes PASS.

### Task 4: Ordem de serviço, estados e pagamento Pix

**Files:**
- Create: WorkOrder + status history + checklist entrada/saída mínimo
- Modify: painel/agenda simples
- Create: Payment parcial (Pix/dinheiro/cartão/outros) e recibo simples
- Create: testes do fluxo completo dos critérios 1–10 do pedido

- [ ] Step 1: Converter orçamento aprovado em OS.
- [ ] Step 2: Transições de estado até veículo pronto/entregue.
- [ ] Step 3: Pagamento Pix e pendências.
- [ ] Step 4: Relatório do dia (faturamento simples).
- [ ] Step 5: Demo seed AutoBox 11 com usuários admin/recepção/mecânico.
- [ ] Step 6: Testes + smoke browser PASS.

## Self-review

- Cobertura: identidade, clientes/veículos, orçamento, aprovação, OS, Pix, relatório do dia e demo.
- Fora deste plano: estoque avançado, margem completa, produtividade por mecânico detalhada e WhatsApp Cloud API (fase seguinte).
- Fundação de segurança não deve ser afrouxada.
