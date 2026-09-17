# AutoBox 11 — desenho do MVP operacional

Data: 16/09/2026  
Produto: sistema de oficina AutoBox 11, desenvolvido pela Turnfy  
Base: RepairOS, licença MIT, mantida no arquivo `LICENSE`

## Objetivo

Entregar uma aplicação web em pt-BR que permita concluir o fluxo:

`cliente → veículo → orçamento → aprovação → ordem de serviço → execução → entrega → pagamento → histórico e relatório`

A AutoBox 11 será a marca principal nas telas da oficina e do cliente. “Powered by Turnfy” aparecerá discretamente no login, rodapé ou configurações. SyncChain e RepairOS não aparecerão na interface; os créditos obrigatórios permanecerão nos arquivos legais.

## Estado da base e decisão

A cópia em `turnfy-oficina-repair-os` é majoritariamente um rebrand do RepairOS. O upstream foi arquivado e se declara Beta, apesar de o README usar “production-ready”. A demonstração pública está indisponível.

Problemas que impedem uso real:

- isolamento multiempresa permissivo quando não há tenant no contexto;
- rotas de clientes sem autenticação e autorização consistentes;
- POSTs sem proteção CSRF uniforme;
- callback que aceita identidade enviada pelo cliente após falha de JWT;
- rota de login de desenvolvimento com privilégios excessivos;
- ambiente virtual migrado e inválido;
- dependências divergentes entre `pyproject.toml` e `requirements.txt`;
- ausência de Docker Compose, healthcheck e processo reprodutível de migrations;
- ausência dos domínios essenciais do MVP.

A implementação preservará Flask, SQLAlchemy, Jinja, Bootstrap e PostgreSQL. Não haverá troca de repositório nem reescrita em outro framework.

## Identidade e dados públicos

Fontes públicas confirmam o endereço “Estrada Vânius Abílio dos Santos, 576, Santa Cruz, Gravataí/RS” e os serviços: troca de óleo e filtros, suspensão, freios, injeção eletrônica, higienização do ar-condicionado, scanner, limpeza de radiador, baterias e peças.

O acesso direto ao Instagram foi bloqueado. Existem dois telefones públicos conflitantes: `(51) 99788-0841` e `(51) 99755-0841`. Nenhum será tratado como definitivo.

Até o fornecimento ou confirmação pela AutoBox 11:

- usar logotipo tipográfico temporário identificado como demonstração;
- usar paleta neutra acessível com um único destaque configurável;
- exibir telefone e WhatsApp como “Configuração pendente”;
- não reutilizar fotografias sem arquivo original e autorização de uso.

Esses itens serão configuráveis por tenant, sem exigir alteração de código.

## Arquitetura

### Aplicação

- Flask com blueprints por domínio;
- SQLAlchemy 2 e Alembic;
- Jinja e Bootstrap, sem novo pipeline de frontend;
- PostgreSQL 16 em desenvolvimento e produção;
- SQLite em memória somente nos testes unitários rápidos;
- Gunicorn em Linux; servidor Flask somente em desenvolvimento.

### Execução

O Docker Compose terá:

- `app`: aplicação Flask;
- `db`: PostgreSQL com volume persistente;
- healthchecks para aplicação e banco;
- comando de inicialização que aguarda o banco e aplica migrations;
- volume privado para uploads;
- rede interna para o banco.

O `.env.example` conterá apenas exemplos. O `.env` existente não será lido, sobrescrito nem versionado.

### Estrutura de dados

Todas as entidades operacionais terão `tenant_id` obrigatório e índices compostos quando necessário.

Entidades principais:

- `Tenant`, `User`, `TenantMembership`, `AuditEvent`;
- `Customer` com tipo PF/PJ, CPF/CNPJ, contatos e endereço;
- `Vehicle` com placa, marca, modelo, ano, cor, quilometragem e observações;
- `Estimate`, `EstimateItem`, `EstimateDecision` e token público;
- `WorkOrder`, `WorkOrderStatusHistory`, serviços e peças aplicadas;
- `Appointment` para agenda e alocação inicial;
- `VehicleInspection`, itens de checklist e fotos;
- `Supplier`, `Part`, `Inventory`, `InventoryTransaction`;
- `Payment`, `CashSession` e `Receipt`;
- `ServiceCatalogItem` e modelos de mensagem.

Valores monetários usarão `Numeric(12,2)`. Datas serão persistidas em UTC e apresentadas em `America/Sao_Paulo`.

## Segurança

- consultas operacionais falham sem tenant válido;
- toda rota interna exige login, membership ativo e permissão;
- cabeçalho de tenant não seleciona organização sem validar membership;
- senhas usam o hash seguro fornecido por Werkzeug, com política mínima;
- CSRF cobre toda mutação baseada em sessão;
- validação ocorre no servidor;
- tokens públicos têm alta entropia, hash no banco, expiração e escopo de um orçamento;
- decisão pública registra data, hora, itens, IP truncado e agente de usuário limitado;
- uploads validam tamanho, extensão, MIME detectado e dimensões; nomes são aleatórios;
- arquivos privados são servidos por rota autorizada;
- logs omitem documentos, tokens, senhas e conteúdo de formulários;
- produção recusa `SECRET_KEY` fraca e login de demonstração;
- cookies usam `HttpOnly`, `Secure` em produção e `SameSite=Lax`.

## Papéis

- administrador: acesso completo à AutoBox 11;
- recepção: clientes, veículos, agenda, orçamento, OS, comunicação e pagamentos;
- mecânico: ordens atribuídas, diagnóstico, checklist, fotos, peças utilizadas e andamento.

Permissões serão verificadas no servidor; esconder um botão não será considerado controle de acesso.

## Fluxos do MVP

### Cliente e veículo

A recepção cadastra PF ou PJ e associa vários veículos. CPF, CNPJ, telefone, WhatsApp e placa têm normalização e validação brasileira. O histórico reúne orçamentos, ordens, inspeções, quilometragem e pagamentos por cliente e veículo.

### Orçamento

O orçamento registra reclamação, diagnóstico, validade, responsável e itens de peça ou mão de obra. Cada item tem quantidade, preço unitário, desconto, custo estimado e estado de aprovação. O total é calculado no servidor.

Estados:

- aguardando avaliação;
- aguardando aprovação;
- aprovado;
- recusado;
- expirado;
- convertido.

### Aprovação pública

Um link não enumerável abre somente o orçamento autorizado. O cliente aprova ou recusa itens, confirma a decisão e pode abrir o WhatsApp com mensagem preenchida. A confirmação é idempotente e auditada. Token expirado ou revogado não revela dados.

### Ordem de serviço

Itens aprovados são copiados para a OS, preservando preços históricos. Estados:

- aguardando avaliação;
- aguardando aprovação;
- aprovado;
- em execução;
- aguardando peça;
- concluído;
- entregue;
- cancelado.

A OS registra mecânico, previsão, observações internas, informações visíveis ao cliente, quilometragem, combustível, avarias, objetos e checklist de entrada e saída. Fotos são classificadas como antes ou depois.

### Agenda

A recepção agenda data e hora, cliente, veículo, serviço previsto, responsável e observações. A agenda usa horário de 24 horas, permite filtrar por dia e responsável e pode originar uma entrada ou OS sem duplicar cliente e veículo. Conflitos de horário são avisados, mas o administrador pode confirmá-los conscientemente.

### Estoque

Peças possuem fornecedor, custo, venda, saldo e mínimo. Entradas e ajustes geram movimentações auditáveis. A reserva ocorre na OS; a baixa definitiva ocorre ao consumir a peça. Cancelamentos liberam reservas sem apagar histórico.

### Pagamento e caixa

Uma OS aceita pagamentos parciais em dinheiro, Pix, cartão ou outros. O saldo é derivado dos pagamentos confirmados. O caixa diário resume entradas operacionais e emite recibo AutoBox 11. A interface declara que não substitui contabilidade ou documento fiscal.

### Comunicação

Modelos pt-BR geram URLs `wa.me` para:

- orçamento disponível;
- aguardando aprovação;
- serviço iniciado;
- veículo pronto;
- pagamento pendente;
- lembrete de manutenção.

WhatsApp Cloud API será uma evolução separada.

### Relatórios

O MVP inclui filtros por período e tenant para:

- faturamento recebido;
- peças e serviços mais vendidos;
- ticket médio;
- ordens por status;
- produtividade por mecânico;
- clientes com saldo pendente;
- veículos próximos da revisão;
- margem estimada de peças.

Os cálculos terão testes com valores conhecidos.

## Localização pt-BR

- documento HTML com `lang="pt-BR"`;
- textos, erros, validações e dados demo em português;
- data `dd/mm/aaaa`, hora de 24 horas e moeda `R$`;
- fuso `America/Sao_Paulo`;
- máscaras como ajuda visual, com valor normalizado no servidor;
- termos: orçamento, ordem de serviço, veículo, mecânico, peça, mão de obra, diagnóstico, aprovação e entrega;
- textos naturais em caixa de sentença;
- campos com rótulos visíveis e exemplos no placeholder.

## Interface Operate

A recepção terá navegação lateral compacta, busca, ações primárias claras e tabelas adaptáveis. O mecânico terá cartões de OS, alvos de toque de 44 px, ações de andamento e upload de foto acessíveis no celular.

Requisitos:

- navegação completa por teclado;
- foco visível;
- um `main` e um `h1` coerente por página;
- rótulos e erros anunciáveis;
- estados não dependem somente de cor;
- contraste WCAG AA;
- reflow sem rolagem horizontal em 320 px;
- inputs com 16 px no celular;
- números financeiros tabulares;
- movimento reduzido respeitado;
- sem efeitos decorativos que atrasem a operação.

## Dados de demonstração

O seed idempotente criará:

- tenant “AutoBox 11 — demonstração”;
- administrador, recepção e mecânico;
- clientes PF/PJ e veículos fictícios marcados como demonstração;
- serviços públicos confirmados, sem preços apresentados como reais;
- peças, estoque, orçamento, OS e pagamentos fictícios.

Credenciais serão derivadas de variáveis de ambiente de demonstração. A documentação versionada mostrará nomes de variáveis, não senhas reais.

## PDF e impressão

Orçamento, OS e recibo terão folha A4 com identidade AutoBox 11, dados configuráveis, itens, totais, decisões e aviso fiscal adequado. O navegador fornecerá impressão/PDF no MVP; geração assíncrona de PDF fica fora do primeiro corte se não for necessária para o critério de pronto.

## Etapas de implementação

1. Recriar ambiente, alinhar dependências, Docker Compose, PostgreSQL, migrations e healthcheck.
2. Corrigir autenticação, autorização, CSRF e isolamento multiempresa, com testes negativos.
3. Implementar clientes PF/PJ, veículos e histórico.
4. Implementar agenda, orçamento, itens e aprovação pública segura.
5. Implementar OS, estados, checklist, fotos e impressão.
6. Implementar fornecedores, estoque, reservas e baixas.
7. Implementar pagamentos, caixa, recibos e relatórios.
8. Aplicar pt-BR, identidade AutoBox 11, dados demo e mensagens WhatsApp.
9. Executar revisão de código, segurança, acessibilidade e interface.
10. Testar o fluxo completo no desktop e celular, corrigir defeitos e documentar operação.

Cada etapa deve manter testes existentes e adicionar testes do comportamento novo. Mudanças de schema são feitas somente por migrations.

## Verificação

Automação:

- testes unitários de regras, validação e cálculos;
- testes de integração de rotas, RBAC, tenant, CSRF e tokens;
- teste com PostgreSQL para migrations e constraints;
- lint e verificação de dependências;
- healthcheck do Compose.

Navegador:

- fluxo do administrador no desktop;
- aprovação pública em viewport de celular;
- fluxo do mecânico em viewport de celular;
- teclado, foco, zoom de 200% e largura de 320 px;
- impressão de orçamento, OS e recibo.

## Critério de aceite

Com um único comando documentado, o sistema sobe com banco persistente e fica saudável. Um administrador consegue:

1. entrar na AutoBox 11;
2. cadastrar cliente e veículo;
3. criar orçamento com serviço e peça;
4. abrir a aprovação pública no celular;
5. registrar aprovação individual;
6. converter em OS;
7. avançar até veículo pronto e entregue;
8. registrar pagamento parcial ou total via Pix;
9. consultar histórico e relatório do dia;
10. ver AutoBox 11 como marca principal e “Powered by Turnfy” discretamente.

## Fora do MVP

- NF-e, NFS-e, NFC-e e escrituração fiscal;
- contabilidade completa;
- conciliação bancária;
- WhatsApp Cloud API;
- aplicativo nativo;
- telemetria veicular;
- IA diagnóstica;
- marketplace de peças;
- múltiplas filiais avançadas.

## Entrega

A entrega final informará URL local, credenciais demo, comandos de início e parada, backup e restauração, funcionalidades concluídas, pendências, limitações, arquivos alterados, resultados dos testes e instruções para produção Linux.
