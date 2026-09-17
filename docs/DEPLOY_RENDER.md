# Deploy gratuito — AutoBox 11 (Render)

## O que sobe

- Web Service Free (HTTPS)
- PostgreSQL Free (expira ~30 dias)

## Limitações

- O site **dorme** após ~15 minutos sem acesso; a 1ª visita pode levar ~1 minuto.
- Banco Free expira em ~30 dias (upgrade ou exportar backup antes).
- Uploads de imagens no disco local **não** persistem no plano free.

## Passos no Render

1. Publique este repositório no GitHub.
2. Em [https://dashboard.render.com](https://dashboard.render.com) → **New** → **Blueprint**.
3. Selecione o repositório e confirme `render.yaml`.
4. Defina as variáveis manuais:
   - `APP_BASE_URL` = URL gerada pelo Render (ex.: `https://autobox11.onrender.com`)
   - `AUTOBOX_ADMIN_EMAIL` / `AUTOBOX_ADMIN_PASSWORD` (≥ 12 caracteres)
   - opcional: recepção e mecânico
5. Após o deploy, no Shell do serviço (se disponível) ou via one-off:
   ```bash
   flask --app wsgi:application seed-demo
   ```
   Se não houver shell, o seed pode ser feito localmente apontando `DATABASE_URL` externo do Render.

6. Abra `https://<seu-servico>.onrender.com/auth/login`.

## Health

- `GET /health/live`
- `GET /health/ready`
