# VanFlow — Gestão Corporativa de Transporte

Protótipo funcional desenvolvido em **Django** para substituir o agendamento manual de vans via WhatsApp por uma plataforma web corporativa segura, auditável e preparada para escalar.

## O que já está funcionando no protótipo

* **Controle de Acesso (RBAC):** perfis separados para **Passageiro**, **Motorista** e **Administrador**, com filtro de rotas baseado em grupos de segurança (`SG_VAN_*`, pronto para integração com Entra ID / GIA).
* **Agenda e Reservas:**
  * Confirmação em **1 clique** baseada no padrão salvo do passageiro.
  * Regra de antecedência de 10 minutos para usuários pioneiros.
  * Trava de concorrência no banco (`select_for_update`) contra overbooking.
  * Múltiplas paradas ordenadas por rota, viagens de almoço independentes e alerta automático de viagem dispensada (0 passageiros).
* **Operação do Motorista:** destaque automático de paradas sem embarque (*"Pular parada"*), avisos rápidos de 1 toque e trava/destrava de lista.
* **Gestão e Auditoria (Admin):**
  * Painel de custos (combustível, pedágio, manutenção, carro extra/Uber) com upload de evidências renomeadas via UUID.
  * Exportação de relatórios em **CSV** (Reservas e Gastos) com proteção contra *CSV Injection*.
  * Trilha de auditoria (`AuditLog`) somente leitura no `/admin/`.
* **Novos Pontos:** solicitação e votação de novas paradas pela equipe, com aprovação (cria o ponto direto na rota), rejeição ou contraproposta editável pelo Admin.
* **Prévia Semanal & Carro Extra:** previsão de demanda dos próximos 5 dias e publicação de avisos de Uber Corporativo / Carro Extra.

## Segurança e LGPD desde o MVP

* Headers de segurança configurados via middleware (`CSP`, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, `X-Frame-Options: DENY`).
* Cookies `HttpOnly` e `SameSite=Lax`, com hardening HTTPS automático quando `DEBUG=False`.
* Validação estrita no backend (`full_clean`) para valores financeiros e extensões de upload.
* Exibição pública de passageiros restrita a **Nome + Inicial do Sobrenome** (LGPD).

---

## Como rodar localmente

```bash
# 1. Criar e ativar o ambiente virtual
python -m venv .venv

# Windows (PowerShell)
.venv\Scripts\Activate.ps1
# Linux / macOS
source .venv/bin/activate

# 2. Instalar dependências
pip install -r requirements.txt

# 3. Criar o banco local e popular dados de demonstração
python manage.py migrate
python seed_demo.py

# 4. Subir o servidor
python manage.py runserver