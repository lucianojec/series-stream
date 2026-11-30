# random-tv

Streaming de vídeos pessoais armazenados localmente, funcionando como uma **coleção de canais de TV ao vivo**. Cada canal é uma **série** ou uma **coleção de documentários**.

Depois do login (na TV ou no navegador), a pessoa **escolhe o que assistir** e cai no vídeo que está no ar naquele canal, **no ponto correto** (offset), como uma TV de verdade.

- Cada canal tem uma **programação própria**, guardada no banco e igual para todos os espectadores.
- O canal avança pelo relógio do servidor (UTC), **mesmo sem ninguém assistindo** ou com o backend desligado.
- **Série**: começa em um episódio aleatório, sorteado uma única vez; depois segue a ordem de temporada/episódio e, ao terminar, volta ao início.
- **Documentários**: ordem embaralhada, sem repetir nenhum item até completar a coleção; depois começa um novo ciclo embaralhado.

> Ambiente alvo: **Linux Ubuntu via WSL2** no Windows 11, com **Docker + Docker Compose**.

---

## Sumário

1. [Requisitos](#1-requisitos)
2. [Instalação no WSL2](#2-instalação-no-wsl2)
3. [Instalação do Docker](#3-instalação-do-docker)
4. [Configuração](#4-configuração)
5. [Como iniciar](#5-como-iniciar)
6. [Como adicionar vídeos e canais](#6-como-adicionar-vídeos-e-canais)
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
| 4 | Programação (24h) | ✅ Implementada |
| 5 | Reprodução MP4 com offset | ✅ Implementada |
| 6 | Frontend + player | ✅ Implementada |
| 7 | Painel administrativo | ✅ Implementada |
| 8 | Canais independentes (séries e documentários), escolha na web e na TV | ✅ Implementada |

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
| `MEDIA_HOST_DIR` | Pasta **do computador** com os vídeos, montada como `/media` nos containers (padrão `./media`). |
| `MEDIA_ROOT` | Caminho da biblioteca **dentro dos containers** (`/media`). Não precisa mudar. |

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

## 6. Como adicionar vídeos e canais

### Onde colocar os vídeos

A aplicação roda em Docker e só enxerga a pasta do computador que está **montada** nos containers.
Por padrão é a pasta `media/` do projeto, que aparece para o backend e para o nginx como `/media`,
sempre em modo **somente leitura**. **Uma pasta fora dessa montagem não fica visível para a aplicação**:
o navegador não consegue escolher uma pasta qualquer do Windows.

Para usar outra pasta do computador, defina `MEDIA_HOST_DIR` no `.env` e recrie os containers:

```bash
# .env — no WSL2, D:\Videos é /mnt/d/Videos
MEDIA_HOST_DIR=/mnt/d/Videos
```

```bash
docker compose up -d
docker compose exec backend ls /media   # confira se as pastas aparecem
```

O `docker-compose.yml` usa essa variável nos dois serviços que precisam da biblioteca (`backend` e
`nginx`). Se a pasta do Windows tiver espaços, coloque o valor entre aspas. Para reunir pastas de
discos diferentes, adicione mais uma linha de volume **nos dois serviços**, por exemplo
`- /mnt/e/Series/friends:/media/friends:ro` (crie antes a pasta vazia `friends` na biblioteca).

### Formato das pastas

```
media/
├── todo_mundo_odeia_o_chris/
│   ├── season_01/
│   │   ├── S01E01.mp4
│   │   └── S01E02.mp4
│   └── season_02/
├── friends/
│   └── season_01/
│       ├── S01E01.mp4
│       └── S01E02.mp4
└── documentarios/
    ├── Documentario A.mp4
    └── Documentario B.mp4
```

- **Série**: cada subpasta é uma temporada (o número vem do primeiro número do nome da pasta). Os
  episódios são numerados pela **ordem alfabética** dos arquivos, então os nomes são livres. Sem
  subpastas, todos os vídeos formam a temporada 1.
- **Documentários**: todos os vídeos da pasta (e das subpastas) formam uma única lista.
- Extensões reconhecidas: `.mp4`, `.mkv`, `.webm`, `.m4v`, `.avi` e `.mov`. Os arquivos são servidos
  como estão, sem conversão; o navegador ou a TV precisa suportar o formato.
- Links simbólicos são ignorados.

### Cadastrar um canal pelo admin

1. Copie os vídeos para a biblioteca, por exemplo `media/friends/season_01/…`.
2. Entre como `ADMIN` e abra **Admin → Canais**.
3. Informe o nome (`Friends`), o tipo (**Série** ou **Coleção de documentários**) e a pasta, que é
   relativa a `/media` (`friends`). O campo sugere as pastas visíveis e quantos vídeos cada uma tem.
4. Clique em **Cadastrar e escanear**. O resultado mostra arquivos encontrados, vídeos cadastrados e erros.

O canal aparece para assistir quando está **habilitado** e tem **pelo menos um vídeo disponível**.
Você pode cadastrá-lo antes de copiar os vídeos: ele fica pendente até um scan encontrar algum.

| Estado no admin | Significado |
|-----------------|-------------|
| Pronto para assistir | há vídeos disponíveis e habilitados |
| Aguardando arquivos | a pasta existe, mas nenhum scan encontrou vídeos válidos nela |
| Pasta não encontrada | a pasta cadastrada não existe dentro de `/media` |
| Todos os vídeos desabilitados | há arquivos, mas o administrador desabilitou todos |
| Raiz de mídia inacessível | `/media` não está montada ou não pode ser lida |

Os caminhos são sempre relativos a `/media`: caminhos absolutos, `..` e links são recusados, e dois
canais não podem usar a mesma pasta (nem uma dentro da outra).

### Arquivos removidos

- Vídeos que somem ou não podem ser lidos ficam **indisponíveis**, sem apagar registros nem metadados,
  e voltam quando um scan os encontra de novo. A opção **Habilitado** do canal não é alterada.
- Se o vídeo no ar some, o servidor confirma a ausência e avança **somente aquele canal**.
- Se `/media` estiver inacessível, ou vazia com vídeos já cadastrados (montagem que falhou), o scan
  **falha com uma mensagem clara e não muda nada**.

---

## 7. Como executar o scanner

- **Um canal**: **Admin → Canais → Escanear**.
- **Biblioteca inteira**: **Admin → Biblioteca → Escanear biblioteca**, ou pelo terminal:

```bash
docker compose exec backend python -m app.services.library_scanner
```

O scan lê os metadados com `ffprobe` (duração, resolução, codecs, bitrate, tamanho) e nunca altera,
move ou converte os vídeos. O scan da biblioteca passa por todos os canais e cadastra como série as
pastas da raiz que têm vídeos e ainda não pertencem a um canal; canais já cadastrados não são duplicados.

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

**Compilar (Windows)**

Requisitos: JDK 17 em `%LOCALAPPDATA%\Programs\Java\jdk-17` e Android SDK em
`%LOCALAPPDATA%\Android\Sdk` (`platform-tools`, `platforms;android-35`, `build-tools;35.0.0`).

- No VS Code: `Ctrl+Shift+B` → **Android TV: compilar APK**. Se o seu JDK 17 estiver em outra pasta,
  ajuste `JAVA_HOME` em `.vscode/tasks.json`.
- No terminal (com `JAVA_HOME` apontando para o JDK 17):

```powershell
cd android-tv
$env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"
.\gradlew.bat assembleDebug
```

O APK sai em `android-tv/app/build/outputs/apk/debug/app-debug.apk`.

**Instalar na TV**

- Copie o APK para um pendrive (ou use um app como *Send files to TV*) e abra-o na TV, permitindo
  a instalação de fontes desconhecidas; ou
- ative a depuração na TV (*Opções do desenvolvedor → Depuração USB/de rede*) e rode a task
  **Android TV: instalar na TV (adb)**, informando o IP da TV.

**Instalar como atualização**

Atualize **primeiro o servidor** (`docker compose up -d --build`) e depois o app: a versão nova precisa
da API de canais, e a antiga passa a pedir a atualização. Instale o APK por cima, sem desinstalar:

```powershell
adb connect 192.168.0.50:5555
adb -s 192.168.0.50:5555 install -r app\build\outputs\apk\debug\app-debug.apk
```

O endereço do servidor e as credenciais são mantidos. O Android só aceita a atualização se o APK for
assinado com a **mesma chave** do instalado; o APK de debug usa `%USERPROFILE%\.android\debug.keystore`,
que é diferente em cada computador. Se aparecer `INSTALL_FAILED_UPDATE_INCOMPATIBLE`, copie essa chave
do computador que gerou o APK anterior e compile de novo, ou desinstale o app da TV antes (nesse caso
é preciso informar o servidor e a senha outra vez).

**Usar**

- Na primeira abertura, informe o endereço do servidor (ex.: `http://192.168.0.10:8080`), usuário e senha.
  Vale criar um usuário `VIEWER` só para a TV.
- Depois de conectar, e **sempre que o app é aberto**, aparece a escolha de canais: **setas** para
  navegar, **OK** para assistir, **Voltar** para sair. O app nunca abre direto no último canal.
- No player: **OK** mostra o que está passando, **Voltar** retorna aos canais e **segurar OK** (ou
  **MENU**) abre as configurações, que também estão na tela de canais.
- O app consulta `/api/channels/{id}/now` a cada 30 s: troca de episódio quando a programação do canal
  muda (ex.: **PULAR EPISÓDIO** no admin) e renova o login sozinho quando o token expira.
- Se um vídeo falhar, o app consulta a programação mais uma vez; se o erro continuar, ou se o canal
  ficar indisponível, mostra uma mensagem com **Tentar novamente** e **Voltar aos canais**.

---

## Arquitetura (resumo)

- **nginx**: serve o frontend, encaminha `/api` para o FastAPI e serve `/media` **diretamente** com suporte a **HTTP Range Requests**.
- **backend (FastAPI)**: nunca carrega vídeos grandes em memória — apenas devolve a URL e o `offset_seconds`.
- **frontend (React + Vite + TS)**: SPA servida por um container próprio, atrás do nginx.
- **postgres**: guarda usuários, canais (`series`), episódios, o sorteio de cada canal (`channel_states`) e a **grade de cada canal** (`schedule_items`).
- **Canais lineares**: a grade de um canal sempre continua de onde o último item terminou, nunca do horário da requisição. O sorteio inicial e os embaralhamentos derivam de uma semente salva uma única vez. `GET /api/channels/{id}/now` calcula qual item está no ar e há quantos segundos começou.

### Atualizando de uma versão com canal único

A migração `0004_channels` roda sozinha ao subir o backend. Usuários, séries, temporadas, episódios e
metadados são preservados: cada série existente vira um canal do tipo **Série**, com a pasta que já usava.
Somente a antiga grade global (`schedule_items`) é descartada, e cada canal ganha a sua. Por segurança,
faça um backup antes: `docker compose exec postgres pg_dump -U randomtv randomtv > backup.sql`.

### Rotas do frontend

- `/` — **escolha de canais** (login obrigatório): nome, tipo, quantidade de vídeos e o que está no ar.
- `/channels/:id` — **Player** do canal. Abre o vídeo no `offset` retornado pelo backend e segue a programação; ao voltar para a aba, alcança o ponto atual. Se o vídeo for pausado, **Ir ao vivo** retorna ao ponto atual do canal. Controles de play/pause, volume e tela cheia. Arquitetura preparada para WebSocket (`src/api/socket.ts`).
- `/login` — autenticação (JWT).
- `/admin` — **painel administrativo** (somente `ADMIN`): Dashboard (estado de cada canal), Canais (cadastro e scan), Biblioteca (pastas visíveis e scan completo), Programação por canal (com **PULAR EPISÓDIO**, que afeta só o canal selecionado), Usuários e Configurações.

### Principais endpoints da API

| Método | Rota | Papel | Descrição |
|--------|------|-------|-----------|
| GET | `/api/health` | público | healthcheck |
| POST | `/api/auth/login` | público | login (form) → JWT |
| GET | `/api/auth/me` | autenticado | usuário atual |
| GET | `/api/channels` | autenticado | canais habilitados com vídeos disponíveis |
| GET | `/api/channels/{id}/now` | autenticado | programa no ar no canal + `offset_seconds` |
| GET | `/api/admin/dashboard` | ADMIN | estado de cada canal + contadores |
| GET/POST | `/api/admin/series` | ADMIN | listar / cadastrar canais |
| GET/PATCH | `/api/admin/series/{id}` | ADMIN | detalhes / alterar nome, tipo, pasta, habilitado |
| POST | `/api/admin/series/{id}/scan` | ADMIN | escaneia a pasta de um canal |
| PATCH | `/api/admin/episodes/{id}` | ADMIN | habilitar/desabilitar ou renomear um episódio |
| GET | `/api/admin/media/folders` | ADMIN | pastas visíveis dentro de `/media` |
| POST | `/api/admin/library/scan` | ADMIN | escaneia a biblioteca inteira |
| GET | `/api/admin/schedule?channel_id=` | ADMIN | programação futura de um canal |
| POST | `/api/admin/channels/{id}/skip` | ADMIN | pula o episódio daquele canal |
| GET/POST/PATCH/DELETE | `/api/admin/users` | ADMIN | gestão de usuários |
