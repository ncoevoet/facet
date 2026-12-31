# Referência de Comandos

> 🌐 [English](../COMMANDS.md) · [Français](../fr/COMMANDS.md) · [Deutsch](../de/COMMANDS.md) · [Italiano](../it/COMMANDS.md) · [Español](../es/COMMANDS.md) · **Português** · [简体中文](../zh/COMMANDS.md)

[Códigos de saída](#exit-codes) · [Escaneamento](#scanning) · [Pré-visualização e Exportação](#preview--export) · [Operações de Recálculo](#recompute-operations) · [Reconhecimento Facial](#face-recognition) · [Gerenciamento de Miniaturas](#thumbnail-management) · [Diagnósticos](#diagnostics) · [Informações dos Modelos](#model-information) · [Otimização de Pesos](#weight-optimization-pairwise-comparison) · [Configuração](#configuration) · [Marcação](#tagging) · [Validação do Banco de Dados](#database-validation) · [Manutenção do Banco de Dados](#database-maintenance) · [Visualizador Web](#web-viewer) · [Fluxos de Trabalho Comuns](#common-workflows)

> Tags de requisito usadas abaixo: `[GPU]` · `[8gb/12gb/16gb/24gb]` / `[12gb/16gb/24gb]` / `[24gb]` (perfil de VRAM). Veja a [matriz de recursos](INSTALLATION.md#requisitos-por-recurso).

> **Executando no Docker?** Todo comando `python facet.py …` e `python database.py …` abaixo vira `docker compose exec -u facet facet python facet.py …`. Informe os caminhos como o container os vê (`/data/photos/...`), não o caminho do host. Veja [Comandos do dia a dia](INSTALLATION.md#comandos-do-dia-a-dia).

## Exit codes

Os supervisores devem interpretar o status em conjunto com o comando que foi executado.

| Código | Significado |
|------|---------|
| `0` | Sucesso, inclusive um escaneamento sem nada novo para processar. |
| `1` | Uma falha de pré-condição ou de execução, inclusive um arquivo de bloqueio inutilizável. |
| `2` | Argumentos inválidos rejeitados pelo analisador da linha de comando, ou um plano de nova tentativa inválido. Em `validate_db.py --auto-fix`, um reparo falhou. |
| `3` | Com `--copy-keepers`, uma cópia falhou ou toda foto mantida foi ignorada, inclusive na prévia. Com `validate_db.py`, restam problemas. |
| `4` | O escaneamento tinha fotos para processar, mas não salvou nenhuma: todos os arquivos falharam ou um modelo necessário nunca carregou. Um escaneamento cuja thread de GPU morreu, ou um `--pass` que a licença comercial recusa, sai com `1`. |
| `5` | O escaneamento não conseguiu ler nenhuma das raízes informadas. |
| `75` | Outro trabalho detém o bloqueio da biblioteca. Tente novamente mais tarde. |
| `130` | Um escaneamento, uma atualização de miniaturas ou uma troca de pilhas do Immich foi interrompido. |

## Scanning

| Comando | Descrição |
|---------|-------------|
| `python facet.py /path` | Escaneia um diretório (multi-passo, detecção automática de VRAM) |
| `python facet.py /path --force` | Pontua de novo todos os arquivos, também os não alterados e um RAW escaneado antes de haver ao lado um JPEG ou HEIF com o mesmo nome |
| `python facet.py <file> --ai-edit` | Pontua e legenda só estes novos arquivos: uma edição por IA importada vai para a rajada do seu original, uma foto que um complemento criou a partir de outras fica sozinha; salta as passagens por toda a biblioteca (usado pela importação de edições por IA e por `link_made_from`) |
| `python facet.py /path --single-pass` | Carrega todos os modelos de uma vez; apenas `legacy`/`8gb` (veja [Modos de Processamento](#modos-de-processamento)) |
| `python facet.py /path --pass quality` | Executa apenas a pontuação de qualidade TOPIQ |
| `python facet.py /path --pass quality-iaa` | Executa apenas a pontuação de mérito estético TOPIQ IAA |
| `python facet.py /path --pass quality-face` | Executa apenas a pontuação de qualidade TOPIQ NR-Face |
| `python facet.py /path --pass quality-liqe` | Executa apenas o diagnóstico de qualidade + distorção LIQE |
| `python facet.py /path --pass tags` | Executa apenas a marcação (o modelo depende do perfil de VRAM) |
| `python facet.py /path --pass composition` | Executa apenas a detecção de padrão de composição SAMP-Net |
| `python facet.py /path --pass faces` | Executa apenas a detecção facial InsightFace |
| `python facet.py /path --pass embeddings` | Executa apenas a extração de embeddings CLIP/SigLIP (não grava tags) |
| `python facet.py /path --pass saliency` | Executa apenas a detecção de saliência do sujeito BiRefNet |
| `python facet.py /path --db custom.db` | Usa um arquivo de banco de dados personalizado |
| `python facet.py /path --config my.json` | Usa uma configuração de pontuação personalizada |
| `python facet.py --resume` | Retoma o último escaneamento interrompido, com falha ou travado |
| `python facet.py --retry-failed` | Reprocessa os arquivos que falharam no último escaneamento (`--retry-failed all` para todas as execuções) |
| `python facet.py /path --force-since 2026-01-01` | Como `--force`, apenas para fotos escaneadas pela última vez antes da data |
| `python facet.py /path --watch` | Reescaneia quando novas fotos aparecem, após 30 s de calmaria (`--watch-debounce N`). Também lista as pastas a cada 600 s para encontrar fotos gravadas por outra máquina (`--watch-poll N`, `0` = desligado). `pip install watchdog` para perceber na hora as mudanças locais |
| `python facet.py /path --force-low-space` | Ignora a verificação de espaço livre antes do escaneamento |
| `python facet.py /path --force-library-lock` | Executa mesmo que outro processo detenha o bloqueio da biblioteca. Não é seguro: dois processos gravando ao mesmo tempo podem perder resultados |

Durante uma importação contínua, um caminho estável por um intervalo inteiro pode iniciar um escaneamento após quatro intervalos (120 segundos por padrão). Um escaneamento iniciado por mudanças que falhar é repetido sem novos eventos, após um e depois dois intervalos, até o limite de três falhas. Toda foto que ainda espera quando um escaneamento começa fica de fora e é escaneada mais tarde; isso vale também para o escaneamento inicial e suas repetições. Um escaneamento inicial que falhar é repetido da mesma forma e mantém as opções iniciais, incluindo `--force`.

**Fotos editadas e substituídas.** Um escaneamento compara o tamanho de cada arquivo conhecido com o tamanho salvo. Se for diferente, o Facet abre o arquivo e compara a imagem com a miniatura salva. Se só os metadados mudaram (avaliações ou palavras-chave gravadas pelo Lightroom, digiKam ou Facet), as pontuações ficam e só o novo tamanho é salvo. Se a imagem mudou, a foto é pontuada de novo; estrelas, favoritos, álbuns, tags manuais, legendas, locais e datas manuais e categorias forçadas ficam. Um arquivo que não pode ser lido, ou que mudou nos últimos 10 segundos, espera o próximo escaneamento. Depois que um programa gravou metadados em milhares de arquivos, o próximo escaneamento abre cada um uma vez; você pode pará-lo e escanear de novo mais tarde. Não são notadas outra imagem com exatamente o mesmo tamanho em bytes e fotos sem tamanho salvo (`--backfill-exif-meta` o salva, mas assim só as edições posteriores são notadas; para fotos editadas antes, escaneie a pasta delas com `--force`). Um arquivo RAW só conta como alterado quando mostra outra cena ou cresceu mais de 32 KB, por exemplo quando um escaneamento encontrou uma cópia pela metade. Um arquivo RAW que perdeu mais de 8 KB e ainda mostra a mesma cena foi truncado: ele mantém suas pontuações, e cada escaneamento o verifica de novo. Se um programa reduziu o arquivo completo, escaneie a pasta dele com `--force`. `--pass`, `--force-since` e `--retry-failed` não fazem essa verificação; `--dry-run` apenas conta os arquivos. Em uma unidade que responde devagar, como uma pasta de rede ou uma unidade do Windows usada no Linux ou no Docker, o escaneamento pode pular essa verificação para todos os arquivos e avisa; depois de editar, escaneie a pasta com `--force`.

**`--resume`** também recupera um escaneamento encerrado por uma queda, falta de memória ou falta de energia: uma execução ainda marcada como `running` cujo heartbeat é mais antigo que `processing.scan_stale_seconds` (padrão 120). Ele reutiliza os diretórios dessa execução. Com `--force`, ignora os arquivos já repontuados desde o início da execução (com `--pass`, apenas as fotos que essa execução adicionou). Recusa-se a iniciar se outro escaneamento parecer ativo.

Sem caminhos explícitos, `--resume` ignora execuções sem diretórios de escaneamento reutilizáveis, inclusive as novas tentativas baseadas em listas de trabalho. Se não houver nenhum escaneamento de diretórios a retomar, informe os diretórios explicitamente ou use `--retry-failed` para tentar novamente arquivos individuais.

**Suspensão.** Durante um escaneamento, ou outro comando que detenha o bloqueio da biblioteca, o Facet impede que um PC com Windows ou um Mac entre em suspensão sozinho; a tela ainda pode se apagar. Isso só vale se o computador estiver ligado à tomada quando o comando começa. Enquanto `--watch` aguarda novas fotos, o computador pode entrar em suspensão. No Linux e no Docker, o Facet não muda nada na suspensão.

**Códigos de saída para supervisores.** `0` significa que o escaneamento foi executado (ou não encontrou nada novo); `4` que havia fotos para processar e nenhuma foi salva; `5` que ele nunca chegou a ver a biblioteca — todas as raízes de escaneamento estão ausentes ou ilegíveis (uma montagem de rede inativa), de modo que um escaneamento agendado falha de forma visível em vez de relatar «nenhum arquivo novo»; `1` também cobre uma falha da thread de pontuação no meio da execução — as fotos que ela não alcançou ficam registradas como falhas de scan; `--retry-failed` as completa; `75` que o bloqueio da biblioteca está com outro trabalho. `--watch` não trata `4` nem como sucesso nem como falha, e qualquer outro código de saída diferente de zero exceto `75` conta para o limite de falhas consecutivas após o qual ele desiste. Um escaneamento disparado por alterações que exceda o generoso limite de 6 horas é encerrado e conta como uma falha, para que um subprocesso travado não impeça o vigia de desistir; o escaneamento inicial fica isento, pois uma primeira vigilância sobre uma biblioteca grande (ou um `--force` inicial) dura legitimamente mais. `--watch` repassa `--force-since`, `--single-pass` e `--pass` a cada escaneamento que inicia, e `--force` somente ao escaneamento inicial (forçar cada escaneamento disparado por uma mudança repontuaria toda a biblioteca a cada vez); as listas de trabalho pontuais `--retry-failed` e `--retry-plan` são recusadas com `--watch`, que também precisa de pelo menos um caminho para vigiar. Erros de resolução de caminhos ou permissões marcam apenas a raiz afetada como indisponível. Se o escaneamento inicial de vigilância encontrar o bloqueio ocupado, ele tenta novamente após o intervalo de estabilização, sem esperar um evento de arquivo e mantendo suas opções iniciais, inclusive `--force`; os escaneamentos posteriores por eventos continuam incrementais.

O modo de vigilância percebe novas fotos de duas maneiras. Com o pacote opcional `watchdog`, o sistema avisa de cada mudança assim que ela acontece. Uma unidade de rede (SMB, NFS ou uma unidade do Windows no WSL) não avisa do que outra máquina grava; por isso, o modo de vigilância também lista as pastas a cada 10 minutos: uma foto assim é encontrada dentro desse prazo. Toda foto nova é escaneada quando o tamanho e a data ficam sem mudar durante o período de calmaria. `--watch-poll SECONDS` muda o intervalo; `0` desliga a listagem e exige o `watchdog`. Um intervalo curto consulta o servidor com mais frequência e pode manter acordado um disco em repouso. Depois de um escaneamento completo, cada escaneamento seguinte olha só as pastas com fotos novas ou alteradas; as etapas posteriores continuam cobrindo a biblioteca inteira. Uma foto nova ou alterada volta a iniciar um escaneamento de todas as pastas quando o último escaneamento completo tem mais de um dia, depois de um escaneamento que falhou ou não salvou nada, e depois que uma pasta monitorada, ou uma pasta com fotos já vistas, não pôde ser lida. Por isso, uma foto editada em outra máquina pode esperar até esse escaneamento se nenhuma foto nova chegar à pasta dela. Com `--watch-poll 0`, cada escaneamento olha todas as pastas.

Sem o `watchdog`, como na imagem Docker, a vigilância funciona só com a listagem e avisa disso ao iniciar. Se uma pasta não puder ser vigiada (por exemplo, por causa do limite de inotify do sistema) ou se a vigilância dela parar depois, o caminho é informado e a listagem assume; com `--watch-poll 0`, reinicie o modo de vigilância para voltar a vigiar essa pasta. A listagem também retoma uma pasta que some e volta, e as fotos antigas dela não contam como novas; uma foto nova perdida nesse meio-tempo é lida pelo próximo escaneamento que começar. Uma foto que ainda está sendo copiada ao iniciar conta como já presente, então o primeiro escaneamento pode lê-la incompleta. Uma unidade de rede que trava segura todas as pastas até responder. A vigilância termina com o código `1` se nenhuma pasta puder ser lida ao iniciar; com `--watch-poll 0`, também quando não resta nenhuma pasta vigiada.

### Registro de Escaneamento

O Facet registra cada escaneamento (estado, modo, diretórios, contadores) e cada erro por arquivo. Ctrl+C marca a execução como `interrupted`, para que `--resume` possa continuá-la. Um escaneamento interrompido termina com o código de saída 130. Os arquivos com falha são listados e reprocessados somente com `--retry-failed`. Se um escaneamento completo posterior salvar uma dessas fotos, ela sai da lista ao fim do escaneamento. O visualizador mostra o progresso do escaneamento a partir das linhas `@FACET_PROGRESS` da CLI. Um escaneamento que não salvou nenhuma foto termina com o código 4 (todos os arquivos falharam, por exemplo porque um modelo necessário não carregou); um escaneamento sem nada a fazer termina com 0 a menos que todas as raízes de escaneamento estejam ausentes ou ilegíveis (código 5, veja acima), e `--watch` continua vigiando após um código 4. Um escaneamento ignorado porque outro trabalho detém o bloqueio da biblioteca termina com o código 75; `--watch` não o conta como falha e tenta o lote novamente após o próximo período de calma. Após 3 escaneamentos com falha consecutivos, incluindo o inicial, `--watch` para e termina com o código 1.

**Quando um escaneamento para depois de salvar as fotos.** As etapas sobre toda a biblioteca (rajadas, bracketings e panorâmicas, tags, momentos, lixo, vetores) são executadas depois da última foto. Se um escaneamento for interrompido ou falhar antes de terminá-las, o próximo as executa, mesmo que não encontre fotos novas ou não consiga salvar nenhuma (nesse caso, ainda termina com o código `4`). Essa execução aparece como `post-scan` nos escaneamentos registrados do visualizador. Se essa própria execução falhar (código 1) ou sofrer uma queda, os escaneamentos seguintes que não salvam nenhuma foto nova apenas registram um aviso: corrija a causa e execute uma vez `python facet.py <pastas> --resume`. Um escaneamento que salva fotos novas também executa as etapas. `--dry-run`, `--ai-edit` e a nova tentativa de arquivos com falha no visualizador nunca as executam.

**Durante um escaneamento muito longo.** A galeria não precisa esperar pela última foto para mostrar agrupadas as rajadas e os bracketings: o Facet também os agrupa entre dois blocos, pela primeira vez depois de 2 horas e, em seguida, no máximo a cada 2 horas. A pausa cresce com a duração do último agrupamento, que assim fica abaixo de cerca de 1 % do escaneamento, e o log contém uma linha a cada vez. As etapas do fim são executadas mesmo assim e deixam tudo definitivo; até lá, um grupo pode receber outras fotos e mudar de melhor foto. As panorâmicas só são marcadas no fim: não descarte as fotos delas antes disso. O Facet deixa todo o agrupamento para o fim quando falta memória, em uma biblioteca que já tem panorâmicas, em uma varredura de passo único e em um Mac.

### Modos de Processamento

**Multi-passo (padrão):** detecta a VRAM e carrega os modelos um de cada vez. Cada passo carrega o seu modelo, processa todas as fotos e então o baixa, de modo que os modelos de alta qualidade rodam mesmo com pouca VRAM. Numa GPU CUDA com memória livre suficiente, modelos pequenos como o InsightFace, ou todos os modelos de uma varredura que precisa de um só passo, ficam carregados entre blocos (`keep_loaded`, veja [CONFIGURATION.md](CONFIGURATION.md)).

**Passo único (`--single-pass`):** carrega todos os modelos de uma vez. Mais rápido, mas exige mais VRAM.

- Pontua a estética com a cabeça CLIP+MLP, então se aplica aos perfis `legacy` e `8gb`.
- Em `12gb`, `16gb` e `24gb` o modelo estético é o TOPIQ, que só roda em multi-passo. Um pedido de passo único (`--single-pass` ou `processing.mode: "single-pass"`) registra um aviso e roda em multi-passo.
- `--pass NAME` e `--dry-run` pulam essa verificação.
- O modo comercial mantém o passo único, porque o Q-ReAlign nativo pontua a estética ali.

**Nota de atualização:** versões anteriores salvavam uma estética neutra de 5.0 para cada foto de um escaneamento de passo único em `12gb`/`16gb`/`24gb`. Reescaneie essas pastas com `--force` em multi-passo. Para encontrá-las: `SELECT path FROM photos WHERE scoring_model = 'topiq' AND aesthetic = 5.0 AND topiq_score IS NULL`.

**Passo específico (`--pass NAME`):** roda um único passo, para atualizar algumas métricas sem reprocessar tudo.

| Passo | Modelo | Saída | VRAM |
|------|-------|--------|------|
| `quality` | TOPIQ | pontuação `aesthetic` (0-10) | ~3,5 GB |
| `quality-iaa` | TOPIQ IAA | `aesthetic_iaa` (mérito artístico, treinado no AVA) | ~1,4 GB |
| `quality-face` | TOPIQ NR-Face | `face_quality_iqa` (qualidade do rosto) | ~1 GB |
| `quality-liqe` | LIQE | `liqe_score` + diagnóstico de distorção (desfoque, superexposição, ruído) | ~1,8 GB |
| `tags` | CLIP / Qwen VLM | Tags semânticas do vocabulário configurado | 0-18 GB |
| `composition` | SAMP-Net | `composition_pattern` (8 padrões) + `comp_score` | ~0,8 GB |
| `faces` | InsightFace buffalo_l | Rostos, pontos de referência, piscadas, embeddings de reconhecimento | ~1 GB |
| `embeddings` | CLIP ViT-L-14 ou SigLIP 2 NaFlex | `clip_embedding` para similaridade e marcação | 3,5-4,3 GB |
| `saliency` | BiRefNet_dynamic | `subject_sharpness`, `subject_prominence`, `subject_placement`, `bg_separation` | ~3 GB |

As medições multipassagem usam relógios monotónicos. O tempo EXIF do lote são os segundos de execução do exiftool, sobretudo numa thread em segundo plano que lê o EXIF do bloco seguinte enquanto o atual é processado (o bloco 0 e os caminhos que a leitura antecipada falhou são lidos de forma síncrona), pelo que não faz parte da descodificação; a espera EXIF é o tempo em que a descodificação ficou bloqueada a recolher EXIF, uma parte da descodificação também contada nos segundos EXIF do lote. A soma dos segundos de trabalho das alternativas está incluída na descodificação; alternativas paralelas podem sobrepor-se. Agregação e gravação são intervalos separados da thread de varredura; gravar inclui preparação e commit. Uma varredura completa cria a miniatura de cada foto onde a descodifica, com uma única abertura do ficheiro (um RAW abre-se uma vez), pelo que o tempo das miniaturas são segundos-trabalhador do pool de descodificação (redimensionamento e codificação JPEG), não um intervalo da thread de varredura, e a leitura da pré-visualização incorporada, que antes ocorria na thread de varredura, faz agora parte da descodificação. Passagens restritas omitem agregação e miniaturas de fotos. A sobreposição descodificação/modelos e as reconstruções aninhadas não mudam: não somar todos os tempos nem interpretar segundos de trabalho EXIF como percentagem do tempo total. O modo de passagem única fica excluído. Para uma referência, analisar uma cópia fixa de 500 RAW/JPEG numa base temporária e guardar resumo, revisão, perfil, workers, tamanho dos blocos, armazenamento e condições de cache. Repetir em condições idênticas. Não há coleção de referência nem benchmark antes/depois; não se afirma ganho de velocidade.

O resumo da varredura também imprime os segundos por modelo (inferência e carga do modelo para as cargas que não correram junto à decodificação; as sobrepostas são listadas à parte) e um bloco `Stages`: uma linha `busy / wait / occupancy` para a thread de varredura (`scan`, soma das suas etapas seriais, já no detalhe de tempos, mais a sua única espera, sobre a decodificação) e uma por etapa do pool de decodificação (`decode` é a carga da imagem, incluindo a leitura da pré-visualização incorporada de um RAW, `thumbnail` o redimensionamento e a codificação JPEG da miniatura armazenada, `analyze` o resto do trabalho de uma foto, `exif_fallback` e `exif_batch`, as chamadas em lote ao exiftool, executadas junto ao bloco anterior), seguidas do tempo que nenhum temporizador cobre. As etapas do pool estão em segundos-trabalhador, pelo que a ocupação é segundos-trabalhador a dividir pelo tamanho do pool vezes o tempo de decodificação, exceto `exif_batch`, cuja ocupação são os seus segundos de exiftool a dividir pelo tempo de toda a varredura. O `facet.py` regista ainda uma linha `Post-scan <step>: N.Ns` por cada passo posterior concluído, mesmo que a execução seja depois interrompida ou falhe, e, uma vez terminada toda a pós-varredura e antes de qualquer `--auto-cull`, uma linha `Process wall:` que reparte o processo inteiro em arranque, pontuação, pós-varredura e outros. São apenas medições; não alteram nada do que a varredura pontua.

Numa GPU CUDA, assim que um chunk é decodificado, o mesmo worker de decodificação começa pelas primeiras fotos do próximo enquanto os modelos do chunk atual executam, tantas quanto a memória livre, a margem de commit do Windows e o limiar de crescimento do monitor de memória permitirem (nenhuma no primeiro chunk, com o ajuste automático ativo depois de um chunk mais curto que o intervalo do monitor de memória, ou com `keep_in_ram: "never"`; o cache de RAM mantém os modelos que manteria sem a decodificação antecipada). Os limites do chunk não mudam e as fotos restantes são decodificadas como antes; o ajuste automático recebe os bytes retidos pela decodificação antecipada e subtrai-os das leituras em que decide, por isso perto do limiar de crescimento um passo de crescimento pode chegar um chunk mais tarde. Uma foto cuja decodificação antecipada falhou (um carregamento falhado, falta de memória incluída) é decodificada de novo uma vez quando o seu chunk começa e só é reportada se isso também falhar; uma foto cuja decodificação antecipada levantou um erro de tempo limite é reportada uma vez e não é decodificada de novo (uma decodificação RAW abandonada pelo carregador por tempo limite conta como tal). O EXIF do chunk é lido quando este começa, como sem ela. `Decode-ahead: X photos in Y chunks (Z re-decoded)` no resumo, impresso apenas quando uma decodificação antecipada foi enviada, indica quantas foram decodificadas assim. O tempo de decodificação delas sobrepõe-se à inferência do chunk anterior, por isso `Decode wall` deixa de fazer parte da espera da thread de varredura (isso é `I/O wait`). Os resultados são idênticos.

## Preview & Export

| Comando | Descrição |
|---------|-------------|
| `python facet.py /path --dry-run` | Pontua 10 fotos de amostra sem salvar |
| `python facet.py /path --dry-run --dry-run-count 20` | Pontua 20 fotos de amostra |
| `python facet.py --export-csv` | Exporta todas as pontuações para um CSV com data e hora |
| `python facet.py --export-csv output.csv` | Exporta para um arquivo CSV específico |
| `python facet.py --export-json` | Exporta todas as métricas armazenadas para um JSON com data e hora |
| `python facet.py --export-json output.json` | Exporta para um arquivo JSON específico |
| `python facet.py --export-manifest` | Grava `facet_manifest.json` para ferramentas externas como o plug-in do Lightroom Classic |
| `python facet.py --export-manifest /path` | Limita o manifesto às fotos sob um caminho |
| `python facet.py --export-manifest --user alice` | Modo multiusuário: usa as avaliações da Alice (tags e pontuações continuam globais) |
| `python facet.py --import-lightroom FILE` | Importa avaliações, escolhas e rejeições do plug-in; o Lightroom prevalece |
| `python facet.py --import-lightroom FILE --user alice` | Modo multiusuário: grava as avaliações da Alice; **obrigatório** em uma instalação multiusuário |
| `python facet.py --import-sidecars` | Importa avaliações, rótulos, Manter/Rejeitar, GPS manual e palavras-chave de sidecars XMP |
| `python facet.py --import-sidecars /path` | Importa apenas para fotos sob um caminho |
| `python facet.py --import-sidecars /path --dry-run` | Imprime um plano JSON de alterações e conflitos; não grava nada |
| `python facet.py --import-sidecars /path --sidecar-fields keywords,gps` | Importa apenas estes grupos: `review` (estrelas, favorito, rejeição, Manter), `gps`, `keywords` (padrão: todos) |
| `python facet.py --import-sidecars /path --overwrite-sidecar-review` | Aplica os campos de revisão mesmo sobre uma edição local mais recente (`newer_local_edit`); pré-visualize antes com `--dry-run` |
| `python facet.py --import-sidecars --user alice` | Modo multiusuário: importa avaliações e Manter/Rejeitar para a conta da Alice, nas fotos que ela vê |
| `python facet.py --import-sidecars --sidecar-naming full` | Lê `<image.ext>.xmp` / `<image.ext>.facet.xmp` (padrão); vence o arquivo mais recente, mas estrelas, rótulo e decisão vêm de `<image.ext>.xmp` se esse `.facet.xmp` não contiver nenhuma avaliação |
| `python facet.py --import-sidecars --sidecar-naming basename` | Lê `<image>.xmp` (sem a extensão); recusa nomes-base compartilhados |
| `python facet.py --import-sidecars --sidecar-naming auto` | Aceita qualquer um dos nomes; ignora uma foto que tenha ambos |
| `python facet.py --import-sidecars --overwrite-manual-gps` | Substitui o GPS manual já definido no Facet pelo do sidecar |
| `python facet.py --export-sidecars` | Grava ou mescla sidecars `<image>.xmp` para todas as fotos |
| `python facet.py --export-sidecars /path --reconcile-keywords` | Remove também as palavras-chave do Facet que não existem mais (requer ExifTool) |
| `python facet.py --export-sidecars /path` | Exporta sidecars apenas para fotos sob um caminho |
| `python facet.py --export-sidecars --user alice` | Modo multiusuário: exporta avaliações e Manter/Rejeitar da Alice, nas fotos que ela vê |
| `python facet.py --export-sidecars --embed-originals` | Grava também metadados **dentro** dos originais JPEG/HEIC/TIFF/PNG/DNG |
| `python facet.py --export-sidecars --score-to-stars` | Define `xmp:Rating` a partir da pontuação nas fotos que você não avaliou e cujo arquivo não tem uma classificação própria, e nas fotos cuja classificação você redefiniu no Facet |

Se um sidecar XMP selecionado desaparecer ou mudar durante a leitura, a importação ignora essa foto e continua. Execute a importação novamente quando o sidecar estiver estável.

**Simulação (dry run).** Em `12gb`/`16gb`/`24gb` a coluna de estética mostra `n/a`, porque o TOPIQ roda apenas em um escaneamento real (o modo comercial mostra a pontuação Q-ReAlign). O agregado a conta como um 5.0 neutro.

**CSV e JSON.** A coluna `tags` contém apenas tags de IA; as [tags manuais](VIEWER.md#tags-manuais) não são incluídas. No JSON, o objeto `scores` de cada foto contém todas as métricas armazenadas; NULL, números não finitos e BLOBs viram `null`. A exportação JSON se recusa a gravar sobre o banco de dados ou os seus arquivos `-wal`/`-shm`/`-journal`.

**Manifesto.**

- O argumento opcional limita *quais fotos* são exportadas. O arquivo é sempre `facet_manifest.json` no diretório de trabalho.
- Ele traz `star_rating`/`is_favorite`/`is_rejected` (globais, ou os do `--user`), `is_burst_lead`, tags de IA mais manuais e uma contagem `pending_corrections`. Uma contagem diferente de zero imprime um aviso que aponta para `--detect-panoramas`.
- _manifest version 2_ acrescenta `burst_group_id`, `sequence_kind`, `sequence_group_id` e `score_stars` (a pontuação mapeada por `xmp_export.score_to_rating`). Um plug-in construído para ele recusa um manifesto mais antigo: reexporte. Veja [o plug-in do Facet](INTEROP.md#o-plug-in-do-facet-classificações-por-estrelas-sinalizadores-pick-campos-de-metadados-e-palavras-chave).

**`--import-lightroom`** lê a exportação própria do plug-in, `facet_lightroom_state.json` (`{"format":"facet-lightroom-state","version":1,"photos":[...]}`), não o manifesto. Um arquivo no formato errado é recusado antes de qualquer gravação. O valor do Lightroom prevalece em todos os campos que o arquivo traz; os campos omitidos mantêm o valor do Facet. Imprime `matched=… unmatched=… changed=…`. Veja [Lightroom → Facet](INTEROP.md#lightroom--facet).

**Sincronização bidirecional de metadados.** O Facet grava avaliações, rótulos de cor, palavras-chave, legendas e regiões de rostos nomeados em um sidecar `<image>.xmp` padrão que Lightroom, darktable, digiKam, immich e outros leem.

- Os originais nunca são modificados, a menos que você adicione `--embed-originals` (apenas JPEG/HEIC/TIFF/PNG/DNG; o RAW nunca é tocado).
- Um arquivo que já contém tudo o que a exportação gravaria fica como está, com a sua data, e conta como `unchanged`, com [uma exceção](INTEROP.md#o-que-é-transferido). Com `--embed-originals`, isso vale também para os originais.
- As palavras-chave são as tags de IA mais as suas [tags manuais](VIEWER.md#tags-manuais). Elas só são acrescentadas, a menos que `--reconcile-keywords` remova as que o Facet gravou antes; as palavras-chave de terceiros são mantidas. Veja [Manual tags and XMP keywords](INTEROP.md#tags-manuais-e-palavras-chave-xmp).
- A incorporação e a fusão de palavras-chave exigem o **exiftool**. Sem ele, o Facet grava um sidecar XML simples.
- O resumo conta os arquivos gravados, sem alterações, incorporados, ausentes e com falha. Qualquer erro de gravação termina com código 1, inclusive uma exportação parcialmente bem-sucedida; os arquivos concluídos permanecem gravados. Os originais ausentes são ignorados e contados, e sozinhos não fazem o comando falhar. Uma seleção vazia termina com 0.

**Importação de sidecar.**

- As palavras-chave importadas viram [tags manuais](INTEROP.md#tags-manuais-e-palavras-chave-xmp); não é preciso `--migrate-tags`.
- Uma decisão do Facet (Manter, Rejeitar ou sem decisão) segue a mesma verificação de mais recente vence, também sem avaliação ou rótulo padrão ao lado.
- Com `--user`, palavras-chave e GPS continuam globais. Com `--export-sidecars --user`, palavras-chave, GPS e data de captura continuam globais.
- Como um sidecar é pesado contra edições locais: [Sidecar import preview and review conflicts](INTEROP.md#prévia-de-importação-de-sidecars-e-conflitos-de-revisão).

### Sincronização com o Immich

Envie avaliações e favoritos do Facet a um servidor [Immich](https://immich.app/) (mão única, Facet → Immich, somente API REST). Os ativos são associados por `originalPath` através dos mapeamentos de prefixo de caminho do bloco de configuração `immich`.

| Comando | Descrição |
|---------|-------------|
| `python facet.py --immich-test` | Verifica a conexão e a chave de API (`immich.url` + `immich.api_key`, enviada como `x-api-key`) |
| `python facet.py --immich-sync` | Envia avaliações por estrelas (1–5) e favoritos; respeita `--dry-run` e `--user` |
| `python facet.py --immich-sync --dry-run` | Informa o que mudaria sem gravar |

Apenas as avaliações 1–5 são enviadas (nunca 0/−1). Um álbum opcional de melhores escolhas reúne as fotos acima de um limiar de avaliação. Veja [Configuração — Sincronização com o Immich](CONFIGURATION.md#immich-sync).

### Planos de pilhas Immich

Aceitam `--config`, `--db` e `--user`; o modo multiusuário exige um proprietário existente. A prévia nunca grava. Aplicar exige o digest do plano revisado.

| CLI | |
|---|---|
| `python facet.py --immich-stacks-plan import --stack-plan-out NEW_JSON` | Pré-visualiza as pilhas remotas para importação local |
| `python facet.py --immich-stacks-plan push --stack-id UUID --stack-plan-out NEW_JSON` | Pré-visualiza as pilhas locais para criação remota |
| `python facet.py --immich-stacks-apply PLAN_JSON --ack-stack-plan SHA256` | Aplica o plano revisado |

- Repita `--stack-id UUID` para escolher os grupos de origem.
- `--stack-plan-out NEW_JSON` grava um novo arquivo privado (POSIX `0600`) e nunca sobrescreve um existente. No Windows, escolha uma pasta cuja ACL restrinja o acesso à sua conta.
- Limites: 1000 grupos, 1000 membros por grupo, 20000 membros no total, 16 MiB.
- Mapeamentos incompletos e sobreposições ignoram o grupo inteiro. Os grupos existentes nunca são atualizados.

Veja [permissões, conflitos e limites de corrida remota](IMMICH.md#importar-e-enviar-pilhas-manuais).

## Recompute Operations

Estes comandos atualizam métricas ou derivam novos dados sem reexecutar todo o pipeline de pontuação. A maioria reutiliza miniaturas e pontos de referência armazenados e pesa pouco na CPU; as linhas de IA (como `--generate-captions`) exigem uma GPU.

| Comando | Descrição |
|---------|-------------|
| `python facet.py --recompute-average` | Recalcula pontuações agregadas e categorias a partir das métricas armazenadas (nenhuma imagem é relida) |
| `python facet.py --recompute-category portrait` | Recalcula as pontuações de uma única categoria |
| `python facet.py --tag-untagged` | Marca apenas as fotos ainda sem tags, a partir dos embeddings armazenados. Em `12gb`/`16gb`/`24gb` também ordena as tags que um modelo de visão escreveu antes de o Facet as ordenar; execute depois `--recompute-average` |
| `python facet.py --recompute-tags` | Remarca todas as fotos com o modelo configurado |
| `python facet.py --recompute-tags-vlm` | Remarca todas as fotos com o marcador VLM |
| `python facet.py --detect-moments` | Rotula as fotos novas com o seu momento narrativo (roda após cada escaneamento) |
| `python facet.py --recompute-moments` | Rotula de novo os momentos narrativos de toda a biblioteca |
| `python facet.py --discover-moments` | Propõe um vocabulário de momentos a partir das suas legendas em `scoring_config.discovered.json` |
| `python facet.py --detect-junk` | Sinaliza capturas de tela, documentos, recibos, memes e slides (roda após cada escaneamento) |
| `python facet.py --recompute-junk` | Reavalia `junk_kind` de toda a biblioteca |
| `python facet.py --recompute-saliency [caminhos]` | `[GPU]` Recalcula a saliência do sujeito a partir das miniaturas armazenadas; `--force` refaz tudo. Os caminhos (arquivos ou pastas) limitam o recálculo às fotos armazenadas dentro deles |
| `python facet.py --recompute-composition-cpu` | Recalcula a pontuação de composição, as linhas guia e os pontos de força de cada foto a partir das miniaturas armazenadas, com regras (CPU, qualquer perfil). **Substitui as pontuações de composição do SAMP-Net**; `--recompute-composition-gpu` as traz de volta |
| `python facet.py --recompute-composition-gpu` | `[GPU]` Recalcula a pontuação e o padrão de composição de cada foto com o SAMP-Net a partir das miniaturas armazenadas; também roda na CPU, mais devagar. As linhas guia e os pontos de força não mudam |
| `python facet.py --backfill-composition` | Preenche os valores de composição ausentes a partir das miniaturas armazenadas; um valor medido por uma varredura nunca é substituído. Roda em `--upgrade-db` |
| `python facet.py --recompute-iqa` | `[GPU]` Preenche as pontuações TOPIQ IAA, NR-Face e LIQE ausentes a partir das miniaturas armazenadas. Roda em todos os perfis; na CPU (`legacy`) é bem mais lento. Processa em lotes, então a memória permanece estável em bibliotecas grandes; pode ser interrompido e executado de novo com segurança. Também preenche o Q-ReAlign quando [`iqa_extended.qrealign` está ligado](CONFIGURATION.md#camada-iqa-estendida-opcional). |
| `python facet.py --detect-text` | Lê o texto presente nas imagens em `ocr_text` para que a busca o encontre (opcional, veja a nota) |
| `python facet.py --recompute-text` | Reexecuta o OCR em toda a biblioteca |
| `python facet.py --recompute-colors` | Extrai o matiz dominante e a temperatura quente/fria em `dominant_hue` / `color_temp` (CPU, rápido) |
| `python facet.py --recompute-form` | Recalcula simetria, equilíbrio, entropia de bordas, complexidade fractal e harmonia de cores (CPU) |
| `python facet.py --recompute-skin-tone` | Recalcula a naturalidade do tom de pele em retratos (CPU; apenas nota informativa da crítica) |
| `python facet.py --recompute-distortions` | Rotula distorções prováveis (desfoque de movimento, dominante de cor, …) e as correlaciona com `liqe_score` / `noise_sigma` (informativo) |
| `python facet.py --upgrade-db` | Migra o esquema e executa toda a cadeia de preenchimento retroativo (veja a nota) |
| `python facet.py --recompute-blinks` | Recalcula a detecção de piscadas a partir dos pontos de referência armazenados (CPU, rápido) |
| `python facet.py --recompute-eyes-expression` | Recalcula as pontuações de olhos abertos (rostos principais) e de expressão de cada foto a partir dos rostos armazenados (CPU, rápido; grava apenas as fotos que mudam) |
| `python facet.py --recompute-face-signals` | Preenche as pontuações de olhos abertos + sorriso por rosto a partir dos pontos de referência armazenados (CPU, rápido) |
| `python facet.py --recompute-burst` | Recalcula os grupos de rajada (registra `Burst state: N rows changed`) |
| `python facet.py --detect-sequences` | Detecta bracketings de exposição e panorâmicas (roda após cada escaneamento; veja a nota) |
| `python facet.py --detect-panoramas` | Detecta conjuntos de panorâmica a partir das miniaturas armazenadas (executa antes o passo de bracketing; CPU) |
| `python facet.py --detect-duplicates` | Detecta fotos duplicadas por pHash (registra `Duplicate state: N rows changed`) |
| `python facet.py --sweep-dedup-thresholds [labels.json]` | Avalia limiares de cosseno de quase-duplicatas (precisão/revocação com rótulos) |
| `python facet.py --generate-captions` | `[GPU]` `[12gb/16gb/24gb]` Gera legendas de IA com o VLM |
| `python facet.py --translate-captions` | Traduz as legendas em inglês para o idioma configurado (CPU, MarianMT) |
| `python facet.py --extract-gps` | Copia o GPS do EXIF para o banco de dados; ignora localizações definidas no visualizador |
| `python facet.py --rescan-gps` | Reextrai o GPS do EXIF de todas as fotos (sobrescreve); ignora localizações definidas no visualizador |
| `python facet.py --recompute-embeddings` | Recalcula os embeddings CLIP/SigLIP de todas as fotos (necessário após trocar de modelo) |
| `python facet.py --score-topiq` | `[GPU]` Repontua `topiq_score` de toda foto com miniatura (sobrescreve) |
| `python facet.py --backfill-exif-meta` | Relê com o exiftool o tamanho do ficheiro, a compensação de exposição, o flash, o balanço de brancos, o modo de medição, o modo de exposição, o artista e o copyright das fotos cujo tamanho de ficheiro continua vazio, sem recalcular pontuações. Requer exiftool; retomável (confirma a cada 500 fotos); os ficheiros que o exiftool não consegue ler ficam vazios e são contados (ver `python database.py --cleanup-missing-photos`) |
| `python facet.py --backfill-focal-35mm` | Preenche a distância focal equivalente a 35 mm a partir do EXIF onde faltar |
| `python facet.py --backfill-clipping` | Deriva as porcentagens de clipping por canal a partir dos histogramas armazenados (retomável) |
| `python facet.py --backfill-raw-companions [PATH]` | Registra quais fotos JPEG/HEIF têm ao lado um RAW de mesmo nome (o filtro *Com RAW associado* da galeria). Lista cada pasta uma única vez e não decodifica nenhuma imagem. Com PATH, só as fotos nessa pasta ou abaixo dela (um caminho relativo funciona). Uma biblioteca existente precisa de uma análise ou deste comando antes que o filtro encontre algo |
| `python facet.py --recompute-silhouette` | Rederiva `is_silhouette` com a regra que considera rostos (veja a nota) |
| `python facet.py --repair-int-columns` | Arredonda valores fracionários que um gravador EXIF externo salvou em colunas inteiras (como ISO) |
| `python facet.py --repair-neutral-iqa` | Limpa as falsas pontuações IQA neutras de 5.0 armazenadas antes da 1.20 (veja a nota) |
| `python facet.py --compute-recommendations` | Analisa o banco de dados e mostra um resumo da pontuação |
| `python facet.py --compute-recommendations --verbose` | Mostra estatísticas detalhadas |
| `python facet.py --compute-recommendations --apply-recommendations` | Aplica automaticamente as correções de pontuação; o que é apenas informativo, como as médias por categoria, não é aplicado |
| `python facet.py --compute-recommendations --simulate` | Pré-visualiza as alterações projetadas |

**`--dry-run`** mostra uma prévia de escaneamentos, `--import-sidecars`, `--detect-moments` / `--recompute-moments`, `--detect-junk` / `--recompute-junk`, `--recompute-silhouette` e `--immich-sync`. As prévias sobre dados salvos abrem o banco de dados existente somente para leitura, sem migrar seu esquema nem mudar seu modo de journal. Os outros comandos que gravam no banco de dados, na configuração, em exportações ou relatórios recusam `--dry-run` com o código de saída 2 antes de executar; isso inclui a extração e releitura de GPS, o recálculo e treinamento com modelos, o agrupamento de rostos, as recomendações e as exportações sidecar. Execute esses comandos sem `--dry-run` somente quando quiser aplicá-los. `--auto-cull` tem abaixo seu próprio fluxo, com prévia por padrão.

**`--recompute-average`** não salva nenhum instantâneo: para reverter, restaure um snapshot de pesos e recalcule. Depois de atualizar da 1.20 ou anterior, execute primeiro `--recompute-silhouette` e depois `--recompute-average` duas vezes. A primeira passagem armazena novos percentis, então a segunda ainda altera algumas linhas.

**Momentos.**

- `--detect-moments` codifica cada legenda nova uma vez em `caption_embedding`. O primeiro preenchimento de uma biblioteca existente é melhor em uma GPU; acrescente `--limit N` para experimentar em uma amostra.
- Acrescente `--dry-run --verbose` a `--recompute-moments` (ou `--detect-junk`) para pré-visualizar sem gravar.
- `narrative_moments.vlm_tiebreak` (12gb/16gb/24gb): quando `narrative_moments.vlm_tiebreak.enabled` está definido, o VLM do perfil reclassifica os quadros de baixa confiança.
- `--discover-moments` agrupa os embeddings de legenda armazenados e dá nome a cada grupo. Nunca reescreve a configuração ativa. Execute antes `--detect-moments`; ajuste com `--discover-min-cluster-size N`.
- `--generate-captions` ignora fotos sem rótulo, `other` e de baixa confiança quando `narrative_moments.caption_min_confidence > 0`.

**Lixo.** As fotos limpas são marcadas `not_junk`, então as execuções seguintes verificam apenas as novas.

**`--detect-text`** é opcional: exige `ocr.enabled` no `scoring_config.json` e `pip install easyocr`. Veja [Configuração — OCR](CONFIGURATION.md#ocr).

**`--detect-sequences`** encontra bracketings de exposição pelo EXIF, depois panorâmicas pela geometria das miniaturas, e move o líder de cada rajada para a sua exposição base. Também roda em `--upgrade-db`. As visões de triagem **Bracketings de exposição** / **Panoramas** / **Panoramas HDR** do visualizador e os alternadores `hide_brackets` / `hide_panoramas` não fazem nada até ele rodar. Cada execução rotula de novo toda a biblioteca, então rodá-lo de novo (ou `--detect-panoramas`) escolhe um novo quadro representativo depois que você faz a triagem do antigo.

**`--upgrade-db`** migra o esquema e executa: extract-gps, recompute-iqa, saliency, backfill-composition, face-signals, blinks, eyes-expression, burst, detect-sequences, average, detect-duplicates. Mantém a pontuação de olhos abertos que um rosto já tem: para fotos que uma versão anterior escaneou sem o MediaPipe, execute antes `--recompute-face-signals --force`, que recalcula todos os rostos e também substitui as pontuações do MediaPipe. É seguro rodar de novo, nunca substitui um valor de composição medido por uma varredura e pula passos pesados como a legendagem. Também endireita as miniaturas HEIF deixadas de lado pelo pillow-heif 1.6, com os seus rostos, e recalcula a composição delas com regras simples (`--recompute-composition-gpu` restaura a do SAMP-Net); os arquivos originais nunca são gravados. Os arquivos HEIF que ele não consegue ler são tentados de novo na execução seguinte.

**`--recompute-composition-cpu`** substitui as pontuações do SAMP-Net por regras simples que seguem menos bem as avaliações das pessoas. Em uma biblioteca pontuada com o SAMP-Net, use `--recompute-composition-gpu`. Este comando e `--backfill-composition` salvam a cada 500 fotos: um salvamento no visualizador não espera mais a execução inteira, e uma execução interrompida mantém o que foi salvo. Para terminar, execute o mesmo comando novamente; `--backfill-composition` processa apenas as fotos que faltam, `--recompute-composition-cpu` começa do início.

**`--recompute-silhouette`** lê apenas o banco de dados, faz commit por lote e respeita `--dry-run`.

- O relatório agrupa as fotos conforme a correspondência das caixas de rostos com a miniatura: `exact`, `scaled`, `count_mismatch` (correspondência não validada), `other`.
- Uma foto sem rostos, ou cujas caixas não podem ser posicionadas, é definida como 0.
- Fotos com `face_count` NULL, ou com rostos mas sem miniatura, são deixadas em paz (`skipped_face_count_null` / `skipped_no_thumbnail`).
- Execute `--recompute-average` depois. Veja [SCORING.md](SCORING.md).

**`--repair-int-columns`** lê apenas o banco de dados. A galeria os mostra corretamente sem ele, mas filtros de intervalo e ordenações usam o valor armazenado, então uma foto mostrada como ISO 63 pode ser perdida. Valores que não podem ser inteiros viram NULL.

**`--repair-neutral-iqa`** define como NULL todo valor exatamente 5.0 em `aesthetic_iaa`, `face_quality_iqa` e `liqe_score`, e imprime a contagem por coluna.

- Deixa em paz `aesthetic`, `topiq_score`, `aesthetic_v25` e `quality_score`.
- Uma pontuação real de exatamente 5.00 também é limpa; `--recompute-iqa` a preenche de novo, possivelmente um pouco diferente.
- Depois, execute `--recompute-iqa` e `--recompute-average`.
- Recusado com `--dry-run` (código de saída 2). Não faz parte de `--upgrade-db`. Recarregue as páginas abertas da galeria para ver os novos intervalos de filtro.

### Modelos de Qualidade Suplementares

Três modelos PyIQA pontuam além da estética principal do TOPIQ. Compartilham VRAM com o TOPIQ e rodam no escaneamento multi-passo padrão.

- **TOPIQ IAA** (`--pass quality-iaa`): mérito artístico treinado no AVA, separado da qualidade técnica. Armazenado como `aesthetic_iaa`.
- **TOPIQ NR-Face** (`--pass quality-face`): qualidade da região do rosto. Armazenado como `face_quality_iqa`.
- **LIQE** (`--pass quality-liqe`): pontuação de qualidade mais um diagnóstico de distorção (desfoque de movimento, superexposição, ruído). Armazenado como `liqe_score`.

Quando um modelo não consegue pontuar uma foto:

- Armazena NULL, não um 5.0 neutro. Um erro de falta de memória da GPU é tentado de novo primeiro com metade do tamanho do lote, até uma imagem.
- O LIQE ignora miniaturas cujo lado menor tem menos de 224 px (após limitar o lado maior a 1024 px).
- O NR-Face ignora fotos com `face_count` 0. Uma foto em que ele não encontra rosto é lembrada em `iqa_declined` até um novo escaneamento (`--force`), `--refresh-thumbnails` ou `--fix-thumbnail-rotation`. Atualizar o pyiqa não a limpa.
- Outras falhas não são armazenadas; o próximo `--recompute-iqa` tenta de novo.
- Em `--pass quality`, `quality-iaa`, `quality-face` e `quality-liqe`, uma foto que falha mantém o valor armazenado.
- Um escaneamento completo registra uma foto cujo modelo TOPIQ falha, para `--retry-failed`; `--pass quality` não.

`--recompute-iqa` preenche apenas colunas NULL e nunca substitui um valor armazenado, inclusive um 5.0 neutro de uma versão anterior. Limpe-os com `--repair-neutral-iqa`, depois execute `--recompute-iqa` e `--recompute-average`, ou reescaneie com `--force`. Veja [Supplementary IQA Dimensions](SCORING.md#dimensões-suplementares-de-iqa).

### Benchmarks e pontuações suplementares

| Comando | Descrição |
|---------|-------------|
| `python scripts/compute_aesthetic_clip.py --db <path>` | Preenche `aesthetic_clip` a partir dos embeddings em cache (sem inferência de imagem; fora do `aggregate` padrão). Veja [SCORING.md](SCORING.md#sinais-suplementares-não-no-agregado-padrão) |
| `python scripts/benchmark_aesthetic.py --db <path> --ava AVA.txt --photo-dir <dir>` | Calcula SRCC + PLCC contra a verdade de referência do AVA para toda coluna de pontuação |

### Saliência do Sujeito

`--pass saliency` e `--recompute-saliency` usam o BiRefNet-dynamic (`ZhengPeng7/BiRefNet_dynamic`, via `transformers`, ~3 GB de VRAM) para encontrar o sujeito e então derivam quatro métricas:

- **Nitidez do Sujeito**: o sujeito está em foco (variância do Laplaciano, sujeito vs fundo).
- **Proeminência do Sujeito**: área do sujeito / área do quadro. Alta para um sujeito dominante (por exemplo, macro).
- **Posicionamento do Sujeito**: pontuação da regra dos terços para o centroide do sujeito.
- **Separação do Fundo**: contraste de bordas entre sujeito e fundo (qualidade do bokeh).

A saliência roda em todos os perfis; `legacy` a roda na CPU, mais lento. `--recompute-saliency` funciona com o volume da biblioteca offline e é retomável. Placas gráficas (CUDA) e a CPU processam uma foto por vez: numa placa de 16 GB, em 96 fotos, uma por vez levou 0,21 s por foto com pico de 2,32 GiB de VRAM reservada, e quatro por vez 0,20 s com 8,06 GiB. Computadores Apple processam no máximo duas; se a memória não bastar para um par, as fotos dele são refeitas uma por vez.

**Sem placa gráfica**, em um PC x86-64 com Windows ou Linux, AVX2 e Python 3.11 ou mais recente, o modelo roda com o OpenVINO (`requirements.cpu.txt`, parte de toda instalação para CPU). A primeira execução o converte uma única vez (no máximo cerca de 20 segundos no PC citado abaixo; o Facet usa então até 4,7 GiB de memória no total) e guarda a cópia (467 MB por tamanho) em `pretrained_models/openvino`; uma nova revisão do modelo ou uma nova versão do OpenVINO ou do PyTorch o converte de novo. Ali uma varredura lê a foto em 768 pixels em vez de 1024, o que leva metade do tempo e encontra o assunto igualmente bem (288 fotos públicas, comparadas com máscaras feitas por pessoas): em um Ryzen 5 7600X de 6 núcleos com Windows, 2,1 s por foto em vez de 4,3 s (14 fotos, com outros programas em execução). O `--recompute-saliency` só tem as pequenas miniaturas guardadas, nas quais 768 se saiu um pouco pior, por isso mantém 1024 e converte a própria cópia. Um número em `models.saliency.resolution` vale para ambos. Um segundo arquivo ao lado da cópia (no máximo 593 MB) guarda o modelo preparado para o processador, de modo que uma inicialização posterior o carrega em 2,9 s em vez de 7,9 s nesse PC (em 1024 pixels). O arquivo é verificado a cada carregamento, criado de novo se estiver danificado ou se o processador mudar, e só é gravado com pelo menos 2 GiB livres no disco. Se o OpenVINO faltar ou informar um erro, um aviso diz o motivo e o PyTorch faz o trabalho: 3,9 s por foto em 768 pixels no Windows (5 fotos), com os mesmos valores. Os Macs usam sempre o PyTorch.

- **Uma foto com falha** é registrada como ERROR e nada é gravado. Uma foto nunca pontuada continua NULL e é pega pelo próximo `--recompute-saliency`; uma que já tinha saliência mantém os seus valores, mesmo com `--recompute-saliency --force`. Um novo escaneamento completo (por exemplo, `python facet.py --force`) grava NULL para ela.
- **Uma foto sem sujeito** grava nitidez, posicionamento e separação NULL, proeminência 0.0 e `subject_bbox` NULL (e `power_point_score` NULL, do passo de composição). Isso é definitivo; não é medido de novo.
- **Linhas antigas** gravavam um 5.0 neutro. `--recompute-saliency` as reescreve, e `--backfill-composition` limpa o dos pontos de força, exceto em uma foto que uma execução com `--pass` tenha atualizado desde então: ela o mantém até uma nova varredura completa. `--recompute-saliency` também pega fotos pontuadas antes de `subject_bbox` existir.
- Uma métrica opcional NULL é excluída do agregado e o seu peso é redistribuído pelas métricas presentes; só se faltarem todas, o agregado usa o valor neutro 5.0. Veja [Sistema de Pontuação](SCORING.md).

### Modelos de Marcação

O modelo de marcação depende do perfil de VRAM:

| Perfil | Modelo | Como funciona |
|---------|-------|-------------|
| `legacy` | Similaridade CLIP | Similaridade de cosseno entre os embeddings da imagem e do texto das tags. Nenhum modelo extra. |
| `8gb` | Similaridade CLIP | Igual ao legacy, sobre os embeddings CLIP ViT-L-14 armazenados. |
| `12gb` | Qwen3.5-2B | Modelo multimodal para marcação de cenas. |
| `16gb` | Qwen3.5-2B | Modelo multimodal para marcação de cenas. |
| `24gb` | Qwen3.5-4B | Modelo multimodal maior. |

Todos os marcadores mapeiam a sua saída para o vocabulário de tags configurado. Uma palavra do VLM fora dele só vira tag se for essa mesma tag escrita de outra forma (separadores, singular/plural); caso contrário, é mantida como foi escrita, ou descartada se for o cabeçalho do prompt “weather” ou “other”. Use `--recompute-tags` para remarcar com o modelo do perfil, ou `--recompute-tags-vlm` para o VLM.

**Quando as tags são gravadas.** Nos perfis de similaridade CLIP (`legacy`/`8gb`, e `12gb`/`16gb`/`24gb` quando o passo VLM não está agendado), um escaneamento multi-passo marca durante o passo de embeddings, então a categoria e o agregado do escaneamento já as usam. Em `12gb`, `16gb` e `24gb`, quando um modelo de visão escreve as tags, o SigLIP 2 as ordena conforme combinam com a foto e as duas primeiras decidem a categoria (veja [Pontuação](SCORING.md#a-armadilha-da-tag-ausente)); `--pass tags`, `--recompute-tags` e `--recompute-tags-vlm` também as ordenam. Uma execução com qualquer outro `--pass` único (por exemplo `--pass embeddings`) não grava tags. `--pass tags` em um perfil CLIP para e aponta para `--recompute-tags`. As linhas existentes mantêm a categoria até `--recompute-average`.

### Modelos de Embedding

Dois modelos de embedding, selecionados por perfil de VRAM via `clip_config`:

| Config | Modelo | Dimensões | Usado por |
|--------|-------|-----------|---------|
| `clip` | SigLIP 2 NaFlex SO400M | 1152 | Perfis 12gb, 16gb, 24gb |
| `clip_legacy` | CLIP ViT-L-14 | 768 | Perfis legacy, 8gb |

Os embeddings alimentam a marcação, a detecção de duplicatas, a busca de fotos semelhantes e a estética CLIP+MLP (legacy/8gb). Trocar de modelo exige recalcular os embeddings de todas as fotos (`--force`, `--pass embeddings` ou `--recompute-embeddings`).

## Face Recognition

| Comando | Descrição |
|---------|-------------|
| `python facet.py --extract-faces-gpu-incremental` | Extrai rostos das fotos novas (GPU, paralelo) |
| `python facet.py --extract-faces-gpu-force` | Reextrai os rostos de todas as fotos; os de cada foto só são substituídos quando a sua nova detecção tem êxito (GPU; as pessoas nomeadas são mantidas; extrator permissivo no modo comercial) |
| `python facet.py --cluster-faces-incremental` | Agrupamento HDBSCAN, mantém as pessoas existentes (CPU) |
| `python facet.py --cluster-faces-incremental-named` | Agrupamento, mantém apenas as pessoas nomeadas e as que têm um rosto adicionado manualmente (CPU) |
| `python facet.py --cluster-faces-force` | Reagrupamento completo, exclui todas as pessoas, exceto as que têm um rosto adicionado manualmente (CPU) |
| `python facet.py --suggest-person-merges` | Sugere possíveis mesclagens de pessoas |
| `python facet.py --suggest-person-merges --merge-threshold 0.7` | Usa um limiar mais rigoroso |
| `python facet.py --refill-face-thumbnails-incremental` | Gera as miniaturas de rostos que faltam (CPU, paralelo) |
| `python facet.py --refill-face-thumbnails-force` | Regenera TODAS as miniaturas de rostos (CPU, paralelo); um rosto cuja foto não pode ser lida mantém a atual |

## Thumbnail Management

| Comando | Descrição |
|---------|-------------|
| `python facet.py --fix-thumbnail-rotation` | Gira as miniaturas armazenadas para coincidir com a orientação EXIF |
| `python facet.py --refresh-thumbnails` | Reconstrói as miniaturas RAW a partir da pré-visualização embutida na câmera |
| `python facet.py --refresh-thumbnails --refresh-thumbnails-workers 16` | Igual, com mais leituras em paralelo |

**`--fix-thumbnail-rotation`** é para fotos processadas antes de a orientação EXIF ser tratada. Lê apenas o cabeçalho EXIF e a miniatura armazenada.

**`--refresh-thumbnails`** renderiza de novo a miniatura armazenada de toda foto RAW pelo perfil de exibição (primeiro a pré-visualização da câmera, demosaico como alternativa; veja [CONFIGURATION.md](CONFIGURATION.md#decodificação-raw)). Use-o em uma biblioteca escaneada antes de esse perfil existir: as miniaturas antigas achatam as diferenças de exposição entre quadros de bracketing. Não carrega nenhum modelo e não altera nenhuma pontuação.

- A **velocidade** depende da vazão do disco ou da rede, não da CPU. `--refresh-thumbnails-workers` (padrão 8) define quantos arquivos são lidos ao mesmo tempo: aumente em um compartilhamento de rede rápido, diminua em um disco local lento. Valores muito altos custam memória.
- **Retomável.** Interrompa com Ctrl-C e a próxima execução continua de onde parou. Uma execução concluída recomeça do zero na vez seguinte.
- As **renderizações pretas** (por exemplo, de um RAW truncado) são descartadas: a foto mantém a miniatura antiga, é registrada pelo nome e é tentada de novo na próxima execução.
- Os **quadros de bracketing** são renderizados sem a pré-visualização da câmera nem ganho de exposição, de modo que cada bloco mostra o que o sensor registrou (veja [CONFIGURATION.md](CONFIGURATION.md#quadros-de-bracketing-são-renderizados-sem-correção)). Execute-o depois de `--detect-sequences`.

### O que atualiza uma miniatura armazenada

As miniaturas são feitas no momento do escaneamento, então uma biblioteca escaneada antes de o perfil de exibição existir mantém a renderização antiga na grade da galeria. Duas coisas as atualizam:

| Caminho | Cobre | Custo |
|------|--------|------|
| Um novo escaneamento (`python facet.py <dir>`) | Tudo o que ele escaneia, miniatura e histograma | Execução completa de pontuação |
| `--refresh-thumbnails` | A miniatura de toda linha RAW | Limitado pelo armazenamento, horas em uma biblioteca grande |

**Nada acontece por conta própria.** A visão de detalhe sempre renderiza do zero, mas a grade da galeria mostra a miniatura armazenada. Um banner dispensável conta as linhas ainda pendentes. A contagem pode atrasar até uma hora após um novo escaneamento; `--refresh-thumbnails` e `python database.py --refresh-stats` a atualizam.

## Diagnostics

| Comando | Descrição |
|---------|-------------|
| `python facet.py --doctor` | Executa verificações de diagnóstico (Python, SQLite, GPU, ONNX Runtime, dependências, configuração, banco de dados) |
| `python facet.py --doctor --simulate-gpu "RTX 5070 Ti" --simulate-vram 16` | Simula hardware de GPU para o diagnóstico |

`--doctor` informa as versões do Python e do SQLite, a versão do PyTorch/CUDA, a GPU e o driver, a versão e os provedores do ONNX Runtime, o perfil de VRAM recomendado, as dependências opcionais e o estado da configuração/banco de dados. Em CUDA, ele também testa o carregamento do ONNX Runtime na GPU. Quando o PyTorch ou o ONNX Runtime é a versão errada, imprime o comando `pip install` que a corrige (veja [ONNX Runtime for face detection](INSTALLATION.md#onnx-runtime-para-detecção-de-faces)).

O SQLite 3.7.0 a 3.51.2 tem uma [falha rara](https://www.sqlite.org/wal.html#walresetbug) que pode danificar um banco de dados quando dois programas gravam nele no mesmo instante. Ela está corrigida em 3.51.3, 3.50.7 e 3.44.6. Em uma versão mais antiga, `--doctor` mostra um aviso com o caminho para uma mais nova: conda, o Python 3.12 do uv ou as atualizações da sua distribuição Linux, que pode corrigi-la sem mudar o número. Com o Homebrew, execute `brew upgrade`. No Docker, o SQLite vem com a imagem.

`--simulate-gpu NAME` e `--simulate-vram GB` exigem `--doctor`; `--simulate-vram` exige também `--simulate-gpu`.

| Comando | Descrição |
|---------|-------------|
| `python facet.py --check-raw-rendering` | Renderiza 20 fotos RAW amostradas com a configuração de decodificação antiga e a atual |
| `python facet.py --check-raw-rendering 50` | Amostra 50 fotos em vez disso |

Somente leitura. Imprime o brilho médio de cada renderização: o auto-brilho do LibRaw, o demosaico de ganho fixo e a pré-visualização da câmera. Use-o para conferir `raw_decode.bright` nos seus arquivos antes de um escaneamento ou de `--refresh-thumbnails`. As colunas de ganho fixo e de pré-visualização preservam os passos de exposição de um bracketing; o auto-brilho os achata.

## Model Information

| Comando | Descrição |
|---------|-------------|
| `python facet.py --list-models` | Mostra os modelos disponíveis e os requisitos de VRAM |

## Weight Optimization (Pairwise Comparison)

| Comando | Descrição |
|---------|-------------|
| `python facet.py --comparison-stats` | Mostra estatísticas das comparações pareadas |
| `python facet.py --optimize-weights` | Otimiza os pesos a partir das suas comparações; aplicados só se passarem em um teste com dados retidos (veja a nota) |
| `python facet.py --optimize-weights --optimize-force` | Aplica os pesos otimizados mesmo que falhem no teste |
| `python facet.py --optimize-weights --optimize-sources vote,culling` | Treina apenas com estas fontes de comparação |
| `python facet.py --optimize-weights --optimize-category portrait` | Treina uma categoria e grava o seu bloco v4 `categories[].weights` |
| `python facet.py --auto-tune-categories` | **Somente superadmin** (`--user` no modo multiusuário): informa a prontidão de rótulos por categoria (apenas relatório) |
| `python facet.py --sync-label-comparisons` | Reconstrói os pares derivados de avaliações (source=rating) a partir de estrelas, favoritos e rejeições |
| `python facet.py --train-ranker` | Treina o ranqueador pessoal e grava learned_scores se superar o agregado |
| `python facet.py --train-ranker --ranker-category portrait` | Treina o ranqueador em uma única categoria |
| `python facet.py --train-ranker --train-ranker-force` | Grava learned_scores mesmo que o limite de precisão falhe |
| `python facet.py --train-ranker --user alice` | Treina com as comparações desse usuário e grava os seus learned_scores (modo multiusuário) |
| `python facet.py --train-keeper` | Treina a **cabeça de classificação de fotos mantidas** a partir das suas decisões de triagem (veja a nota) |
| `python facet.py --train-keeper --train-keeper-force` | Mantém a cabeça mesmo que o seu limite falhe (também respeita `--ranker-category` e `--user`) |
| `python facet.py --report-unreviewed-bursts` | Conta os grupos de rajada ainda não revisados (somente leitura) |
| `python facet.py --eval-iqa-srcc` | Informa o quanto cada métrica IQA/estética coincide com as suas avaliações por estrelas (SRCC; somente leitura) |
| `python facet.py --evaluate-models SLOT` | Classifica modelos candidatos de um slot pela concordância com as suas escolhas (somente leitura; veja a nota) |
| `python facet.py --mine-insights` | Relatório sobre rótulos, correlações de métricas, categorias, deriva de percentis e comparações |
| `python facet.py --mine-insights report.json` | Igual, e grava o relatório completo em JSON |
| `python calibrate.py --db <path> --ava-annotations AVA.txt` | Calibra os pesos das categorias contra o [conjunto de dados AVA](https://github.com/imfing/ava_downloader) (somente leitura; imprime propostas) |
| `python calibrate.py --db <path> --ava-annotations AVA.txt --categories landscape,portrait --apply` | Limita a estas categorias e grava os pesos no `scoring_config.json` |
| `python calibrate.py --db <path> --ava-annotations AVA.txt --method nelder-mead` | Escolhe o otimizador (`de` = evolução diferencial, padrão; `nelder-mead` = simplex local) |
| `python calibrate.py --db <path> --ava-annotations AVA.txt --ava-tags` | Usa também as tags do AVA (`--ava-tags-only` só para tags; `--apply-filters` para ajustar limiares de filtros) |

**`--optimize-weights`** treina com todas as fontes de comparação, ponderadas pela confiabilidade. Os novos pesos só são aplicados se superarem os atuais em comparações retidas (validação cruzada de 5 partes, teste de McNemar unilateral, p < 0.05, ganho de pelo menos 2 pontos percentuais). Aplicar também recentraliza o `modifiers.bonus` da categoria, de modo que as suas fotos são reordenadas em vez de todas deslocadas. Veja [SCORING.md](SCORING.md).

**`--train-keeper`** aprende com os pares `source='culling'` e só é mantido se superar a heurística da seleção automática em dados retidos. Ele alimenta as escolhas da seleção automática e o emblema "existe uma foto melhor neste grupo". Enquanto não há pares de triagem suficientes, a heurística é usada. Retreina sob o mesmo gatilho de `--train-ranker`. Tanto `--train-ranker` quanto `--train-keeper` são testados apenas em fotos e rajadas deixadas fora do treinamento. Eles param com "not enough choices yet" quando suas escolhas cobrem menos de cinco grupos de fotos separados ou deixam menos de 30 pares para testar; as pontuações e a cabeça salvas antes são mantidas. A partir de 150 pares, se cobrirem fotos separadas suficientes para testar isso, cada execução de `--train-ranker` também escolhe com que fidelidade segue as suas escolhas e quanto a aparência de uma foto conta ao lado das suas pontuações.

**`--evaluate-models SLOT`** slots: `aesthetic`, `quality`, `faces-detect`, `faces-recognize`, `faces-centroid`, `blink`, `face-quality`, `end-to-end`, `weights`.

- `--candidates a,b` escolhe os candidatos (`stored:<column>` ou um nome registrado).
- `--eval-out PATH` define a saída (padrão `.facet_cache/eval/<slot>-<timestamp>.json`).
- Os slots de rostos comparam com os rostos InsightFace armazenados em vez das suas escolhas, então servem apenas para bibliotecas em modo padrão: `faces-detect` (por padrão `yunet`, `yunet@<conf>`, `blazeface`; com `--face-labels` também `insightface@640`, `insightface@1024`, `insightface@1280`, `insightface-tiled`, `insightface-tiled-cond`, `yunet-tiled`; `insightface-tiled-cond` só divide em blocos quando a passagem em quadro inteiro encontra um rosto com menos de 80 px, e `insightface-tiled-cond@<px>` também divide imagens cujo lado maior excede `<px>`), `faces-recognize` (`sface`, `sface@<threshold>`), `faces-centroid` (ajusta o `merge_threshold` do SFace / a mesclagem automática), `blink` (varre o limiar permissivo de piscada).
- `--face-labels PATH` (somente `faces-detect`) pontua contra caixas rotuladas à mão com `python -m optimization.face_labels import` em vez dos rostos armazenados, por isso funciona em qualquer biblioteca. O relatório acrescenta recall por tamanho de rosto (faixas de área `<0.1% / 0.1-0.5% / 0.5-1% / 1-5% / >5%`, faixas por lado menor `<20 / 20-40 / >40 px`) com intervalos bootstrap, falsos positivos por foto sem rosto, segundos por foto (média e mediana, após uma chamada de aquecimento não cronometrada por candidato; `detector_time_ratio` usa a mediana), VRAM de pico (do dispositivo inteiro) e uma seção de verificação cannot-link a jusante. Sem `--candidates` roda o conjunto de referência completo listado acima; os deltas `vs_baseline` e as verificações da regra de adoção só aparecem se `insightface@640` estiver entre os candidatos. `--limit` é ignorado. Com o `min_face_size` padrão de 20, a faixa `<20 px` ainda é relatada, mas seu recall é cerca de 0, pois toda detecção assim é filtrada; passe uma `--config` com `face_detection.min_face_size` em 0 para medir o detector sem filtro. Somente leitura; o banco de dados não muda. Fluxo de rotulagem: [testdb/README.md](../../testdb/README.md).
- `weights` recalcula a pontuação de cada foto com a base (`--config`) e com cada candidato, um arquivo JSON de override de configuração que deve conter a lista `categories` completa (as listas são substituídas inteiras, então os pesos de uma única categoria não podem viajar sozinhos; só `weights` e `modifiers` de cada categoria podem diferir): `python facet.py --evaluate-models weights --candidates a.json,b.json`. `--candidates` é obrigatório e `--limit` é ignorado. Os dois modos de licença são sempre informados, cada um com suas métricas indisponíveis (em `commercial`, o peso de uma métrica indisponível é descartado e redistribuído entre as demais). Por categoria e no total, o relatório traz a concordância com suas escolhas decisivas (IC, `n_pairs`, `coverage`; os votos de todos os usuários são reunidos e um voto repetido no mesmo par conta cada vez para o mínimo de 30 pares e o bootstrap; um voto entre duas categorias vai para `mixed`), o IC bootstrap pareado da diferença candidato menos base, o deslocamento da distribuição das pontuações sobre todas as fotos e um `ship_check` apenas informativo. Um grupo com menos de 30 pares decisivos é marcado como `insufficient_pairs`. Se a própria configuração base for commercial, o bloco `default` é marcado `meaningful: false` e ignorado por `ship_check`. Somente leitura: nada é aplicado e nenhum peso padrão muda.
- `--limit N` limita as fotos (padrão 600) ou os rostos de referência (padrão 1200).

## Configuration

O `scoring_config.json` é um **override**: contém apenas as configurações que você alterou, sobre `config/scoring_config.default.json`. Sem arquivo de configuração, o Facet roda com os padrões. Veja [Configuração](CONFIGURATION.md#padrões-e-seu-override).

Qual arquivo é lido:

1. `--config` sempre vence.
2. Senão `FACET_CONFIG`, se definida. Aplica-se a `facet.py`, `database.py`, `tag_existing.py`, `diagnostics.py`, `calibrate.py` e `viewer.py`. O `viewer.py` não tem `--config`, então esta é a sua única forma de override.
3. Senão, para as ferramentas CLI (não o `viewer.py`), um `scoring_config.json` no **diretório de trabalho**, para que uma biblioteca possa carregar a sua própria configuração.
4. Senão o arquivo ao lado da instalação. Se ele não existir, valem os padrões distribuídos.

Um caminho nomeado por `--config` ou `FACET_CONFIG` que não existe é um erro, não "usar os padrões". O visualizador registra o caminho ausente e se recusa a iniciar em modo aberto.

Variáveis de ambiente relacionadas:

- `FACET_MODELS_DIR`: onde ficam os pesos de modelos baixados automaticamente. Padrão `<install>/pretrained_models`; defina-a quando a pasta de instalação é somente leitura.
- `FACET_PLUGINS_DIR`: a pasta onde se procuram módulos de plugin. Padrão `<install>/plugins`.
- `FACET_HOME`: o launcher do app macOS coloca dados, configuração, caches e logs nesta única pasta em vez de `~/Library/Application Support/Facet`, `~/Library/Caches/Facet`, `~/Library/Logs/Facet` (para testes e CI).
- `FACET_ACCESS_KEY`: definida pelo launcher do app macOS. O visualizador então recusa todo pedido, exceto `/mcp`, que não traga o cookie `facet_access` nem o cabeçalho `X-Facet-Access-Key` com esta chave; abrir `/api/access?access_key=<key>` uma vez define o cookie.

> **Aviso:** o `viewer.py` nunca lê um `scoring_config.json` do diretório em que você o inicia. Se você o inicia a partir de uma biblioteca e a raiz da instalação não tem configuração, ele roda com os padrões: um `viewer.edition_password` vazio e nenhuma senha do visualizador, de modo que qualquer pessoa pode navegar.

```bash
# 1. --config vence sobre tudo. Um arquivo ausente é um erro.
python facet.py --config /srv/facet/wedding.json /photos/wedding

# 2. $FACET_CONFIG fornece o padrão quando --config é omitido (o Docker define isso).
export FACET_CONFIG=/config/scoring_config.json
python facet.py /photos            # lê /config/scoring_config.json
python facet.py --config other.json /photos   # --config ainda o sobrepõe

# 3. Nenhum dos dois: uma configuração no DIRETÓRIO DE TRABALHO vence para as ferramentas CLI.
cd /photos/client-shoot          # tem o seu próprio scoring_config.json
python /opt/facet/facet.py .     # pontuado por /photos/client-shoot/scoring_config.json

# 4. Nenhum dos dois e nada aqui: recai na configuração ao lado da instalação.
cd /tmp
python /opt/facet/facet.py /photos   # lê /opt/facet/scoring_config.json
                                     # ausente ali = roda com os padrões distribuídos

# 5. O viewer.py nunca faz a etapa do diretório de trabalho.
cd /photos/client-shoot          # tem o seu próprio scoring_config.json -- irrelevante aqui
python /opt/facet/viewer.py      # ainda lê /opt/facet/scoring_config.json (ou $FACET_CONFIG)
```

| Comando | Descrição |
|---------|-------------|
| `python facet.py --validate-categories` | Valida as configurações de categoria |

## Tagging

| Comando | Descrição |
|---------|-------------|
| `python tag_existing.py` | Marca as fotos sem tags a partir dos embeddings CLIP armazenados |
| `python tag_existing.py --dry-run` | Pré-visualiza as tags sem salvar |
| `python tag_existing.py --threshold 0.25` | Limiar de similaridade personalizado (padrão: o `tag_threshold_percent` do perfil, distribuído como 8, ou seja 0.08) |
| `python tag_existing.py --max-tags 3` | Limita as tags por foto (padrão: 5) |
| `python tag_existing.py --force` | Remarca todas as fotos |
| `python tag_existing.py --db custom.db` | Usa um banco de dados personalizado |
| `python tag_existing.py --config my.json` | Usa uma configuração personalizada |

Em CUDA, os perfis SigLIP (`12gb`, `16gb`, `24gb`) agora codificam o vocabulário de tags em fp16, o que altera as tags de algumas fotos. Execute `python tag_existing.py --force` para remarcar as fotos marcadas antes. A CPU e os perfis `legacy`/`8gb` não mudam.

O passo de marcação ao fim de um escaneamento é pulado quando `tagging.enabled` é `false` ou nenhuma foto aguarda tags.

Este passo, `python facet.py --tag-untagged` e `python tag_existing.py` leem os embeddings armazenados e salvam as tags em lotes. Se forem interrompidos, os lotes concluídos continuam salvos. Execute `python facet.py --tag-untagged` para processar as fotos que ainda estão sem tags. Se você estava substituindo as tags existentes com `python tag_existing.py --force`, repita esse comando para marcar novamente todas as fotos com embeddings.

## Database Validation

| Comando | Descrição |
|---------|-------------|
| `python validate_db.py` | Valida a consistência do banco de dados (interativo) |
| `python validate_db.py --auto-fix` | Corrige todos os problemas automaticamente |
| `python validate_db.py --report-only` | Relata sem perguntar |
| `python validate_db.py --db custom.db` | Valida um banco de dados personalizado |

Verificações: intervalos de pontuação, métricas de rostos, corrupção de BLOB, tamanhos de embeddings, rostos órfãos, linhas cuja chave estrangeira aponta para uma linha inexistente, valores atípicos estatísticos. A exportação da base do visualizador recusa uma base com essas linhas. Esta verificação lista cada uma dessas linhas e não exclui nenhuma; só os rostos órfãos, que a verificação de rostos órfãos também cobre, são removidos por `--auto-fix`. A maioria dessas tabelas guarda avaliações, comparações ou álbuns, que uma correção de caminho pode religar e que uma exclusão perderia.

Tanto os reparos interativos quanto o `--auto-fix` pegam o bloqueio da biblioteca e verificam os problemas novamente antes de gravar. O modo interativo espera a sua confirmação inicial antes de pegar o bloqueio. Uma biblioteca ocupada termina com 75; um bloqueio inutilizável, com 1. `--report-only` e recusar os reparos não precisam do bloqueio de reparo. Fora isso, `validate_db.py` termina com 0 somente quando nada acionável foi encontrado ou todo problema foi corrigido, com 3 quando restam problemas para uma pessoa (somente relatório, reparos recusados ou ignorados, problemas sem correção) e com 2 quando um reparo de `--auto-fix` falhou. O código 1 continua reservado para erros de execução. Após um lote de reparos bem-sucedido, a validação é repetida mantendo o bloqueio da biblioteca. Os novos resultados determinam o código 0 ou 3, incluindo problemas revelados por um reparo e os resolvidos por outro.

## Database Maintenance

| Comando | Descrição |
|---------|-------------|
| `python database.py` | Inicializa ou atualiza o esquema e cria os índices que faltam (veja a nota) |
| `python database.py --info` | Mostra informações do esquema |
| `python database.py --migrate-tags` | Configuração única da tabela de consulta de tags (filtros de tags 10-50x mais rápidos) |
| `python database.py --rebuild-fts` | Reconstrói o índice de busca de texto completo a partir de legendas e tags |
| `python database.py --populate-vec` | Preenche a tabela de busca vetorial sqlite-vec a partir dos embeddings |
| `python database.py --refresh-stats` | Atualiza o cache de estatísticas |
| `python database.py --compact-config` | Remove do `scoring_config.json` todo valor igual ao padrão distribuído (faz antes um backup `0600`) |
| `python database.py --stats-info` | Mostra o estado e a idade do cache |
| `python database.py --vacuum` | Recupera espaço, desfragmenta. Precisa de espaço livre na unidade do banco de dados: cerca de 2,2 vezes o tamanho dos dados |
| `python database.py --analyze` | Atualiza as estatísticas do planejador de consultas |
| `python database.py --optimize` | Executa VACUUM e ANALYZE (mesmo espaço livre que `--vacuum`) |
| `python database.py --backup` | Grava um snapshot com data e hora, seguro com WAL (mantém `--keep N`, padrão 3) |
| `python database.py --export-viewer-db` | Exporta um banco de dados leve para o visualizador (sem BLOBs, miniaturas menores; incremental) |
| `python database.py --export-viewer-db --force-export` | Força uma reexportação completa |
| `python database.py --shrink-face-thumbnails` | Reduz os recortes de rosto que varreduras antigas ampliaram (`--dry-run` conta-os antes) |
| `python database.py --cleanup-orphaned-persons` | Remove pessoas sem rostos |
| `python database.py --cleanup-missing-photos` | Marca como desaparecidas as fotos que não estão mais no disco: saem da galeria e das contagens, mas as suas linhas e decisões ficam para o My Taste |
| `python database.py --cleanup-missing-photos --purge` | Exclui essas fotos em vez disso, com as suas tags, rostos, decisões e entradas de álbum |
| `python database.py --cleanup-missing-photos --dry-run` | Lista os arquivos ausentes sem alterar nada |
| `python database.py --cleanup-missing-photos --force` | Prossegue mesmo quando todas as fotos parecem ausentes (veja o aviso) |
| `python database.py --relink-photos` | Atualiza os caminhos de fotos que você mesmo moveu (pré-visualização por padrão). Veja [Religar fotos movidas](#religar-fotos-movidas) |
| `python database.py --migrate-storage-fs` | Move miniaturas e embeddings do banco de dados para o sistema de arquivos |
| `python database.py --migrate-storage-db` | Move miniaturas e embeddings do sistema de arquivos de volta para o banco de dados |
| `python database.py --add-user alice --role admin` | Adiciona um usuário (pede a senha) |
| `python database.py --add-user alice --role user --display-name "Alice"` | Adiciona um usuário com um nome de exibição |
| `python database.py --migrate-user-preferences --user alice` | Copia as avaliações das fotos para user_preferences (termina com 1 quando a tabela `user_preferences` está ausente) |

Escolha um único comando principal do `database.py` por execução; comandos conflitantes e modificadores órfãos saem com código 2 antes da inicialização ou das verificações de bloqueio. `--dry-run` pertence a `--cleanup-missing-photos` e `--shrink-face-thumbnails`, `--force` e `--purge` a `--cleanup-missing-photos`, `--force-export` a `--export-viewer-db`, `--role` / `--display-name` a `--add-user`, `--user` a `--migrate-user-preferences` e `--keep` a `--backup`. Escreva os nomes das opções por extenso. Sem comando principal, a inicialização normal do esquema continua sendo executada.

Os backups tratam `--db` como um caminho literal do sistema de arquivos, incluindo espaços, Unicode e caracteres reservados em URI como `#`, `?` e `%`, quando o sistema operacional os aceita. A atualização da antiga tabela de comparações é transacional: uma reconstrução que falhe ou seja interrompida preserva os votos originais. Se a inicialização informar uma tabela de recuperação `comparisons_new` existente, pare o visualizador, faça um backup e examine as duas tabelas de comparações antes da recuperação; a inicialização as preserva de propósito em vez de apagar votos possivelmente recuperáveis.

**`python database.py`** também cria os índices da galeria que faltam (veja [VIEWER.md](VIEWER.md#índices-da-galeria-e-cache-de-contagem)). Em uma biblioteca grande, execute-o uma vez antes de iniciar o visualizador; pode levar cerca de um minuto. Caso contrário, o visualizador os cria em segundo plano e recusa gravações nesse meio-tempo.

**`--backup`** publica um snapshot concluído com um nome único com data e hora antes de rotacionar os snapshots antigos. Execuções no mesmo segundo mantêm snapshots separados; uma cópia com falha deixa intactos os backups anteriores. O sistema de arquivos de destino deve oferecer suporte a hard links. O novo snapshot sempre conta como uma das cópias retidas. Gravações sobrepostas podem deixar temporariamente cópias extras até o próximo backup. Os arquivos `-wal` e `-shm` de um backup que não existe mais são removidos. Uma cópia à qual você mesmo deu o nome nunca é removida. Um backup cujo processo foi encerrado à força deixa uma pasta oculta `.<database>.backup-<time>.pending-<id>`, que pode ser tão grande quanto a biblioteca; o próximo backup a remove, e nunca a pasta de um backup ainda em execução no mesmo sistema. Não faça backup da mesma biblioteca ao mesmo tempo no Windows e no WSL2, nem em dois computadores: um dos dois pode falhar. Uma pasta deixada por uma versão anterior do Facet é apenas citada na saída: apague-a quando nenhum backup estiver em execução. Sem espaço livre suficiente, o comando informa quanto é necessário e quanto há livre, e não copia nada. Depois de um backup, mostra quanto todos os backups ocupam juntos; `--keep N` define quantos são mantidos.

**`--export-viewer-db`** mantém, durante a sincronização incremental, estas edições feitas no visualizador: avaliações, favoritos, decisões de manter ou rejeitar, álbuns, pilhas, tags manuais, marcas de rostos e objetos desenhadas à mão, locais e datas definidos à mão e locais privados. Sobrescreve o seguinte com o banco de dados de pontuação, então altere-o lá: pessoas (nomes, pessoas ocultas, mesclagens, de quem é um rosto detectado), legendas que o banco de dados de pontuação também tem, categorias definidas à mão, fotos mantidas em **Limpeza** e quais grupos de seleção já foram revisados. Uma exportação incremental geralmente esquece as mesclagens recusadas no visualizador e não copia as recusadas no banco de dados de pontuação. Os vínculos entre uma foto e as fotos usadas para criá-la são apenas adicionados: um removido no banco de dados de pontuação continua no visualizador. Uma foto marcada como na lixeira, movida ou desaparecida em qualquer um dos lados continua oculta no visualizador. As exportações completas omitem os locais salvos/recentes da origem. Veja [conclusão da exportação e nova tentativa](DEPLOYMENT.md#exportando-um-banco-de-dados-leve) para publicação, atualizações de esquema e recuperação após um erro. A exportação copia o estado do arquivo e sua data. O destino da movimentação e seu autor ficam na origem. As exportações incrementais preservam as marcas do visualizador. Uma marca da origem acompanha o banco de dados de análise. Se uma análise ou uma nova vinculação reencontrar o arquivo, a próxima exportação incremental limpa a marca no visualizador. As marcas feitas no visualizador são mantidas.

**`--shrink-face-thumbnails`** converte os recortes de rosto já gravados, sem as fotos originais. Um recorte ampliado volta ao tamanho de origem, calculado a partir da caixa gravada; é recodificado com `face_thumbnail_quality`, tal como as miniaturas de pessoas. Um rosto manual, ou um recorte cuja forma não corresponde à sua caixa, mantém o tamanho em pixels. Um recorte nunca é substituído por um maior, e as caixas, pontos de referência e dados de reconhecimento não são alterados. O recorte não regista a sua margem, por isso assume-se 0.3, ou `crop_padding` se for maior: se houver recortes criados com um `crop_padding` maior do que o atual (por exemplo 0.5), reponha esse valor antes de executar o comando, caso contrário ficam menores do que a origem (80% com 0.5 face a 0.3). `--dry-run` informa quantos recortes mudariam e o espaço poupado. O trabalho é gravado em lotes: pode ser interrompido e retomado, e uma segunda execução não altera nada. O visualizador pode ficar aberto. Execute depois `--vacuum` para devolver o espaço ao disco; é preciso ter livre, na unidade do banco de dados, cerca de 2,2 vezes o tamanho dos dados. Antes de começar, o log indica a cópia `--backup` mais recente ao lado do banco de dados, ou diz que não há nenhuma.

**`--migrate-tags`** é necessário uma vez. Depois, escaneamentos, `--recompute-tags`, `--recompute-tags-vlm` e `tag_existing.py` mantêm a tabela atualizada. Enquanto ela não está preenchida, os filtros de tags usam uma busca `LIKE` mais lenta.

**`--cleanup-missing-photos`** ignora as fotos já registradas como na lixeira, movidas ou desaparecidas; uma varredura ou religação que encontre o arquivo de novo retira a marca. Com `--purge`, também limpa o índice vetorial e zera os contadores de comparação do retreinamento automático. O estado da biblioteca, como modelos treinados, o estado da sincronização com o Immich e o instantâneo de percentis, é mantido.

> **Aviso:** sem `--force`, `--cleanup-missing-photos` para quando todas as fotos parecem ausentes, o que geralmente significa que um volume está desmontado. Confira a montagem antes de acrescentar `--force`.

**Dica de desempenho:** para bancos de dados grandes (50k+ fotos), execute `--migrate-tags`, `--rebuild-fts` e `--populate-vec` uma vez, depois `--optimize` de tempos em tempos.

## Web Viewer

| Comando | Descrição |
|---------|-------------|
| `python viewer.py` | Inicia o servidor em http://localhost:5000 (API + SPA Angular) |
| `python viewer.py --port 5001` | Usa outra porta (ou defina a variável de ambiente `PORT`; padrão 5000) |
| `python viewer.py --host 127.0.0.1` | Associa-se a uma interface específica (padrão `0.0.0.0`) |
| `python viewer.py --workers 4` | Serve a partir de N processos (padrão 1) |
| `python viewer.py --reload` | Para desenvolvedores: reinicia o servidor quando um arquivo `.py` muda. Verifica sem parar todos os arquivos `.py` da pasta do Facet, o que pode ocupar um núcleo do processador. Não combina com `--workers` |
| `python viewer.py --production` | O mesmo que `python viewer.py`; aceito para arquivos de serviço existentes |

## Triagem pelo terminal

Seleção automática sem interface: a versão de terminal da [Seleção automática](VIEWER.md#seleção-automática) do visualizador. As rejeições são gravadas no banco de dados. Os originais nunca são movidos nem excluídos; `--copy-keepers` copia os sobreviventes para uma pasta.

| Comando | Descrição |
|---------|-------------|
| `python facet.py --auto-cull [PATH]` | Faz a triagem das fotos já no banco de dados sob `PATH` (pasta ou arquivo; nada ou `all` = biblioteca inteira). **Simulação por padrão** |
| `python facet.py /path --auto-cull` | Escaneia `/path` e depois faz a triagem das fotos sob ele |
| `--apply` | Grava a triagem: rejeições, marcas de grupos revisados e pares de comparação `source='culling'` |
| `--copy-keepers DIR` | Copia para `DIR` toda foto não rejeitada do escopo, com o seu RAW / `.xmp` / `.acr` / `.dtdata` de mesmo nome-base |
| `--cull-strictness N` | Orçamento de fotos mantidas 0–100, mais alto mantém menos por grupo (padrão: `auto_cull.default_strictness`) |
| `--cull-min-keep N` | Mínimo de fotos mantidas por grupo (padrão `1`) |
| `--cull-reconsider-existing` | Reavalia fotos já classificadas, favoritas, mantidas ou rejeitadas (preservadas por padrão). |
| `--cull-group-by {all,burst,similar,scene}` | Quais grupos triar (padrão `all`) |
| `--cull-min-score X` | Rejeita também as fotos avulsas com pontuação agregada abaixo de `X` |
| `--cull-trim-brackets` | Rejeita também os quadros redundantes de bracketing de exposição (o `trim_brackets` do visualizador) |
| `--user NAME` | De quem usar as avaliações e rejeições; **obrigatório** em uma instalação multiusuário |

- **Simulação.** Sem `--apply` nada é gravado e a pasta de `--copy-keepers` não é criada. O resumo lista `groups`, `kept`, `rejected_by_groups`, `rejected_by_score`, `spanning_skipped` e, com `--copy-keepers`, `keepers`, `copied`, `already_present`, `skipped`, `errors` (`would_reject_*` / `would_copy` em uma simulação). O próprio `--dry-run` é recusado. Se um modelo de fotos mantidas treinado precisar ter os pesos corrigidos, carregá-lo ainda pode reescrever o `scoring_config.json`.
- **Escanear e depois triar** sempre escaneia de verdade; a triagem só roda se o escaneamento terminou. Não pode ser combinado com `--auto-cull PATH`, `--resume`, `--retry-failed` nem `--watch`.
- **Regras.** As mesmas da [Seleção automática do visualizador](VIEWER.md#seleção-automática): cada grupo mantém a sua melhor foto mais todas as que estão dentro da margem de rigor, no mínimo `--cull-min-keep`. Bracketings, panorâmicas e panorâmicas HDR são mantidos inteiros. `--apply` marca as fotos mantidas como **Mantida** e registra pares de comparação como faz `POST /api/culling/auto`; nenhum álbum de Destaques é preenchido.
- **Configuração.** As configurações [`auto_cull`](CONFIGURATION.md#auto-cull), `burst_scoring` e `similarity_groups` vêm da configuração do **servidor** (`FACET_CONFIG` ou o caminho padrão), não de `--config`. Se as duas discordarem no modo multiusuário, ele sai com 1.
- O **escopo** corresponde a caminhos reais locais, então as linhas armazenadas antes de um `path_mapping` ser definido não podem ser delimitadas por pasta: use `all` ou reescaneie. Uma rajada, bracketing ou panorâmica parcialmente fora do escopo é ignorada inteira (`spanning_skipped`). Os grupos de semelhantes e de cenas são calculados dentro do escopo.
- **`--cull-min-score`** (somente CLI) nunca rejeita quadros de bracketing ou panorâmica, fotos sem pontuação, favoritas, avaliadas ou **Mantidas**, nem fotos que uma triagem anterior já julgou, então uma segunda execução não rejeita nada de novo. Sempre poupa membros de rajadas. Poupa membros de grupos de semelhantes quando o agrupamento os encontrou (lê as `similarity_groups.max_photos` fotos mais recentes do escopo, padrão `10000`, e divide um grupo acima de `similarity_groups.max_group_size`, padrão `50`, em partes com um limiar mais rigoroso, cada uma triada como um grupo próprio, então uma cena longa não escapa mais da triagem). Poupa membros de grupos de cenas somente com `--cull-group-by scene`.
- **Cópia.** As fotos rejeitadas e os seus acompanhantes nunca são copiados. Arquivos de mesmo nome vindos de pastas diferentes recebem o sufixo `_1`; uma nova execução pula uma foto se ela e todos os seus acompanhantes já estiverem lá sem alterações (`already_present`); se um deles tiver mudado, todos são copiados de novo com outro número. `DIR` não pode ser, conter nem estar dentro do escopo, da biblioteca ou de qualquer pasta que o Facet tenha escaneado (saída 1, verificado também em uma simulação). Os arquivos precisam estar dentro da lista de permissão de diretórios de varredura (`users.*.directories` / `viewer.scan_directories`); se todas as fotos forem ignoradas por causa disso, o comando sai com 3.
- **Usuários.** Em uma instalação multiusuário `--user` é obrigatório (saída 1 sem ele, ou com um usuário desconhecido). Em uma instalação de usuário único `--user` é ignorado com um aviso, e o comando vê todas as fotos mesmo com uma senha de visualizador definida. `--apply` toma o bloqueio da biblioteca; uma simulação não.
- **Erros de uso (saída 2).** `--apply`, `--copy-keepers` ou qualquer `--cull-*` sem `--auto-cull`; `--dry-run`, `--resume`, `--retry-failed` ou `--watch` com `--auto-cull`; `--auto-cull PATH` com pastas posicionais; rigor fora de 0–100; `--cull-min-keep` abaixo de 1. `--apply` deve ser digitado por inteiro (ele não abrevia mais `--apply-recommendations`).
- **Códigos de saída.** `0` sucesso (inclusive uma simulação ou zero grupos); `1` falha de pré-condição, configuração ou banco de dados; `2` erro de uso; `75` o bloqueio da biblioteca está com outro trabalho; `3` a triagem funcionou mas a cópia teve erros ou não copiou nada (uma simulação em que toda foto mantida seria ignorada também sai com `3`).
- O **retreinamento** não roda dentro da CLI. O contador de comparações persiste, e o retreinamento roda na próxima ação do visualizador ou comando `--train-*`. A primeira execução pode criar `.facet_secret`.

## Common Workflows

### Configuração Inicial
```bash
python facet.py /path/to/photos     # Pontua todas as fotos (multi-passo automático)
python facet.py --cluster-faces-incremental # Agrupa os rostos
python database.py --migrate-tags    # Habilita consultas de tags rápidas
python viewer.py                    # Veja os resultados
```

### Após Mudanças de Configuração
```bash
python facet.py --recompute-average                # Atualiza todas as pontuações com os novos pesos
python facet.py --recompute-category portrait      # Atualiza só uma categoria (mais rápido)
```

### Configuração do Reconhecimento Facial
```bash
python facet.py /path               # Extrai os rostos durante o escaneamento
python facet.py --cluster-faces-incremental     # Agrupa em pessoas
python facet.py --suggest-person-merges         # Encontra duplicatas
# Use /persons no visualizador para mesclar/renomear
```

### Triar uma sessão pelo terminal
```bash
python facet.py --auto-cull /photos/wedding                     # Pré-visualiza o plano, nada é gravado
python facet.py --auto-cull /photos/wedding --apply \
    --copy-keepers ~/wedding-keepers                             # Rejeita e depois copia os sobreviventes
python facet.py /photos/new-shoot --auto-cull --apply --cull-min-score 5   # Escaneia e depois tria
```

### Configuração Multiusuário
```bash
# Adicione usuários (pede a senha)
python database.py --add-user alice --role superadmin --display-name "Alice"
python database.py --add-user bob --role user --display-name "Bob"
# Edite scoring_config.json para definir directories e shared_directories
# Migre as avaliações existentes para um usuário
python database.py --migrate-user-preferences --user alice
```

### Trocar o Modelo de Marcação
```bash
# Edite scoring_config.json: "tagging": {"model": "clip"}
python facet.py --recompute-tags     # Remarca com o novo modelo
```

### Trocar o Perfil de VRAM
```bash
# Edite scoring_config.json: "vram_profile": "auto"
# Ou use um específico: "vram_profile": "8gb"
python facet.py --compute-recommendations  # Verifica as distribuições
python facet.py --recompute-average        # Aplica os novos pesos
```

## Religar fotos movidas

Depois de mover arquivos por conta própria, `python database.py --relink-photos` pré-visualiza os mapeamentos de caminho antigo → novo e mantém os dados do banco de dados de cada foto. A prévia é o padrão.

- **Aplicar** exige o ID do plano salvo e `--acknowledge-unverified-identity`, porque o Facet não pode provar que o novo arquivo é o original. Pare visualizadores e escaneadores e revise o plano antes.
- **Recusados:** caminhos fora das suas raízes configuradas ou da visibilidade do usuário, cópias, nomes ambíguos, planos desatualizados e mapeamentos de caminho.
- Os **acompanhantes** devem ser listados explicitamente; os tipos incluem `sidecar_facet` para `photo.ext.facet.xmp`. Os retângulos manuais precisam de revisão no editor. O estado do Immich não muda.
- Os **planos** são salvos de forma privada (0600 em POSIX).
- **Montagens:** uma pasta legível não prova que um volume está montado, então `source_mount_status` permanece `not_verified`. Confirme que o original foi movido, e não que está offline.
- **Códigos de saída:** 75 significa que outro trabalho detém o bloqueio da biblioteca; 1 significa que o bloqueio é inutilizável. A prévia não toma bloqueio.

Veja [Relink a missing photo](RELINK.md) para o contrato completo e exemplos.
