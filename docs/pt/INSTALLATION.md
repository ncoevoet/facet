# Instalação

> 🌐 [English](../INSTALLATION.md) · [Français](../fr/INSTALLATION.md) · [Deutsch](../de/INSTALLATION.md) · [Italiano](../it/INSTALLATION.md) · [Español](../es/INSTALLATION.md) · **Português** · [简体中文](../zh/INSTALLATION.md)

O Facet roda na sua própria máquina. Escolha a seção que combina com a sua configuração e
copie o bloco. A parte [Avançado](#avançado) só é necessária quando você precisar dela.

## Qual instalação é para mim?

Os dois caminhos executam o mesmo Facet; eles trocam simplicidade de instalação por
desempenho. Escolha o que combina com você.

| | Docker | Sem Docker |
|---|---|---|
| Instalação | Um comando: tudo vem na imagem | `install.sh` (Linux, macOS), o app para macOS ou o instalador do Windows cria um ambiente Python na máquina |
| [Atualização](#atualização) | Baixar a nova imagem | Atualizar o código e rodar `install.sh` de novo, ou instalar o novo app para macOS ou o novo instalador do Windows |
| Desempenho | Um container fica entre o Facet e seus arquivos e sua placa de vídeo; no Windows ele roda dentro do WSL2 | O Facet usa diretamente a placa de vídeo e os arquivos da máquina |

| A sua situação | Vá para |
|----------------|-------|
| Windows, Linux ou um Mac Intel, em um container | [Instalar com Docker](#instalar-com-docker) |
| Windows, macOS ou Linux, sem containers | [Instalar sem Docker](#instalar-sem-docker) |
| Um Mac com Apple Silicon, sem terminal | [App para macOS](#app-para-macos) |
| Um NAS, ou um servidor que você quer acessar de outras máquinas | [Implantação](DEPLOYMENT.md) |

## Qual perfil combina com o meu hardware?

Um *perfil* é um conjunto de modelos de IA dimensionado para a sua máquina. Você escolhe um na
instalação e pode trocá-lo depois.

| O seu hardware | Perfil | O que você ganha |
|---------------|---------|--------------|
| Sem placa de vídeo | `legacy` | Pontuação, rostos, triagem e busca funcionam, só que mais devagar. Legendas, críticas e tags escritas por um modelo de visão precisam de `12gb` ou mais, ou de um [servidor remoto](CONFIGURATION.md#vlm-backend). |
| Placa NVIDIA, 6–11,5 GB | `8gb` | Os modelos do `legacy`, executados na placa de vídeo. |
| Placa NVIDIA, 11,5–14 GB | `12gb` | Os mesmos modelos que `16gb`, executados em mais passagens. |
| Placa NVIDIA, 14–20 GB | `16gb` | A pontuação mais robusta, além de tags e legendas de IA. |
| Placa NVIDIA, 20 GB ou mais | `24gb` | Os modelos maiores, além de explicações escritas sobre a composição. |
| Mac com Apple Silicon (M1–M4) | escolhido para você | Usa os núcleos gráficos do Mac; perfil dimensionado pela memória. |

Não sabe quanta memória a sua placa tem? Use o bloco *Detectar automaticamente* abaixo.

## Instalar com Docker

Você precisa do [Docker](https://docs.docker.com/get-started/get-docker/). Com uma placa NVIDIA, você
também precisa do
[NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html).
No Windows, isso significa rodar o Facet dentro do WSL2
([guia passo a passo](DEPLOYMENT.md#windows-wsl2-com-uma-gpu-nvidia)).

No Linux, depois de instalar o Container Toolkit, registre-o no Docker e reinicie o daemon:

```bash
sudo nvidia-ctk runtime configure --runtime=docker && sudo systemctl restart docker
docker run --rm --gpus all nvidia/cuda:12.6.0-base-ubuntu24.04 nvidia-smi
```

O segundo comando precisa imprimir a sua placa. Se ele falhar, os blocos de GPU abaixo também não vão funcionar.

Cada bloco parte do zero. Escolha **um**.

### Detectar meu hardware automaticamente

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
cp .env.example .env          # abra o .env e defina PHOTOS_DIR para a pasta das suas fotos
docker compose up -d
```

Abra <http://localhost:5000>.

### Sem placa de vídeo

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
cp .env.example .env          # abra o .env e defina PHOTOS_DIR para a pasta das suas fotos
docker compose -f docker-compose.yml -f docker-compose.legacy.yml up -d
```

Abra <http://localhost:5000>.

### Placa de vídeo de 8 GB

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
cp .env.example .env          # abra o .env e defina PHOTOS_DIR para a pasta das suas fotos
docker compose -f docker-compose.yml -f docker-compose.8gb.yml up -d
```

Abra <http://localhost:5000>.

### Placa de vídeo de 16 GB

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
cp .env.example .env          # abra o .env e defina PHOTOS_DIR para a pasta das suas fotos
docker compose -f docker-compose.yml -f docker-compose.16gb.yml up -d
```

Abra <http://localhost:5000>.

### Placa de vídeo de 24 GB

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
cp .env.example .env          # abra o .env e defina PHOTOS_DIR para a pasta das suas fotos
docker compose -f docker-compose.yml -f docker-compose.24gb.yml up -d
```

Abra <http://localhost:5000>.

### Placa NVIDIA mais antiga (Maxwell, Pascal, Volta)

Os blocos de GPU acima e o `docker-compose.gpu.yml` baixam `ghcr.io/ncoevoet/facet:latest-cuda`,
que cobre `sm_75`-`sm_120` (de Turing a Blackwell).

Para uma placa Maxwell, Pascal (série GTX 900/10) ou Volta (por exemplo, uma Titan V), edite a linha
`image:` do arquivo compose que você usou (`docker-compose.8gb.yml`, `.12gb.yml`, `.16gb.yml`, `.24gb.yml` ou
`.gpu.yml`) antes de executar `docker compose up -d`:

- de `ghcr.io/ncoevoet/facet:latest-cuda`
- para `ghcr.io/ncoevoet/facet:latest-cuda-legacy` (`sm_50`-`sm_90`, de Maxwell a Hopper)

Essa tag de imagem `-cuda-legacy` não tem relação com `docker-compose.legacy.yml`, que seleciona
o perfil `legacy` somente CPU. Placas mais antigas que Maxwell (Kepler, Fermi) não têm imagem
CUDA: use o bloco [Sem placa de vídeo](#sem-placa-de-vídeo).

### Comandos do dia a dia

A galeria fica vazia até você pontuar suas fotos. Dentro do Docker, a sua pasta de fotos é
sempre `/data/photos`:

```bash
docker compose exec -u facet facet python facet.py /data/photos   # pontue suas fotos
docker compose logs -f                                            # acompanhe o que está acontecendo
docker compose down                                               # pare o serviço
```

Sempre adicione `-u facet` ao `docker compose exec`. Um `exec` simples roda como root e pode
deixar arquivos de propriedade do root (um download de modelo, por exemplo) que o visualizador
não consegue ler depois.
Todo comando `python facet.py …` ou `python database.py …` nesta documentação recebe o mesmo
prefixo no Docker, e todo caminho nele é um caminho dentro do contêiner.

Para iniciar de novo, execute novamente a linha `docker compose … up -d` que você usou acima. Se você usa os
blocos de GPU, [coloque a lista de `-f` no `.env`](#mais-pastas-de-fotos-e-overrides-locais) para que um
simples `docker compose up -d` baste.

Para escanear pelo navegador, declare a pasta em `./facet-config/scoring_config.json`.
Adicione estas chaves ao bloco `viewer` dele, ao lado do `edition_password` que já está lá:

```json
{
  "viewer": {
    "scan_directories": ["/data/photos"],
    "features": {
      "show_scan_button": true
    }
  }
}
```

Use o caminho dentro do contêiner (`/data/photos`), não o do host. Execute
`docker compose restart facet` (o visualizador lê o arquivo só quando inicia) e desbloqueie a edição no menu do usuário com a senha de
edição (`docker compose logs facet` mostra a que foi exibida na primeira inicialização). **Escaneie fotos para começar** aparece então na galeria vazia. Veja
[Disparo de Varredura](VIEWER.md#disparo-de-varredura).

## Instalar sem Docker

### Linux

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
bash install.sh
```

O `install.sh` exige Node.js **24.15.0 ou mais recente dentro da série 24.x** e npm para compilar a galeria;
ele verifica isso antes de instalar os pacotes. Detecta a sua placa de vídeo, instala os pacotes correspondentes e compila a
galeria web. Depois, toda vez:

```bash
source venv/bin/activate
python facet.py /path/to/your/photos   # pontue suas fotos
python viewer.py                       # inicie a galeria
```

Abra <http://localhost:5000>.

### App para macOS

O Facet.app é um app da barra de menus para Macs com Apple Silicon no macOS 15 ou mais recente. Ele
configura o Facet na primeira vez que é aberto e depois mantém a galeria rodando em segundo plano.

**Obtendo o app.** Os GitHub Releases posteriores à 1.31.0 trazem a imagem de disco,
`Facet-<version>-<commit>.dmg`, entre os seus assets, com o checksum em `SHA256SUMS`. `gh attestation verify Facet-<version>-<commit>.dmg --repo ncoevoet/facet` confirma que foi gerada pelo workflow de publicação deste repositório. Para gerar uma
você mesmo, use `macos/build-app.sh`, que precisa das Xcode Command Line Tools (`xcode-select --install`)
e da galeria já compilada (`cd client && npm ci && npm run build`, com Node.js 24). Ele empacota os
arquivos do commit atual e grava `macos/out/Facet-<version>-<commit>.dmg`.

**Primeira abertura.** Abra a imagem de disco e arraste o Facet para Aplicativos. O app não é
notarizado, então o macOS bloqueia uma cópia baixada: abra-o uma vez e depois escolha **Abrir Mesmo
Assim** em Ajustes do Sistema, Privacidade e Segurança. Uma janela então conduz a configuração. Ela
baixa os pacotes de que o Facet precisa (cerca de 450 MB, 1,5 GB depois de instalados), pede as suas
pastas de fotos e verifica a GPU. A primeira varredura também baixa os modelos, de 4 a 16 GB conforme
a memória do Mac.

| Pasta | Conteúdo |
|---|---|
| `~/Library/Application Support/Facet/venv` | o ambiente Python, recriado quando uma atualização muda as dependências do Facet ou o app é movido |
| `~/Library/Application Support/Facet/library` | o banco de dados (`photo_scores_pro.db`) |
| `~/Library/Application Support/Facet/config` | `scoring_config.json` |
| `~/Library/Application Support/Facet/models`, `huggingface`, `torch` | os modelos baixados |
| `~/.insightface` | os modelos de rosto, onde o InsightFace sempre os guarda (cerca de 300 MB) |
| `~/Library/Logs/Facet` | `setup.log`, `viewer.log` e o `viewer.previous.log` da execução anterior |

**No dia a dia.** O ícone de câmera na barra de menus abre a galeria, adiciona pastas, faz a varredura
de todas e mostra os logs. A galeria responde somente neste Mac, na porta usada da última vez se ela
ainda estiver livre, senão na primeira porta a partir da 5000 em que nada mais esteja escutando (o
AirPlay, ou um visualizador iniciado em um terminal, costuma ocupar a 5000). O app ativa `viewer.trusted_local_editing`, então o navegador que ele abre pode editar e iniciar varreduras sem senha. Ele também dá à galeria uma chave que só a sua conta de usuário consegue ler (`access.key` na pasta de dados dele): o menu abre a galeria uma vez com ela, o navegador a guarda como cookie e qualquer pedido sem ela é recusado com um aviso para abrir o Facet pela barra de menus. Isso deixa de fora outros dispositivos, as outras contas deste Mac e páginas da web que tentem alcançar a galeria, enquanto os assistentes continuam usando os próprios tokens em `/mcp`. **Abrir o Facet** usa o seu navegador padrão; outro navegador mostra esse aviso. Se você definir `viewer.password` ou `viewer.edition_password`, a confiança é desligada e o menu não consegue mais iniciar varreduras nem acompanhá-las, então inicie-as pelo navegador. Adicionar uma pasta reinicia a galeria; se houver uma varredura em andamento, a reinicialização espera essa varredura terminar. As bibliotecas do app Fotos da Apple são ignoradas: aponte o Facet para
pastas de fotos comuns.

**Atualizando.** Uma vez por dia o app pergunta ao GitHub pela versão mais recente, e o menu oferece **Atualizar para o Facet …** quando há uma; **Procurar atualizações…** pergunta de imediato. A atualização descarrega a imagem de disco da versão, confere-a com o `SHA256SUMS` da versão, o ID do pacote, a versão e a assinatura, substitui o app e volta a abri-lo; se alguma verificação falhar, o app instalado mantém-se. Desligue a verificação diária com `defaults write io.github.ncoevoet.facet AutomaticUpdateChecks -bool false`. Arrastar a nova versão por cima da antiga continua funcionando. Quando uma atualização precisa de um novo
ambiente, a janela de configuração abre na etapa de download; a sua biblioteca, a configuração e os
modelos continuam onde estão. O app tem assinatura ad hoc, então depois de uma atualização o macOS
pode pedir de novo acesso a pastas protegidas, como Documentos. Imediatamente antes de instalar, o Facet volta a verificar se está a decorrer uma análise. Se o menu não conseguir consultar o estado (por exemplo, porque definiu uma palavra-passe para o visualizador), aguarde pelo fim das análises, feche o Facet e instale a atualização manualmente.

**Desinstalando.** Encerre o Facet pelo menu dele, apague o app e depois apague
`~/Library/Application Support/Facet`, `~/Library/Caches/Facet` e `~/Library/Logs/Facet`.
Apague também `~/.insightface`, a menos que outra instalação do Facet neste Mac ainda o use.

### macOS a partir de um clone

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
bash install.sh
```

Em um Apple Silicon, isso usa os núcleos gráficos automaticamente. Depois, toda vez:

```bash
source venv/bin/activate
python facet.py /path/to/your/photos   # pontue suas fotos
python viewer.py                       # inicie a galeria
```

Abra <http://localhost:5000>.

> **A porta 5000 já está em uso?** O macOS a usa para o AirPlay. Execute
> `python viewer.py --port 5001` e abra <http://localhost:5001>.

### Windows

Um instalador por usuário (MSI) instala o Facet sem direitos de administrador:

| Pasta | Conteúdo |
|---|---|
| `%LOCALAPPDATA%\Facet\app` | o programa, substituído a cada atualização |
| `%LOCALAPPDATA%\Facet\venv` | o ambiente Python, criado quando o instalador termina |
| `%LOCALAPPDATA%\Facet\data` | o banco de dados (`photo_scores_pro.db`) e os logs |
| `%LOCALAPPDATA%\Facet\config` | `scoring_config.json` |

**Obter o instalador.** Nenhuma versão publicada o inclui ainda. Gere-o a partir de um clone
com `installer\build-msi.ps1` (precisa do WiX 3.14, do `uv` e do cliente compilado, e indica
onde obter o WiX), ou baixe o artefato `facet-msi` de uma execução do workflow *Windows install
(MSI)*. A compilação precisa do Node.js 24.15.0 ou mais recente dentro da série 24.x para o cliente.

**Primeira execução.** O instalador inicia a criação do ambiente Python assim que termina. O ambiente tem cerca de 6 GB, e o cache de download do uv
(`%LOCALAPPDATA%\uv\cache`) ocupa quase o mesmo. O item *Facet* do menu Iniciar executa a
configuração se ela nunca foi concluída, e de novo após uma atualização que mude as
dependências do Facet. Ele escolhe a versão do PyTorch para sua placa NVIDIA e o driver dela
como o `install.sh` faz, ou a versão para CPU sem placa NVIDIA. Se a versão para GPU instalada
não alcançar a placa, a instalação para e explica: atualize o driver, ou rode `Setup-Facet.ps1
-Force -Cpu`.

Se a galeria não consegue iniciar (porta em uso, falha na configuração, sem resposta após 90
s), a janela do item do menu Iniciar mostra o erro e espera por Enter. Após 90 s sem resposta,
a galeria continua em execução e ainda pode subir.

**No dia a dia:**

```powershell
cd "$env:LOCALAPPDATA\Facet\app\installer"
.\Scan-Facet.ps1 "\\NAS\Photos"   # pontuar fotos; argumentos extras vão para o facet.py
.\Start-Facet.ps1                # a galeria, em http://localhost:5000
.\Stop-Facet.ps1                 # parar a galeria e qualquer varredura
```

A galeria só responde neste computador. `Start-Facet.ps1 -Lan` a abre para outros
dispositivos e se recusa a iniciar enquanto `viewer.password` não estiver definido na
configuração.

**Uma só grafia por pasta.** O Facet guarda cada foto com o caminho pelo qual ela foi varrida:
`\\NAS\Photos` e o mesmo compartilhamento mapeado como `Z:\` são, para ele, duas pastas
diferentes, e varrer as duas adiciona cada foto duas vezes. Escolha uma e mantenha.

**Computadores gerenciados.** Os atalhos executam os scripts PowerShell não assinados do Facet com `-ExecutionPolicy Bypass`. Uma política de execução definida por Política de Grupo tem prioridade, então em um PC gerenciado os scripts podem não rodar; peça ao administrador para permiti-los.

**Desinstalar** (Configurações, Aplicativos) para o Facet e remove o programa, os atalhos, o
ambiente Python e o ExifTool (também sob um `FACET_HOME` próprio), e mantém `data` e `config`. O
que ele não conseguir apagar fica listado em `data\logs\uninstall.log`. O cache de download do uv
(`%LOCALAPPDATA%\uv\cache`) e os modelos baixados ficam (`.cache`, `.insightface` na sua pasta de
usuário). Uma atualização mantém uma pasta de instalação personalizada e só prepara o ambiente de
novo quando as dependências do Facet mudaram.

**Trazer uma biblioteca do Docker.** O banco de dados guarda o caminho completo de cada foto,
e a instalação do Windows vê as mesmas fotos em outro (`\\NAS\Photos\...` em vez de
`/data/photos/...`). Copie o banco para `data`, pare o Facet e reescreva os caminhos,
primeiro em simulação:

```powershell
cd "$env:LOCALAPPDATA\Facet\app"
..\venv\Scripts\python.exe scripts\rewrite_db_paths.py ..\data\photo_scores_pro.db /data/photos "\\NAS\Photos" --dry-run
..\venv\Scripts\python.exe scripts\rewrite_db_paths.py ..\data\photo_scores_pro.db /data/photos "\\NAS\Photos"
```

A ferramenta guarda uma cópia do banco (`photo_scores_pro.db.before-rewrite-<hora>`), se recusa
a mesclar uma foto já varrida no novo caminho e esvazia o índice vetorial, que
`..\venv\Scripts\python.exe database.py --db ..\data\photo_scores_pro.db --populate-vec`
reconstrói. O histórico de desfazer de antes da mudança deixa de valer. Estes comandos
pressupõem a pasta de instalação padrão. Um prefixo antigo e um novo em que um está dentro do
outro (por exemplo, `D:\Photos` para `D:\Photos\new`) são recusados; passe por um prefixo
temporário.

O Docker também funciona no Windows; para uma placa NVIDIA, siga o [guia do WSL2](DEPLOYMENT.md#windows-wsl2-com-uma-gpu-nvidia).

## Atualização

Faça antes uma cópia da biblioteca. Uma versão nova pode mudar o formato dela, e um Facet mais
antigo pode não conseguir lê-la depois. Espere terminar o escaneamento em andamento.

**Docker**, na pasta `facet`:

```bash
docker compose exec -u facet facet python database.py --backup   # copia a biblioteca
git pull                                                         # novos arquivos compose
docker compose pull                                              # nova imagem
docker compose up -d                                             # reinicia com ela
```

- Iniciou com uma lista de `-f`? Passe a mesma lista em todos os comandos, ou [defina-a uma vez no `.env`](#mais-pastas-de-fotos-e-overrides-locais).
- O `git pull` se recusa porque você editou um arquivo compose, por exemplo a linha `image:`? Execute
  `git stash`, depois `git pull`, depois `git stash pop`.
- O log do escaneamento mostra `Permission denied` para um modelo? Um comando anterior rodou como root (um
  `exec` simples, sem `-u facet`) e deixou arquivos de modelos que só o root pode alterar. Passe-os para
  o `facet`, uma única vez:
  ```bash
  docker compose exec -u root facet chown -R facet:facet /home/facet/.cache /home/facet/.insightface /app/pretrained_models
  ```

**Linux ou macOS, a partir de um clone.** Pare o visualizador e então:

```bash
venv/bin/python database.py --backup   # copia a biblioteca
git pull
bash install.sh                        # novos pacotes e galeria
venv/bin/python viewer.py              # inicia a galeria
```

**App para macOS.** Escolha **Atualizar para o Facet …** no menu dele ([detalhes](#app-para-macos)). Para ter uma cópia, feche
o Facet e duplique antes a pasta `library` dele.

**Windows.** Feche o Facet, copie a pasta `data` dele e execute o novo instalador por cima do antigo
([detalhes](#windows)).

A cópia é gravada ao lado da biblioteca como `photo_scores_pro.db.backup-<time>`; as três últimas são
mantidas. A primeira inicialização de uma versão nova pode levar alguns minutos em uma biblioteca grande enquanto
a converte: veja [Atualizar a partir da 1.33 ou anterior](DEPLOYMENT.md#atualizar-a-partir-da-133-ou-anterior).

**Para voltar atrás,** pare o Facet e instale primeiro a versão anterior (em um clone, por exemplo
`git checkout v1.33.1` e depois `bash install.sh`): uma versão nova converteria a biblioteca de novo na próxima
inicialização. Depois apague `photo_scores_pro.db-wal` e `photo_scores_pro.db-shm`, se existirem, e copie
o backup sobre `photo_scores_pro.db`. Deixados ali por uma atualização interrompida, os dois arquivos danificariam
a biblioteca. Em um clone, execute `git checkout master` antes do próximo `git pull`.

## Primeira execução: o que esperar

- **Um download.** A primeira varredura baixa os modelos do seu perfil: cerca de 3,8 GB para
  `legacy`, 3,8 GB para `8gb`, 11,4 GB para `12gb`/`16gb`, 16,2 GB para `24gb`
  ([Tamanhos de download](#tamanhos-de-download)). Isso acontece uma vez.
- **Sem configuração para varrer.** O Facet cria o seu banco de dados na primeira varredura.
- **Somente leitura até você definir uma senha.** Para editar (avaliar, selecionar, álbuns, pessoas), defina
  `viewer.edition_password` em `scoring_config.json` e reinicie o visualizador. Com o
  `docker-compose.yml` incluído, a imagem gera uma na primeira inicialização.
- **Suas fotos não são modificadas.** A varredura apenas as lê. Gravar notas e palavras-chave
  de volta nos arquivos é uma ação separada, que você ativa ([Interop](INTEROP.md)).
- **Tempo.** Uma primeira varredura de uma biblioteca grande demora, mais em um processador do que em uma
  placa de vídeo. Você pode navegar pela galeria enquanto ela trabalha.

## Verificar se funcionou

```bash
python facet.py --doctor                             # sem Docker
docker compose exec -u facet facet python facet.py --doctor   # com Docker
```

Isso mostra a sua placa de vídeo, o perfil escolhido e o que estiver faltando. Enquanto a galeria
roda, <http://localhost:5000/health> responde `ok`.

Algo não está funcionando? Veja [Solução de Conflitos de Dependência](#solução-de-conflitos-de-dependência)
e [Problemas de detecção de GPU](#problemas-de-detecção-de-gpu).

---

# Avançado

Opcional: o que a instalação faz, como alterá-la e a referência de dependências.

- [Configurações do Docker que você pode alterar](#configurações-do-docker-que-você-pode-alterar)
- [Escolhendo o perfil você mesmo](#escolhendo-o-perfil-você-mesmo)
- [Instalação manual, sem o install.sh](#instalação-manual-sem-o-installsh)
- [Opções do install.sh e atalhos do Makefile](#opções-do-installsh-e-atalhos-do-makefile)
- [exiftool](#exiftool)
- [ONNX Runtime para detecção de faces](#onnx-runtime-para-detecção-de-faces)
- [OpenCV na versão headless](#opencv-na-versão-headless)
- [Agrupamento de faces por GPU com RAPIDS cuML](#agrupamento-de-faces-por-gpu-com-rapids-cuml)
- [Apple Silicon (Metal/MPS)](#apple-silicon-metalmps)
- [Tamanhos de download](#tamanhos-de-download)
- [Dependências](#dependências)
- [Requisitos por recurso](#requisitos-por-recurso)
- [Solução de Conflitos de Dependência](#solução-de-conflitos-de-dependência)
- [Cliente Angular](#cliente-angular)

## Configurações do Docker que você pode alterar

Os ajustes de implantação ficam em `.env` (copie o `.env.example`):

| Chave | Padrão | Finalidade |
|-----|---------|---------|
| `PHOTOS_DIR` | `./photos` | Pasta do host montada com leitura e escrita em `/data/photos` (para que os sidecars XMP possam ser escritos) |
| `PORT` | `5000` | Porta do host para a galeria |
| `FACET_VRAM_PROFILE` | `auto` | `auto`, `legacy`, `8gb`, `12gb`, `16gb`, `24gb`; substitui `models.vram_profile` |
| `DB_PATH` | `/app/data/photo_scores_pro.db` | Caminho do banco de dados dentro do container, no bind mount `./data` |
| `FACET_RETRAIN_THRESHOLD` / `FACET_RETRAIN_IDLE_S` | `auto_retrain` da configuração | Gatilho de retreinamento do ranqueador pessoal, para quem avalia muitas fotos |
| `HF_TOKEN` | não definido | Token opcional do Hugging Face, repassado ao contêiner. Sem ele, os downloads de modelos são anônimos e imprimem um aviso de "unauthenticated requests" |
| `COMPOSE_FILE` | não definido | Arquivos compose a carregar em todo comando `docker compose`; veja [Mais pastas de fotos e overrides locais](#mais-pastas-de-fotos-e-overrides-locais) |

Uma mudança em `.env` ou em um arquivo compose passa a valer com `docker compose up -d`. `docker compose restart` não a aplica.

`scoring_config.json` é o seu **override**. Os valores distribuídos ficam em
`config/scoring_config.default.json` dentro da imagem. Seu arquivo contém apenas o que você
mudou; todo o resto mantém o valor distribuído e acompanha as atualizações. Veja
[Configuração](CONFIGURATION.md#padrões-e-seu-override) e
[a referência completa das chaves](CONFIGURATION.md).

Na primeira execução, o `docker-entrypoint.sh` cria `./facet-config/scoring_config.json`:

- O `docker-compose.yml` o monta como `FACET_CONFIG=/config/scoring_config.json`, então
  as alterações de configuração feitas no visualizador sobrevivem a `docker compose down && up`.
- Sob compose, ele contém uma `viewer.edition_password` gerada, impressa uma única vez em
  `docker compose logs facet`. Um simples `docker run` sem `FACET_CONFIG` cria um override
  vazio e nenhuma senha.
- Um arquivo existente nunca é sobrescrito, e seu dono e permissões são deixados como estão.

### Mais pastas de fotos e overrides locais

`PHOTOS_DIR` monta uma pasta. Para mais pastas, ou qualquer outra mudança local, crie
`docker-compose.override.yml` ao lado de `docker-compose.yml`. O Compose o mescla
automaticamente, mas só quando você executa `docker compose` simples, sem `-f`:

```yaml
services:
  facet:
    volumes:
      # Same path as the Immich container sees, so the Immich path map needs no rewriting.
      - type: bind
        source: /mnt/photos
        target: /usr/src/app/external
        read_only: true
      - type: bind
        source: /mnt/archive
        target: /data/archive
        read_only: true
```

- Use `read_only: true` em uma pasta que outra ferramenta sincroniza (Syncthing, icloudpd, Lightroom).
  O Facet pode gravar sidecars XMP ao lado das fotos, e um sidecar gravado ali se espalha por
  todas as máquinas que sincronizam a pasta. O Facet não consegue gravar sidecars em uma pasta somente leitura.
- Depois que `viewer.scan_directories` é definido (veja [Comandos do dia a dia](#comandos-do-dia-a-dia)), o
  visualizador responde 404 para qualquer foto fora dele. Adicione toda montagem extra a essa lista, com os
  caminhos do contêiner: `["/data/photos", "/usr/src/app/external", "/data/archive"]`.
  No modo multiusuário, a lista é `users.<name>.directories`.
- Escaneie cada pasta com o seu caminho no contêiner:
  `docker compose exec -u facet facet python facet.py /data/archive`.
- Para o Immich, veja [Como os dois veem o mesmo arquivo](IMMICH.md#como-os-dois-veem-o-mesmo-arquivo).

As linhas `-f docker-compose.yml -f docker-compose.8gb.yml` acima desligam o carregamento
automático, então o arquivo de override é ignorado sem nenhum aviso. Para evitar isso, defina a lista de arquivos uma vez no `.env`
e use `docker compose` simples daí em diante:

```bash
# .env — pick the GPU file you use; use ; instead of : on Windows
COMPOSE_FILE=docker-compose.yml:docker-compose.8gb.yml
```

Adicione `:docker-compose.override.yml` ao fim dessa linha quando o arquivo de override existir.
O Compose para com um erro quando um arquivo listado não existe.

Depois `docker compose up -d`, `docker compose exec -u facet facet …` e `docker compose logs -f`
usam todos a mesma pilha.

### Propriedade do arquivo no contêiner

O Facet só faz `chown` e `chmod` em um `scoring_config.json` que ele mesmo criou.

Uma exceção: se uma configuração existente não é **legível** pelo usuário `facet` do contêiner
(uid 1000), o entrypoint assume a posse dela e avisa isso no stderr. Uma configuração
ilegível o deixaria sem acesso à interface. Para manter a posse, torne-a legível em vez disso:
`chmod o+r facet-config/scoring_config.json`.

Em Podman/Docker rootless, seu arquivo pertence a um uid em que o usuário `facet` do contêiner
não pode se tornar. Torne-o **gravável pelo usuário do contêiner sem abrir mão da sua posse**:

```bash
# 100999 = o subuid do host para o qual o usuário facet dentro do contêiner (uid 1000) é mapeado;
# veja o seu em um arquivo já criado pelo contêiner: stat -c %u facet-config/.facet_secret
chown "$USER":100999 facet-config/scoring_config.json
chmod 664 facet-config/scoring_config.json
```

O arquivo continua seu e editável, e as gravações do Facet o mantêm assim. Alternativas:
`podman unshare chown` para editar um arquivo pertencente ao contêiner, ou, com o Podman,
`--userns=keep-id:uid=1000,gid=1000` para que o usuário do contêiner seja você.

> **Aviso — atualizando de um arquivo compose anterior.** As versões anteriores montavam
> `- ./scoring_config.json:/app/scoring_config.json`. O arquivo compose distribuído não
> faz mais isso. Se você adotar o novo, **mova antes a sua configuração**, ou seus pesos,
> categorias e senha do visualizador deixam de ser lidos:
>
> ```bash
> mkdir -p facet-config && cp scoring_config.json facet-config/scoring_config.json
> ```
>
> Se você mantiver seu próprio `docker-compose.yml` com o mount antigo, `./facet-config` é inicializado
> a partir desse arquivo e nada se perde.
>
> Uma configuração trazida de uma versão anterior é uma cópia completa dos antigos padrões. Ela continua
> funcionando, mas suas edições ficam difíceis de ver. Execute `python database.py --compact-config` (Docker:
> `docker compose exec -u facet facet python database.py --compact-config`) para reduzi-la ao
> que você mudou. Ele faz um backup em `0600` primeiro e se resolve na mesma configuração.

Os caches de modelos ficam em volumes nomeados (`facet-hf-cache`, `facet-torch-cache`,
`facet-insightface`, `facet-pretrained`) e sobrevivem a reinicializações. `docker compose down -v`
os apaga e força um novo download.

A imagem inclui o `exiftool`, mas **não** o darktable. O download de perfil RAW/darktable do
visualizador fica desativado a menos que você adicione um binário `darktable-cli` à imagem.

## Escolhendo o perfil você mesmo

- `docker-compose.legacy.yml`, `docker-compose.8gb.yml`, `docker-compose.12gb.yml`, `docker-compose.16gb.yml`,
  `docker-compose.24gb.yml` definem cada um o `FACET_VRAM_PROFILE`; os de GPU também reservam o
  dispositivo NVIDIA.
- `docker-compose.gpu.yml` reserva a GPU e deixa o perfil por conta do `vram_profile` da
  configuração (padrão `auto`).

Três imagens são publicadas:

| Imagem | Conteúdo | Descompactada |
|-------|----------|----------|
| `ghcr.io/ncoevoet/facet:latest` | Build enxuta somente CPU | 3,63 GB |
| `ghcr.io/ncoevoet/facet:latest-cuda` | CUDA 12.8, PyTorch `sm_75`-`sm_120` (Turing–Blackwell, incluindo a série RTX 50); padrão para `8gb`/`12gb`/`16gb`/`24gb` | 10,5 GB |
| `ghcr.io/ncoevoet/facet:latest-cuda-legacy` | CUDA 12.6, PyTorch `sm_50`-`sm_90` (Maxwell, Pascal, Volta–Hopper); veja [Placa NVIDIA mais antiga](#placa-nvidia-mais-antiga-maxwell-pascal-volta) | 8,8 GB |

- As duas imagens CUDA trazem o `onnxruntime-gpu` (1.26.0, CUDA 12) no lugar do `onnxruntime`, então
  a detecção de faces roda na GPU. A imagem de CPU mantém o `onnxruntime`.
- As três são apenas `linux/amd64`. O Docker em ARM ainda não é compatível, nem com uma compilação
  local ([por quê](DEPLOYMENT.md#executando-a-imagem-publicada)). Em um Mac com Apple Silicon,
  [instale sem Docker](#instalar-sem-docker).
- `docker compose build` (ou `up --build`) compila a partir deste repositório. Build args:
  `BASE_IMAGE`, `STRIP_TORCH`, `REQUIREMENTS_LOCK`, `ORT_GPU_VERSION`
  (veja o `Dockerfile`).

Sem o Docker, use a variável de ambiente ou a chave de configuração:

```bash
FACET_VRAM_PROFILE=8gb python facet.py /path/to/photos
```

Os limites que o `auto` usa estão em
[Configuração › Detecção automática de VRAM](CONFIGURATION.md#detecção-automática-de-vram).

## Instalação comercial e pacotes restritos

`insightface` e `pyiqa` (mais `openai-clip`, `facexlib` e `onnxruntime`, que só eles
usam) trazem pesos de modelos com termos não comerciais. Eles não fazem parte da instalação base. Ficam
nos extras `faces-insightface` e `iqa` e em `requirements.restricted.txt` (mais
`requirements.restricted.lock.txt` e `requirements.legacy.restricted.lock.txt` para o Docker).

> **Mudança incompatível.** `pip install -e .` e `pip install -r requirements.txt` sozinhos não
> incluem mais insightface nem pyiqa. Use `pip install -e .[all]` ou
> `pip install -r requirements.txt -r requirements.restricted.txt`. O `install.sh` e a
> imagem Docker padrão instalam ambos.

| Objetivo | Comando |
|----------|---------|
| Tudo (padrão) | `bash install.sh` ou `pip install -e .[all]` |
| Adequado ao uso comercial | `bash install.sh --commercial` |
| Comercial, manual | `pip install -r requirements.txt`, depois `pip install mediapipe==0.10.33 --no-deps` e `pip install -e .[commercial]` |
| Comercial, Docker | `docker build --build-arg FACET_LICENSING=commercial .` |

- `pip install -e .[all]` e o extra `faces-insightface` instalam o `onnxruntime` de CPU.
  Em uma máquina CUDA, complete com o comando de GPU de
  [ONNX Runtime para detecção de faces](#onnx-runtime-para-detecção-de-faces). O `bash install.sh`
  e as imagens CUDA já fazem isso.
- Instale sempre o `mediapipe` com `--no-deps`, ou o `opencv-contrib-python` dele instala em duplicidade
  o namespace `cv2`. O extra `commercial` declara as dependências de execução dele (`absl-py`,
  `flatbuffers`, `matplotlib`).
  Onde a 0.10.33 não tem wheel (Windows ou Linux em ARM, Macs Intel), execute em vez disso `pip uninstall mediapipe` e não instale o matplotlib para ele.
- O `python-ofiq` (os bindings OFIQ de qualidade facial) só tem wheels para Linux x86-64 e macOS arm64.
  Instale-o manualmente com `pip install python-ofiq` onde estiver disponível.

Instalar para uso comercial não muda o modo. Defina-o no seu override:
`{ "licensing": { "mode": "commercial" } }`. O argumento de build do Docker também define
`FACET_LICENSING_MODE=commercial`. `python facet.py --doctor` mostra o modo de licenciamento
ativo e, no modo comercial, os componentes que uma varredura carregaria (YuNet, SFace, Q-ReAlign).

## Instalação manual, sem o install.sh

Requer Python 3.12 (3.10+ funciona) e Node.js 24.15.0 ou mais recente (série 24.x) para compilar a galeria.

```bash
# 1. Crie e ative um ambiente virtual
python3 -m venv venv
source venv/bin/activate

# 2. Instale o PyTorch primeiro, conforme a sua versão de CUDA:
#    cu128 = CUDA 12.8+/13.x, cu126 = 12.6-12.7, cu124 = 12.4-12.5, cu118 = 11.8-12.3.
#    A sua PLACA também conta: Maxwell/Pascal/Volta (GTX 900/10, Titan V) precisam de cu126,
#    mesmo com um driver CUDA 12.8. Verifique: `nvidia-smi --query-gpu=compute_cap --format=csv`
#    Na dúvida, consulte https://pytorch.org/get-started/locally/, mas não use cu135: não tem nenhuma versão inferior a 2.16.
#    Mantenha os limites de versão: o PyTorch 2.16 e posteriores não conseguem carregar LIQE, TOPIQ NR-Face nem SAMP-Net.
pip install "torch<2.16" "torchvision<0.30" --index-url https://download.pytorch.org/whl/cu128

# 3. Instale o restante de uma vez para que o pip resolva todo o grafo
pip install -r requirements.txt -r requirements.restricted.txt
# Sem placa gráfica (x86-64, Windows ou Linux): adicione também o OpenVINO, para detectar o assunto muito mais rápido:
# pip install -r requirements.cpu.txt

# 4. Somente CUDA, DEPOIS do passo 3: troque pelo ONNX Runtime de GPU (conforme o build CUDA do PyTorch)
pip uninstall -y onnxruntime onnxruntime-gpu
pip install "onnxruntime-gpu>=1.19.0,<1.27"   # PyTorch CUDA 12.x (cu124, cu126, cu128)
# Somente CPU, ou CUDA 11.8 (cu118): mantenha o que o passo 3 instalou, ou reinstale com
# pip install "onnxruntime>=1.15.0"

# 5. DEPOIS dos passos 3 e 4: mantenha só o build headless do OpenCV (o com interface exige libGL.so.1)
CV_VER=$(pip show opencv-python-headless opencv-python 2>/dev/null | awk '/^Version:/ {print $2; exit}')
pip uninstall -y opencv-python opencv-python-headless
pip install --no-deps "opencv-python-headless==$CV_VER"

# 6. Compile a galeria web
cd client && npm ci && npm run build && cd ..

# 7. Execute
python facet.py /path/to/photos
python viewer.py
```

A ordem dos passos importa: nos pacotes que compartilham arquivos (`onnxruntime`/`onnxruntime-gpu`,
`opencv-python`/`opencv-python-headless`) vence o último a ser instalado.
O `install.sh` aplica o piso da placa e as duas trocas automaticamente.

Verifique o ambiente:

```bash
python -c "import torch, cv2, fastapi, insightface, open_clip, pyiqa, numpy, scipy, sklearn, PIL, imagehash, rawpy, tqdm, exifread; print('All imports successful')"
```

Encontrando erros? Veja [Solução de Conflitos de Dependência](#solução-de-conflitos-de-dependência).

## Opções do install.sh e atalhos do Makefile

O `install.sh`:

1. verifica o Node.js 24.15.0+ (24.x) e o npm, a menos que `--skip-client` seja usado, e então localiza um Python 3.10+ e cria o `venv`;
2. detecta o SO e a GPU (Apple Silicon → Metal, senão `nvidia-smi` → build de CUDA correspondente);
3. instala o PyTorch, o `requirements.txt`, o `transformers` e o `accelerate`, mais o `requirements.cpu.txt` com a versão do PyTorch para CPU;
4. troca para o [ONNX Runtime](#onnx-runtime-para-detecção-de-faces) certo e para o
   [build headless do OpenCV](#opencv-na-versão-headless);
5. verifica a presença do `exiftool`, compila o cliente Angular e verifica todas as importações (status de saída 1 se alguma falhar).

Atualizar o código e executar `install.sh` novamente recompila a galeria mesmo que `client/dist` já exista. A compilação usa o lockfile versionado (`npm ci`) e um diretório temporário antes de substituir o cliente servido. Uma falha de dependência ou de compilação deixa o frontend anterior no lugar e termina com código diferente de zero. Se a publicação falhar, o instalador restaura o frontend anterior; se a restauração também falhar, ele imprime o diretório de backup mantido para recuperação.

| Flag | Efeito |
|------|--------|
| `--cpu` | Força o PyTorch somente em CPU (sem CUDA) |
| `--cuda VERSION` | Substitui a versão de CUDA detectada (ex.: `--cuda 12.8`) |
| `--skip-client` | Pula as verificações de Node/npm e a compilação do frontend Angular; mantém o frontend atual |
| `--no-uv` | Usa pip em vez de uv |
| `--commercial` | Instalação adequada ao uso comercial: omite insightface, pyiqa e ONNX Runtime, instala o mediapipe com `--no-deps`; você mesmo define `licensing.mode` como `commercial` |

O instalador usa o ambiente virtual ativo para instalar pacotes e fazer verificações e registra a opção explícita `--cpu` para `--doctor`. A instalação padrão mantém somente o OpenCV sem interface gráfica para `cv2`. Por isso, `pip check` pode dizer que InsightFace ou facexlib requer `opencv-python` mesmo quando `import cv2` funciona.

| Alvo do Make | Executa |
|-------------|------|
| `make install` / `make install-cpu` | `install.sh`, detecção automática ou somente CPU |
| `make client` | Recompila o frontend Angular |
| `make doctor` | `python facet.py --doctor` |
| `make run` | `python viewer.py` |
| `make up` / `make up-gpu` | `docker compose up`, CPU ou NVIDIA |
| `make test` / `make test-cov` | pytest, com ou sem cobertura |
| `make clean` | Remove `venv`, `client/dist`, `client/node_modules` |

## exiftool

O exiftool oferece a melhor extração de EXIF para todos os formatos. Sem ele, o Facet recorre ao
`exifread` (que lida com todos os formatos RAW) e depois ao PIL (apenas JPEG/TIFF/DNG).

| SO | Comando |
|----|---------|
| Ubuntu/Debian | `sudo apt install libimage-exiftool-perl` |
| macOS | `brew install exiftool` |
| Windows | Baixe em [exiftool.org](https://exiftool.org/) |

## ONNX Runtime para detecção de faces

A detecção de faces (InsightFace) roda sobre o ONNX Runtime: `onnxruntime` (CPU) ou
`onnxruntime-gpu` (CUDA). Os dois compartilham o diretório `onnxruntime/`, então só um pode estar instalado; vale o último que
o pip instalar. O `insightface` depende do build de CPU, de modo que instalá-lo
(`requirements.restricted.txt`, `pip install -e .[all]`, o extra `faces-insightface`)
traz o build de CPU de volta. Em uma máquina CUDA, instale o pacote de GPU **depois** desses,
removendo antes os dois nomes.

O `bash install.sh` faz isso em x86_64 com um PyTorch para CUDA 12 e depois testa uma sessão CUDA real
(como o `--doctor`). Execute-o de novo para reparar um `venv` quebrado ou alternar entre CPU/GPU. As
imagens Docker CUDA fazem o mesmo. Instalações de CPU, CUDA 11.8 (cu118), macOS, a imagem de CPU e
aarch64 (sem wheel `onnxruntime-gpu` para CUDA 12) mantêm o `onnxruntime`.

Manualmente, escolha a linha do build CUDA do seu **PyTorch**:

| Build do PyTorch | Comando |
|---------------|---------|
| Somente CPU, ou CUDA 11.8 (cu118) | `pip uninstall -y onnxruntime onnxruntime-gpu && pip install "onnxruntime>=1.15.0"` |
| CUDA 12.x (cu124, cu126, cu128) | `pip uninstall -y onnxruntime onnxruntime-gpu && pip install "onnxruntime-gpu>=1.19.0,<1.27"` |

- **Acompanhe o PyTorch, não o driver.** A versão de CUDA que o `nvidia-smi` mostra é a mais recente que o
  driver suporta; um driver CUDA 13 ainda executa o PyTorch cu128. O `python facet.py --doctor`
  mostra o build do PyTorch na linha `CUDA (compiled)`.
- **Mantenha o intervalo de versões.** As versões 1.19–1.26 do `onnxruntime-gpu` são builds para CUDA 12; a 1.27+ exige
  bibliotecas CUDA 13. Uma instalação sem limite parece correta, mas roda discretamente na CPU. Para um PyTorch
  CUDA 13 instalado à mão, `"onnxruntime-gpu>=1.27.0"` corresponde (não testado).
- **O CUDA 11.8 não tem build de GPU utilizável.** O antigo `onnxruntime-gpu` para CUDA 11 exige o cuDNN 8,
  mas o PyTorch cu118 usa o cuDNN 9. Para detecção de faces na GPU, atualize o driver para um que informe
  CUDA 12.4 ou mais recente e execute o `install.sh` de novo.
- **Coloque o requisito entre aspas.** Sem aspas, `pip install onnxruntime-gpu>=1.19.0,<1.27` cria um
  arquivo vazio chamado `=1.19.0,` e falha com `1.27: No such file or directory`. Apague esse arquivo.
- **Desinstale os dois nomes.** `pip uninstall onnxruntime` seguido de `pip install onnxruntime-gpu`
  deixa `import onnxruntime` um pacote vazio, e o InsightFace falha com
  `module 'onnxruntime' has no attribute 'InferenceSession'`.

Depois da troca, o `pip check` informa "insightface ... requires onnxruntime, which is not
installed" (`uv pip check`: "The package `insightface` requires `onnxruntime`, but it's not
installed"). Isso é inofensivo: o `onnxruntime-gpu` fornece o mesmo módulo. Da mesma forma, depois da
troca do OpenCV, `insightface` e `facexlib` exigirem `opencv-python` é inofensivo. Um
`pip install -r requirements.txt` posterior traz de volta o OpenCV com interface gráfica; refaça a
[troca do OpenCV](#opencv-na-versão-headless) ou execute o `install.sh` de novo.

**Confira:** a seção **ONNX Runtime** do `python facet.py --doctor` lista o pacote, a versão
e os provedores de execução, e avisa (com a correção) quando os dois pacotes estão instalados
ou a importação falha. Em CUDA, executa uma sessão de teste; a linha `CUDA session` só fica OK quando
realmente roda em `CUDAExecutionProvider`. O teste exige o pacote `onnx` e é ignorado
na CPU e no modo comercial. Uma varredura em CUDA também avisa uma vez quando o InsightFace roda na CPU.

No Docker, um reparo feito dentro do contêiner se perde no próximo `docker run`: baixe uma imagem
atual ou reconstrua-a. As imagens CUDA trazem o `onnxruntime-gpu` 1.26.0 pelo argumento de
build `ORT_GPU_VERSION`; nunca defina a 1.27 ou posterior (CUDA 13).

## OpenCV na versão headless

`opencv-python` (com interface gráfica) e `opencv-python-headless` compartilham o diretório `cv2/`; vale o último
instalado. As dependências do Facet trazem os dois. O build com interface gráfica exige `libGL.so.1`, que
Debian, WSL e hosts enxutos não têm, então `import cv2` falha com
`ImportError: libGL.so.1: cannot open shared object file`. O Facet não abre janelas do OpenCV,
então o build headless basta.

O `bash install.sh` mantém só o build headless em todos os modos, inclusive `--commercial`.
As imagens Docker não são afetadas (elas instalam `libgl1`). Para reparar um `venv` à mão,
troque `<version>` pela versão que o `pip list` mostra para qualquer um dos dois pacotes:

```bash
pip uninstall -y opencv-python opencv-python-headless && pip install --no-deps "opencv-python-headless==<version>"
```

A seção **OpenCV** do `python facet.py --doctor` mostra `[OK]` quando o `cv2` é importado, ou
o erro de importação e o comando de reparo com a sua versão preenchida. Ter os dois pacotes com uma importação
que funciona é normal (as imagens Docker trazem os dois, com `libgl1`). Se uma importação essencial, como
`cv2`, falhar, o `install.sh` imprime "Installation finished with errors" e termina com
status 1.

## Agrupamento de faces por GPU com RAPIDS cuML

O Facet agrupa faces no processador: 145.791 faces levaram cerca de 8 minutos em um processador de desktop
de 6 núcleos (Ryzen 5 7600X). Com uma GPU NVIDIA, você pode usar o RAPIDS cuML em vez disso. Os grupos dele
são diferentes ([detalhes](FACE_RECOGNITION.md#agrupamento-em-gpu-cuml)). Ele exige o conda:

```bash
conda create -n facet python=3.12
conda activate facet
conda install -c rapidsai -c conda-forge -c nvidia cuml cuda-version=12.0
# ou: pip install --extra-index-url https://pypi.nvidia.com/ "cuml-cu12"
pip install -r requirements.txt
# requirements.txt instala o opencv-python, o build com interface gráfica (exige libGL.so.1): mantenha só o headless
CV_VER=$(pip show opencv-python-headless opencv-python 2>/dev/null | awk '/^Version:/ {print $2; exit}')
pip uninstall -y opencv-python opencv-python-headless
pip install --no-deps "opencv-python-headless==$CV_VER"
```

Com o cuML instalado, o agrupamento usa a GPU automaticamente (`face_clustering.use_gpu` em
`scoring_config.json`). As imagens Docker não o contêm. O `legacy` sempre agrupa no
processador.

## Apple Silicon (Metal/MPS)

Nenhum pacote de GPU extra é necessário. Instale com `bash install.sh` e depois confirme que
`python facet.py --doctor` reporta `Facet runtime device: mps`. O Facet ativa o fallback para CPU
do PyTorch para operadores não suportados. Para comparar:

```bash
FACET_DEVICE=cpu python facet.py /path/to/photos --pass embeddings --force
FACET_DEVICE=mps python facet.py /path/to/photos --pass embeddings --force
```

- `FACET_DEVICE=cpu` desativa a aceleração; `FACET_DEVICE=mps` a exige e falha se
  estiver indisponível. `FACET_DEVICE=cuda` falha da mesma forma quando o PyTorch não vê nenhum dispositivo CUDA
  (por ex. `CUDA_VISIBLE_DEVICES=''`).
- O InsightFace fica no processador (é um modelo do ONNX Runtime).
- As pontuações do TOPIQ podem diferir ligeiramente da CPU/CUDA. No MPS, uma foto cujos lados não são
  múltiplos de 32 é recortada ao centro primeiro (1024×682 vira 1024×672).

`vram_profile: "auto"` dimensiona o perfil pela memória unificada total:

| Memória unificada total | Perfil escolhido por `auto` |
|----------------------|----------------------------|
| menos de 16GB | `legacy` |
| 16-31GB | `8gb` |
| 32-47GB | `16gb` |
| 48GB ou mais | `24gb` |

Cada limite é cerca do dobro da pegada de modelos do perfil, porque o macOS e outros aplicativos
compartilham essa memória. Um Mac que usa swap fica mais lento do que um em um perfil menor. Um perfil
definido explicitamente é sempre usado como escrito.

### Memória em um Mac

Se o Monitor de Atividade mostrar o Facet usando mais memória do que o Mac tem, ou o swap continuar
crescendo durante uma varredura, tente o seguinte, nesta ordem.

**1. Limite o pool de memória do PyTorch:**

```bash
PYTORCH_MPS_HIGH_WATERMARK_RATIO=1.0 python facet.py /path/to/photos
```

`1.0` significa "o conjunto de trabalho recomendado do Mac, nada mais". Uma passagem pode então parar com "out of
memory" em vez de recorrer ao swap, o que é preferível a travar o Mac.

**Os pesos são carregados um a um.** No macOS, o Facet define `HF_DEACTIVATE_ASYNC_LOAD=1` por
padrão, porque o carregamento concorrente pode travar uma varredura no MPS. Não há nada a configurar; defina
`HF_DEACTIVATE_ASYNC_LOAD=0` você mesmo para recuperar o carregamento concorrente.

**2. Desative o modelo opcional mais pesado.** Adicione ao `scoring_config.json` apenas esta chave:

```json
{
  "models": { "profiles": { "16gb": { "saliency_enabled": false } } }
}
```

`saliency_enabled` desativa a detecção de assunto.
Estética, composição, rostos e qualidade técnica continuam sendo avaliados. Use a chave de perfil do
seu Mac: `"16gb"` em 32-47GB, `"24gb"` a partir de 48GB.
Se você ligou o Q-ReAlign ou deu a ele um peso, `"iqa_extended": {"qrealign": false}` também o desliga; remova o peso também, ou a parte dele se perde nessas pontuações.

**3. Processe menos fotos por vez:**

```json
{ "processing": { "ram_chunk_size": 4,
                  "auto_tuning": { "min_ram_chunk_size": 4, "max_ram_chunk_size": 4 } } }
```

Defina as três, ou o ajuste automático move o tamanho do lote entre `min_ram_chunk_size` e
`max_ram_chunk_size`.

## Tamanhos de download

Os modelos são baixados no primeiro uso para:

- `~/.cache/huggingface/` (modelos Hugging Face)
- `~/.cache/torch/hub/` (pesos do PyIQA)
- `~/.insightface/` (detecção/reconhecimento facial)
- `pretrained_models/` na raiz do repositório: `samp_net.pth`,
  `face_landmarker.task` e `aesthetic_predictor_weights.pth` (somente `legacy`/`8gb`).
  Defina `FACET_MODELS_DIR` para guardá-los em outro lugar, por exemplo quando a pasta de
  instalação é somente leitura. Um caminho configurado que começa com `pretrained_models/`
  (`samp_net.model_path`, `piaa_prior.models_dir`) acompanha essa pasta.

No Docker, esses são volumes nomeados (`pretrained_models/` é `facet-pretrained`), então nada é
baixado de novo quando o contêiner é recriado. Nenhum peso vem embutido na imagem.

Os tamanhos são decimais (GB = 10⁹ bytes, MB = 10⁶ bytes).

| Modelo | Tamanho | Perfis |
|-------|------|----------|
| CLIP ViT-L-14 laion2b (embeddings + marcação CLIP + estética CLIP-MLP) | 1,711 GB | `legacy`/`8gb` |
| Cabeça estética MLP (`sac+logos+ava1-l14-linearMSE.pth`) | 3,7 MB | somente `legacy`/`8gb` |
| SigLIP 2 NaFlex SO400M (embeddings) | 4,581 GB | `12gb`/`16gb`/`24gb` |
| Qwen3.5-2B (marcação por VLM) | 4,571 GB | `12gb`/`16gb` |
| Qwen3.5-4B (marcação por VLM) | 9,343 GB | `24gb` |
| Qwen2-VL-2B (composição) | 4,430 GB | nenhum por padrão; veja a nota 1 |
| InsightFace buffalo_l (rostos) | 289 MB baixados / 630 MB em disco (o zip é mantido ao lado dos arquivos `.onnx`) | todos |
| Pesos do SAMP-Net (composição) | 183 MB | todos |
| BiRefNet_dynamic (saliência do sujeito) | 445 MB | todos |
| TOPIQ NR (modelo estético) | 181 MB | `12gb`/`16gb`/`24gb` |
| TOPIQ IAA (estética complementar) | 508 MB | todos |
| TOPIQ NR-Face (qualidade facial complementar) | 291 MB | todos |
| LIQE (qualidade/distorção complementar) | 354 MB | todos |
| Q-ReAlign-Mini-0.8B (`iqa_extended.qrealign`) | 2,235 GB | `8gb`/`12gb`/`16gb`/`24gb`, **somente quando necessário** (`true`, um peso de categoria ou o modo comercial); com `true` ou no modo comercial também `legacy` |

1. O Qwen2-VL-2B só é carregado se você definir `composition_model: "qwen2-vl-2b"` **e**
   `processing.mode: "single-pass"`, substituindo SAMP-Net. Fora do modo comercial
   isso só funciona em `legacy`/`8gb`: em `12gb`/`16gb`/`24gb` o passo único recorre ao multi-passo,
   que não tem passo do Qwen2-VL.

Totais por perfil (download): `legacy` 3,79 GB · `8gb` 3,79 GB · `12gb`/`16gb` 11,41 GB ·
`24gb` 16,18 GB · `24gb` com composição Qwen2-VL cerca de 11,3 GB (somente no modo comercial, veja a nota 1; SigLIP 2, Qwen2-VL, Q-ReAlign e os modelos de rostos comerciais). O Q-ReAlign, quando ligado, acrescenta 2,24 GB aos outros totais.

As próprias imagens Docker, antes de qualquer download de modelo: `latest` 3,63 GB descompactada,
`latest-cuda` 10,5 GB, `latest-cuda-legacy` 8,8 GB
([Implantação › Tamanho da imagem](DEPLOYMENT.md#tamanho-da-imagem)). Os tamanhos de download compactados ainda não foram
medidos.

Modelos opcionais, fora dos totais:

| Modelo | Tamanho | Gatilho |
|-------|------|---------|
| DeQA-Score-Mix3 (`iqa_extended.deqa`) | 16,41 GB | desativado por padrão |
| Backbone SigLIP so400m-patch14-384 (`iqa_extended.aesthetic_v25`) | 3,515 GB | desativado por padrão, **descontinuado** (prefira `qrealign`) |
| Helsinki-NLP OPUS-MT, por idioma de destino (tradução de legendas) | en→fr 303 MB · en→de 298 MB · en→es 312 MB · en→it 343 MB · en→pt 465 MB | somente para os idiomas ativados |
| MediaPipe `face_landmarker.task` | 3,76 MB | na primeira passagem de rostos, quando `mediapipe` está instalado (as imagens Docker x86_64 publicadas depois da v1.33.1 o incluem) |

O `reverse_geocoder` não precisa de download; seus dados vêm no wheel.

Os pesos do SAMP-Net vêm do
[release model-weights-v1](https://github.com/ncoevoet/facet/releases/download/model-weights-v1/samp_net.pth).
Se você vir `Failed to download SAMP-Net weights: HTTP Error 404: Not Found` (offline ou
rede restrita), baixe o arquivo e coloque-o em `pretrained_models/samp_net.pth`.

## Dependências

### Pacotes obrigatórios

| Pacote | Finalidade |
|---------|---------|
| `torch`, `torchvision` | Framework de deep learning (instalado separadamente, veja acima) |
| `open-clip-torch` | Embeddings/tagueamento CLIP (perfis legacy/8gb) |
| `pyiqa` | TOPIQ e outros modelos de qualidade/estética |
| `opencv-python` | Processamento de imagens |
| `pillow` | Carregamento de imagens, incl. PNG/GIF/WebP/BMP/TIFF/AVIF (AVIF precisa de pillow>=11.3) |
| `imagehash` | Hashing perceptual para detecção de rajadas |
| `rawpy` | Suporte a arquivos RAW |
| `fastapi`, `uvicorn` | Servidor de API |
| `pyjwt` | Autenticação JWT |
| `numpy` | Operações numéricas |
| `tqdm` | Barras de progresso |
| `exifread` | Extração de metadados EXIF |
| `insightface` | Detecção e reconhecimento de faces |
| `transformers`, `accelerate`, `jinja2` | Modelos SigLIP/BiRefNet/VLM (perfis 8gb+) |
| `scipy` | Computação científica |
| `hdbscan` | Agrupamento de faces (puxa o scikit-learn) |
| `reverse_geocoder` | Geocodificação reversa para GPS |
| `psutil` | Auto-ajuste do processamento em lote (monitoramento do sistema) |
| `aiosqlite` | SQLite assíncrono para os endpoints de leitura do FastAPI |
| `sqlite-vec` | Busca semântica em disco (recorre a um cache NumPy em memória); `pip install -e .[vec]` |
| `tifffile`, `imagecodecs` | Fotos JPEG XL e prévias de DNGs mesclados pelo Lightroom Classic 13+ (HDR/Panorama/Aprimorar) |

Todos esses estão em `requirements.txt`, exceto `pyiqa` e `insightface`, que estão em `requirements.restricted.txt` (veja [Instalação comercial e pacotes restritos](#instalação-comercial-e-pacotes-restritos)). Nenhum perfil precisa de pacotes base adicionais.

### Pacotes opcionais

Cada um desbloqueia um recurso; sem ele, o recurso é pulado ou um fallback é usado.

| Pacote | Desbloqueia | Sem ele |
|---------|-------------------|-----------|
| `watchdog` | O modo de observação (`--watch`) percebe novas fotos na hora; **não está em `requirements.txt`**, instale com `pip install .[watch]` | `--watch` apenas lista as pastas a cada 10 minutos (`--watch-poll`) |
| `pillow-heif` | Decodificação HEIF/HEIC | Arquivos HEIF/HEIC pulados |
| `rawpy` | Decodificação RAW (CR2/CR3/NEF/ARW/…), já está no `requirements.txt` | Arquivos RAW pulados |
| `cuml`, `cupy` | Agrupamento de faces por GPU (conda + CUDA) | Agrupamento em CPU via `hdbscan` (padrão) |
| `onnxruntime-gpu` | Detecção de faces por GPU, **no lugar do** `onnxruntime` ([detalhes](#onnx-runtime-para-detecção-de-faces)) | `onnxruntime` em CPU (mais lento) |
| `openvino` | Detecção de assunto muito mais rápida sem placa gráfica (x86-64, Windows e Linux, AVX2, Python 3.11+): `pip install -r requirements.cpu.txt` ([detalhes](COMMANDS.md#saliência-do-sujeito)) | PyTorch (mais lento) |
| `aesthetic-predictor-v2-5` | Pontuador `aesthetic_v25` (`pip install -e .[iqa-extended]`, `iqa_extended.aesthetic_v25`, desativado por padrão). **Descontinuado** (AGPL-3.0, sem manutenção desde 2024-12-18); prefira `qrealign`, que não precisa de nenhum pacote extra | `aesthetic_v25` indisponível |
| `darktable-cli` (sistema) | Exportação de perfil RAW/darktable a partir do visualizador | Apenas download original/embutido oferecido |
| `exiftool` (sistema) | Melhor extração de EXIF/GPS | Recorre ao `exifread`, depois ao PIL |

## Requisitos por recurso

A maior parte do Facet roda em qualquer lugar (CPU, qualquer perfil). Alguns recursos precisam de uma GPU, de um **perfil
de VRAM** mais alto, de um pacote opcional, ou da **senha de edição** / função de **superadmin** do visualizador. Tags usadas na documentação:
`[GPU]` · `[12gb/16gb/24gb]` (perfil de VRAM) · `[Edition]` · `[Superadmin]` · `[Optional: pkg]`.

| Recurso | GPU | Perfil | Autenticação | Pacote opcional |
|---------|:---:|---------|:----:|------------------|
| Pontuação / escaneamento (base) | opcional | qualquer (`legacy` = CPU) | — | — |
| Estética TOPIQ | sim | `12gb`/`16gb`/`24gb` | — | — |
| IQA suplementar (TOPIQ IAA, NR-Face, LIQE) | opcional | qualquer (`legacy` = CPU) | — | — |
| Embeddings SigLIP 2 | sim | `12gb`/`16gb`/`24gb` | — | — |
| Marcação por VLM (Qwen3.5) | sim | `12gb`/`16gb`/`24gb` | — | — |
| Padrão de composição (SAMP-Net) | opcional | qualquer (`legacy` = CPU) | — | — |
| Saliência do sujeito (BiRefNet) | opcional | qualquer (`legacy` = CPU) | — | — |
| Legendas por IA (gerar / visualizar) | sim | `12gb`/`16gb`/`24gb` | edition (geração) | — |
| Legendas por IA (editar) | sim | `12gb`/`16gb`/`24gb` | edition | — |
| Crítica VLM | sim | `12gb`/`16gb`/`24gb` | edition (geração) | — |
| Detecção / extração de faces (InsightFace) | recomendado (funciona em CPU, mais lento) | qualquer | — | — |
| Agrupamento de faces (HDBSCAN) | não (CPU) | qualquer | — | `cuml`/`cupy` (aceleração opcional por GPU) |
| Busca semântica | não | qualquer | — | `sqlite-vec` (recorre ao NumPy) |
| Decodificação RAW / HEIF | não | qualquer | — | `rawpy` / `pillow-heif` |
| Modo de observação (`--watch`) | não | qualquer | — | `watchdog` (sem ele, apenas lista as pastas) |
| Extração de GPS / exportação darktable | não | qualquer | — | `exiftool` / `darktable-cli` |
| Avaliações, favoritos, edições de face e pessoa, seleção (culling) | não | qualquer | edition | — |
| Disparar escaneamentos a partir da interface web | não | qualquer | edição (usuário único) / superadmin (multiusuário) | — |
| Multiusuário (avaliações e funções por usuário) | não | qualquer | baseada em função | — |

A senha de edição e as funções de usuário são configuradas em `scoring_config.json`; veja
[Configuração](CONFIGURATION.md).

> Sem GPU local? Aponte a marcação por VLM, as legendas e a crítica para um servidor Ollama remoto ou
> compatível com OpenAI com `vlm_backend` em `scoring_config.json`. Esses recursos passam a
> funcionar também nos perfis `legacy`/`8gb`.

## Solução de Conflitos de Dependência

Os pacotes de ML do Facet (`torch`, `open-clip-torch`, `insightface`, …) puxam muitas
dependências, e instalá-los um a um pode quebrar uns aos outros.

**Sintomas:** cada instalação pede mais um pacote; conflitos de versão entre
`torch`, `numpy`, `huggingface-hub` ou `open-clip-torch`; o `pip install` é bem-sucedido, mas o
`import` falha.

**1. Instale tudo de uma vez:** `pip install -r requirements.txt`, para que o pip resolva o
grafo completo. Não instale pacotes individualmente
(`pip install open-clip-torch && pip install insightface && ...`).

**2. Use o [uv](https://docs.astral.sh/uv/)**: o `uv` resolve o grafo completo antes de
instalar:

```bash
pip install uv
uv pip install -r requirements.txt
# Ou com o índice de CUDA para o PyTorch:
uv pip install -r requirements.txt --torch-backend cu128
```

**3. Comece do zero:** `deactivate`, `rm -rf venv`, e refaça a
[instalação manual](#instalação-manual-sem-o-installsh) (ou execute o `install.sh` de novo).

### Problemas de detecção de GPU

Se a sua GPU não for detectada (comum em placas mais novas), execute:

```bash
python facet.py --doctor
```

Ele verifica o suporte a CUDA do PyTorch e o driver, e sugere o comando pip correto. Também
detecta o que o `torch.cuda.is_available()` não percebe: uma GPU para a qual o PyTorch instalado não tem kernels (por ex. série RTX 50 em uma build anterior à CUDA
12.8). Nesse caso o Facet recorre à CPU em vez de travar, e o `--doctor` indica
a correção: no Docker, a tag de imagem correta (`ghcr.io/ncoevoet/facet:latest-cuda-legacy` para
Maxwell/Pascal/Volta); em instalação nativa, a `--index-url` correta.

Para simular hardware em testes:

```bash
python facet.py --doctor --simulate-gpu "RTX 5070 Ti" --simulate-vram 16
```

## Cliente Angular

Necessário apenas para desenvolvimento ou builds personalizados; o `install.sh` e a imagem Docker já
o compilam. Use o Node.js 24.15.0 ou mais recente dentro da série 24.x.

```bash
cd client
npm ci
npm run build    # Build de produção → client/dist/
npm start        # Servidor de desenvolvimento em http://localhost:4200 (encaminha a API para :5000)
```

> **Avisos do `npm audit`:** a maioria dos achados está em dependências de desenvolvimento de tempo
> de compilação que nunca chegam ao navegador. Revise-os antes de executar `npm audit fix`, que pode
> rebaixar ou remover pacotes.
