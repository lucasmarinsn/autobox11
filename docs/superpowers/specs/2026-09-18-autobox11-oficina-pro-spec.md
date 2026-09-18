# Especificação Técnica e Funcional: AutoBox 11 ERP Oficina Pro

**Data:** 18/09/2026  
**Produto:** AutoBox 11 — Sistema Operacional e ERP de Gestão para Oficinas Mecânicas  
**Status:** Proposta de Arquitetura & Especificação (Spec Kit)  
**Versão:** 2.0.0

---

## 1. Visão Geral e Escopo

O **AutoBox 11** já possui uma fundação consolidada (Multi-inquilino, Clientes, Veículos, Orçamentos com aprovação pública via link WhatsApp, Ordens de Serviço básicas e Registro de Pagamentos).

Esta especificação define os 6 pilares essenciais que transformam o AutoBox 11 em uma solução ERP completa para oficinas mecânicas no mercado brasileiro:

1. **Checklist & Vistoria de Entrada do Veículo (Inspeção com Avarias e Combustível)**
2. **Controle Integrado de Estoque (Baixa automática na OS, Mínimos e Movimentações)**
3. **Consulta Automática de Veículo por Placa (API Brasil / FIPE)**
4. **Módulo Financeiro Completo (Contas a Pagar, Despesas Fixas e Fluxo de Caixa)**
5. **Comissão de Mecânicos / Técnicos sobre Mão de Obra**
6. **Automação de Pós-Venda e Avisos de Revisão Preventiva (WhatsApp)**

---

## 2. Arquitetura de Dados e Modelos (Data Models)

Todos os modelos herdam de TenantScopedMixin e TimestampMixin, garantindo isolamento estrito de dados por tenant (	enant_id).

### 2.1. Checklist de Vistoria de Entrada (VehicleInspection)

`python
class VehicleInspection(TenantScopedMixin, TimestampMixin, db.Model):
    __tablename__ = " vehicle_inspection\

 inspection_id: Mapped[int] = mapped_column(primary_key=True)
 work_order_id: Mapped[Optional[int]] = mapped_column(ForeignKey(\work_order.work_order_id\))
 vehicle_id: Mapped[int] = mapped_column(ForeignKey(\vehicle.vehicle_id\), nullable=False)
 inspector_user_id: Mapped[int] = mapped_column(ForeignKey(\user.user_id\), nullable=False)

 current_km: Mapped[int] = mapped_column(Integer, nullable=False)
 fuel_level: Mapped[str] = mapped_column(String(20), nullable=False) # empty, reserve, 1/4, 1/2, 3/4, full
 has_spare_tire: Mapped[bool] = mapped_column(Boolean, default=True)
 has_jack: Mapped[bool] = mapped_column(Boolean, default=True)
 has_wheel_wrench: Mapped[bool] = mapped_column(Boolean, default=True)
 has_triangle: Mapped[bool] = mapped_column(Boolean, default=True)
 belongings_left_in_car: Mapped[Optional[str]] = mapped_column(Text)

 damages_diagram: Mapped[Optional[str]] = mapped_column(Text) # JSON com coordenadas de avarias
 notes: Mapped[Optional[str]] = mapped_column(Text)

 photos: Mapped[List[\InspectionPhoto\]] = relationship(cascade=\all delete-orphan\)
`

### 2.2. Estoque e Baixa Integrada na OS (InventoryMovement)

`python
class InventoryMovement(TenantScopedMixin, TimestampMixin, db.Model):
 __tablename__ = \inventory_movement\

 movement_id: Mapped[int] = mapped_column(primary_key=True)
 part_id: Mapped[int] = mapped_column(ForeignKey(\part.part_id\), nullable=False)
 work_order_id: Mapped[Optional[int]] = mapped_column(ForeignKey(\work_order.work_order_id\))
 movement_type: Mapped[str] = mapped_column(String(20), nullable=False) # in_purchase, out_os, adjustment
 quantity: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
 unit_cost: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
 balance_after: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
 user_id: Mapped[int] = mapped_column(ForeignKey(\user.user_id\), nullable=False)
 notes: Mapped[Optional[str]] = mapped_column(String(255))
`

### 2.3. Contas a Pagar & Despesas da Oficina (BillPayable)

`python
class BillPayable(TenantScopedMixin, TimestampMixin, db.Model):
 __tablename__ = \bill_payable\

 bill_id: Mapped[int] = mapped_column(primary_key=True)
 supplier_id: Mapped[Optional[int]] = mapped_column(ForeignKey(\supplier.supplier_id\))
 category: Mapped[str] = mapped_column(String(50), nullable=False) # pecas, aluguel, energia, ferramentas, impostos, salarios
 description: Mapped[str] = mapped_column(String(255), nullable=False)
 amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
 due_date: Mapped[datetime] = mapped_column(Date, nullable=False)
 paid_date: Mapped[Optional[datetime]] = mapped_column(Date)
 payment_method: Mapped[Optional[str]] = mapped_column(String(20))
 status: Mapped[str] = mapped_column(String(20), default=\pending\) # pending, paid, cancelled
`

### 2.4. Comissões dos Mecânicos (TechnicianCommission)

`python
class TechnicianCommission(TenantScopedMixin, TimestampMixin, db.Model):
 __tablename__ = \technician_commission\

 commission_id: Mapped[int] = mapped_column(primary_key=True)
 user_id: Mapped[int] = mapped_column(ForeignKey(\user.user_id\), nullable=False)
 work_order_id: Mapped[int] = mapped_column(ForeignKey(\work_order.work_order_id\), nullable=False)
 labor_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
 percentage: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False) # ex: 35.00%
 commission_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
 status: Mapped[str] = mapped_column(String(20), default=\accrued\) # accrued, paid, cancelled
 paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
`

---

## 3. Especificação Funcional dos Módulos

### Módulo 1: Checklist de Entrada & Vistoria do Veículo
- **Objetivo:** Blindar a oficina contra reclamações de avarias pré-existentes e padronizar o recebimento.
- **Telas:**
 - Interface mobile-first para o consultor/mecânico no pátio.
 - Diagrama visual de carroceria para marcação de riscos e amassados.
 - Verificação de KM, Nível de Combustível e Itens de Segurança (estepe, macaco, triângulo).
 - Upload de fotos de entrada.
 - Comprovante de entrada com termo de responsabilidade.

### Módulo 2: Baixa Automática de Estoque
- **Objetivo:** Manter o saldo de peças sincronizado com o estoque físico.
- **Regras:**
 - Alerta visual no orçamento se a peça está sem estoque.
 - Baixa automática ao iniciar ou concluir a Ordem de Serviço.
 - Histórico auditável de entradas, saídas e estornos.

### Módulo 3: Consulta de Placa Integrada
- **Objetivo:** Cadastro rápido do veículo em 2 segundos.
- **Regras:**
 - Digitação da placa (Mercosul ou tradicional) com consulta automática AJAX.
 - Preenchimento automático de Marca, Modelo, Ano, Cor e Chassi.

### Módulo 4: Gestão Financeira Completa & DRE
- **Objetivo:** Permitir ao proprietário apurar o lucro real da oficina.
- **Regras:**
 - Contas a Pagar categorizadas (peças, aluguel, luz, salários).
 - Alertas de vencimento no painel principal.
 - DRE: Receitas operacionais - Custos de peças - Comissões - Despesas fixas = Lucro Líquido.

### Módulo 5: Fechamento de Comissões
- **Objetivo:** Automatizar o fechamento quinzenal/mensal dos mecânicos.
- **Regras:**
 - Comissão percentual configurável por técnico sobre a mão de obra.
 - Relatório de fechamento com quitação e comprovante de pagamento.

### Módulo 6: Pós-Venda e Revisão Preventiva
- **Objetivo:** Retenção e fidelização de clientes.
- **Regras:**
 - Estimativa de quilometragem e tempo decorrido (ex: 6 meses da troca de óleo).
 - Botão de envio de mensagem de WhatsApp personalizada para agendamento preventivo.

---

## 4. Plano de Fases de Entrega

| Fase | Módulo | Entregáveis | Prioridade |
| :--- | :--- | :--- | :--- |
| **Fase 1** | **Checklist / Vistoria** | Modelos, tela mobile de inspeção, avarias e fotos | **1** |
| **Fase 2** | **Estoque Integrado** | Baixa automática na OS, saldo e movimentações | **2** |
| **Fase 3** | **Contas a Pagar / DRE** | CRUD de despesas, conciliação e resultado financeiro | **3** |
| **Fase 4** | **Comissões** | Cálculo sobre mão de obra por mecânico e quitação | **4** |
| **Fase 5** | **Consulta Placa & Pós-Venda** | API de placa e avisos preventivos WhatsApp | **5** |
