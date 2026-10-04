# random-tv

Streaming de vídeos pessoais armazenados localmente, funcionando como um **canal de televisão linear**.

Em vez de sortear um episódio quando o usuário acessa, o servidor mantém uma **programação contínua** (grade) no banco de dados. Ao entrar, o usuário cai no episódio que está no ar **no ponto correto** (offset), como uma TV de verdade.

> Ambiente alvo: **Linux Ubuntu via WSL2** no Windows 11, com **Docker + Docker Compose**.

---

## Sumário

1. [Requisitos](#1-requisitos)
2. [Instalação no WSL2](#2-instalação-no-wsl2)
3. [Instalação do Docker](#3-instalação-do-docker)
4. [Configuração](#4-configuração)
5. [Como iniciar](#5-como-iniciar)
6. [Como adicionar vídeos](#6-como-adicionar-vídeos)
7. [Como executar o scanner](#7-como-executar-o-scanner)
8. [Como acessar pela rede local](#8-como-acessar-pela-rede-local)
9. [Como criar usuário](#9-como-criar-usuário)
10. [Comandos úteis](#10-comandos-úteis)
11. [App para Android TV](#11-app-para-android-tv)

---

## Status das fases

| Fase | Conteúdo | Status |
|------|----------|--------|
| 1 | Estrutura, Docker Compose, FastAPI, PostgreSQL, SQLAlchemy, Alembic, Nginx, `/api/health` | ✅ Implementada |
| 2 | Usuários, autenticação, JWT | ✅ Implementada |
| 3 | Series, Episode, LibraryScanner, ffprobe | ✅ Implementada |
| 4 | SequentialProgrammer, SchedulerService (24h) | ✅ Implementada |
| 5 | `GET /api/channel/now` + reprodução MP4 com offset | ✅ Implementada |
| 6 | Frontend + player | ✅ Implementada |
| 7 | Painel administrativo | ✅ Implementada |

---

## 1. Requisitos

- **Windows 11** com virtualização habilitada na BIOS.
- **WSL2** com uma distribuição **Ubuntu**.
- **Docker** e **Docker Compose** (via Docker Desktop com backend WSL2, ou Docker Engine instalado dentro do Ubuntu).
- Espaço em disco suficiente para a sua biblioteca de vídeos.

### Dependências Python no Windows (desenvolvimento)

O container usa Python 3.12. Para instalar as dependências do backend
diretamente no Windows, também é possível usar Python 3.14 (64 bits).
Na pasta `random-tv`, crie um ambiente virtual:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Os pins de Psycopg, Pydantic e SQLAlchemy incluem suporte ao Python 3.14.
Versões antigas podem causar `No matching distribution found` para
`psycopg-binary` ou tentar compilar `pydantic-core` a partir do código-fonte.
Não é necessário instalar Rust para usar as dependências atuais no Windows
com Python 3.14 de 64 bits.

Para executar os testes do backend:

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m pytest
```

A instalação Python não substitui o PostgreSQL, o `ffprobe` nem os demais
serviços usados pela aplicação; para executar o sistema completo, siga
as instruções de Docker abaixo.

---

## 2. Instalação no WSL2

Em um PowerShell **como administrador**:

```powershell
wsl --install -d Ubuntu
```

Reinicie se solicitado. Depois abra o **Ubuntu** pelo menu Iniciar e crie seu usuário Linux.

Verifique:

```powershell
wsl --list --verbose
```

A distribuição deve aparecer com **VERSION 2**.

---

## 3. Instalação do Docker

Você tem duas opções:

**Opção A — Docker Desktop (recomendado no Windows)**

1. Instale o [Docker Desktop](https://www.docker.com/products/docker-desktop/).
2. Em *Settings → General*, habilite **Use the WSL 2 based engine**.
3. Em *Settings → Resources → WSL Integration*, habilite a distribuição **Ubuntu**.

**Opção B — Docker Engine dentro do Ubuntu (WSL2)**

Dentro do terminal do Ubuntu:

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl gnupg
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
sudo chmod a+r /etc/apt/keyrings/docker.gpg
echo \
  "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] \
  https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | \
  sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker $USER   # relogue depois disso
```

Confirme:

```bash
docker --version
docker compose version
```

---

## 4. Configuração

Clone/copie o projeto para dentro do **sistema de arquivos do WSL2** (ex.: `~/random-tv`) para ter melhor desempenho de I/O.

Copie o arquivo de exemplo e ajuste os valores:

```bash
cp .env.example .env
```

Edite o `.env` e defina **senhas fortes** e um `JWT_SECRET` longo e aleatório:

| Variável | Descrição |
|----------|-----------|
| `HTTP_PORT` | Porta HTTP publicada pelo nginx (padrão `8080`). |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | Credenciais do PostgreSQL. |
| `DATABASE_URL` | String de conexão usada pelo backend (aponta para o serviço `postgres`). |
| `JWT_SECRET` | Segredo para assinar tokens JWT. **Troque!** |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD` | Usuário admin inicial (criado no primeiro start — a partir da FASE 2). |
| `MEDIA_ROOT` | Caminho da biblioteca dentro dos containers (`/media`). |

> ⚠️ **Nunca** versione o `.env`. Ele já está no `.gitignore`.

---

## 5. Como iniciar

Na raiz do projeto (`random-tv/`):

```bash
docker compose up -d --build
```

Verifique os serviços:

```bash
docker compose ps
```

Teste o healthcheck:

```bash
curl http://localhost:8080/api/health
# {"status":"ok"}
```

Abra no navegador: **http://localhost:8080**

Para parar:

```bash
docker compose down
```

---

## 6. Como adicionar vídeos

Coloque seus arquivos dentro da pasta `media/` seguindo esta estrutura:

```
media/friends/season_01/S01E01.mp4
media/friends/season_01/S01E02.mp4
media/modern_family/season_01/S01E01.mp4
media/the_big_bang_theory/season_01/S01E01.mp4
media/todo_mundo_odeia_o_chris/season_01/S01E01.mp4
```

- A primeira pasta é o **slug da série**.
- `season_XX` define a **temporada**.
- `SxxEyy` no nome do arquivo define **temporada/episódio**.

A pasta `media/` é montada **somente leitura** dentro dos containers. Nenhum vídeo é convertido durante o scan.

---

## 7. Como executar o scanner

```bash
docker compose exec backend python -m app.services.library_scanner
```

O scanner percorre `/media`, extrai metadados via `ffprobe` (duração, resolução, codecs, bitrate, tamanho) e cadastra séries/episódios automaticamente.

---

## 8. Como acessar pela rede local

1. Descubra o IP da máquina host (Windows): `ipconfig` → endereço IPv4 (ex.: `192.168.0.10`).
2. Acesse de outro dispositivo na mesma rede: `http://192.168.0.10:8080`.
3. Se usar Docker Desktop no Windows, o encaminhamento do WSL2 normalmente já funciona. Caso não, libere a porta no **Firewall do Windows** para `HTTP_PORT`.

---

## 9. Como criar usuário

- Um usuário **ADMIN** inicial é criado automaticamente no primeiro start, usando `ADMIN_USERNAME` / `ADMIN_PASSWORD` do `.env` (seed idempotente).
- Login: `POST /api/auth/login` (form `username`/`password`) retorna um **JWT**. Use `Authorization: Bearer <token>` nas rotas protegidas; veja `GET /api/auth/me`.
- Usuários adicionais (roles `ADMIN` / `VIEWER`) poderão ser criados pelo painel administrativo (`/admin/users`) a partir da FASE 7.

---

## 10. Comandos úteis

```bash
# Subir / rebuildar
docker compose up -d --build

# Ver status e logs
docker compose ps
docker compose logs -f backend
docker compose logs -f nginx

# Parar / remover (mantém dados do Postgres no volume)
docker compose down

# Parar e APAGAR os dados do banco (volume)
docker compose down -v

# Shell no backend
docker compose exec backend sh

# Migrations (Alembic)
docker compose exec backend alembic upgrade head
docker compose exec backend alembic revision --autogenerate -m "mensagem"

# Testes (pytest)
docker compose exec backend pytest
```

---

## 11. App para Android TV

A pasta `android-tv/` contém um app nativo (Kotlin + ExoPlayer) para Android TV / Google TV / Fire TV.
Ao abrir, ele já entra no que está no ar, no ponto certo, e segue a programação sozinho.

**Compilar (Windows)**

Requisitos: JDK 17 em `%LOCALAPPDATA%\Programs\Java\jdk-17` e Android SDK em
`%LOCALAPPDATA%\Android\Sdk` (`platform-tools`, `platforms;android-35`, `build-tools;35.0.0`).

- No VS Code: `Ctrl+Shift+B` → **Android TV: compilar APK**.
- No terminal: `cd android-tv` e `.\gradlew.bat assembleDebug`.

O APK sai em `android-tv/app/build/outputs/apk/debug/app-debug.apk`.

**Instalar na TV**

- Copie o APK para um pendrive (ou use um app como *Send files to TV*) e abra-o na TV, permitindo
  a instalação de fontes desconhecidas; ou
- ative a depuração na TV (*Opções do desenvolvedor → Depuração USB/de rede*) e rode a task
  **Android TV: instalar na TV (adb)**, informando o IP da TV.

**Usar**

- Na primeira abertura, informe o endereço do servidor (ex.: `http://192.168.0.10:8080`), usuário e senha.
  Vale criar um usuário `VIEWER` só para a TV.
- **OK** mostra o que está passando; **segurar OK** (ou **MENU**) abre as configurações.
- O app consulta `/api/channel/now` a cada 30 s: troca de episódio quando a programação muda
  (ex.: **PULAR EPISÓDIO** no admin) e renova o login sozinho quando o token expira.

---

## Arquitetura (resumo)

- **nginx**: serve o frontend, encaminha `/api` para o FastAPI e serve `/media` **diretamente** com suporte a **HTTP Range Requests**.
- **backend (FastAPI)**: nunca carrega vídeos grandes em memória — apenas devolve a URL e o `offset_seconds`.
- **frontend (React + Vite + TS)**: SPA servida por um container próprio, atrás do nginx.
- **postgres**: guarda usuários, séries, episódios e a **grade de programação** (`schedule_items`).
- **Canal linear**: `GET /api/channel/now` calcula qual item está no ar e há quantos segundos começou.

### Rotas do frontend

- `/` — **Player** (login obrigatório). Abre o vídeo no `offset` retornado pelo backend; ao terminar o episódio, busca o próximo automaticamente. Controles de play/pause, volume e tela cheia. Arquitetura preparada para WebSocket (`src/api/socket.ts`).
- `/login` — autenticação (JWT).
- `/admin` — **painel administrativo** (somente `ADMIN`): Dashboard, Séries, Biblioteca (scan), Programação (com **PULAR EPISÓDIO**), Usuários e Configurações.

### Principais endpoints da API

| Método | Rota | Papel | Descrição |
|--------|------|-------|-----------|
| GET | `/api/health` | público | healthcheck |
| POST | `/api/auth/login` | público | login (form) → JWT |
| GET | `/api/auth/me` | autenticado | usuário atual |
| GET | `/api/channel/now` | autenticado | programa no ar + `offset_seconds` |
| GET | `/api/admin/dashboard` | ADMIN | episódio atual/próximo + contadores |
| GET/PATCH | `/api/admin/series` | ADMIN | listar / habilitar / peso |
| POST | `/api/admin/library/scan` | ADMIN | roda o LibraryScanner |
| GET | `/api/admin/schedule` | ADMIN | programação futura |
| POST | `/api/admin/channel/skip` | ADMIN | pula o episódio e recalcula |
| GET/POST/PATCH/DELETE | `/api/admin/users` | ADMIN | gestão de usuários |
