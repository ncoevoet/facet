# Reconhecimento facial

> 🌐 [English](../FACE_RECOGNITION.md) · [Français](../fr/FACE_RECOGNITION.md) · [Deutsch](../de/FACE_RECOGNITION.md) · [Italiano](../it/FACE_RECOGNITION.md) · [Español](../es/FACE_RECOGNITION.md) · **Português** · [简体中文](../zh/FACE_RECOGNITION.md)

O Facet usa o InsightFace para detecção de rostos e o HDBSCAN para agrupar rostos em pessoas.

## Visão geral

1. **Detecção** - O modelo buffalo_l do InsightFace detecta rostos e extrai embeddings de 512 dimensões
2. **Agrupamento** - O HDBSCAN agrupa embeddings semelhantes em clusters de pessoas
3. **Gerenciamento** - Visualizador web para mesclar, renomear e organizar pessoas

## Fluxo de trabalho completo

### Passo 1: Extrair rostos

Durante a varredura das fotos, os rostos são extraídos automaticamente:

```bash
python facet.py /path/to/photos
```

Para fotos existentes sem rostos:

```bash
python facet.py --extract-faces-gpu-incremental  # New photos only
python facet.py --extract-faces-gpu-force        # Todas as fotos (substitui os rostos foto a foto)
```

### Passo 2: Agrupar rostos

Agrupe rostos semelhantes em pessoas:

```bash
python facet.py --cluster-faces-incremental  # Preserves existing persons
```

**Modos de agrupamento:**

| Comando | Comportamento |
|---------|----------|
| `--cluster-faces-incremental` | Preserva as pessoas existentes, reagrupa todos os rostos e associa os grupos a elas |
| `--cluster-faces-incremental-named` | Preserva apenas pessoas nomeadas e as que têm um rosto adicionado manualmente |
| `--cluster-faces-force` | Exclui todas as pessoas, exceto as que têm um rosto adicionado manualmente, e reagrupa do zero |

### Passo 3: Revisar e mesclar

Encontre clusters de pessoas duplicados:

```bash
python facet.py --suggest-person-merges
python facet.py --suggest-person-merges --merge-threshold 0.7  # Stricter
```

Isso abre a página de sugestões de mesclagem no navegador.

### Passo 4: Gerenciar no visualizador

O trabalho restante acontece no visualizador web, seguindo o pipeline **Extrair → Agrupar → Mesclar → Gerenciar**:

- **Mescle** clusters duplicados na página Sugestões de mesclagem.
- **Gerencie** pessoas (mesclar, mesclagem em lote, dividir, ocultar, renomear, excluir) na página Gerenciar pessoas.

Consulte [Integração com o visualizador](#integração-com-o-visualizador) para a referência completa da interface.

## Configuração

### Detecção de rostos

```json
{
  "face_detection": {
    "min_confidence_percent": 65,
    "min_face_size": 20,
    "blink_ear_threshold": 0.28
  }
}
```

| Configuração | Padrão | Descrição |
|---------|---------|-------------|
| `min_confidence_percent` | `65` | Confiança mínima de detecção |
| `min_face_size` | `20` | Tamanho mínimo do rosto em pixels (apenas InsightFace, veja a nota) |
| `blink_ear_threshold` | `0.28` | Eye Aspect Ratio para detecção de piscadas |

No modo comercial, o detector YuNet usa valores fixos (confiança 0,7, 30 px) e ignora `min_confidence_percent` e `min_face_size`.

**Rostos que preenchem o quadro.** A busca normal não encontra um rosto mais longo que cerca de dois terços do lado maior da foto. Quando ela deixa uma foto sem rosto, o Facet busca mais uma vez em uma cópia pequena da foto, com os mesmos limites, também no modo comercial. Uma foto que já tem um rosto mantém o resultado da primeira busca. Novas varreduras fazem isso sozinhas. Para fotos varridas com a versão 1.34.0 ou anterior, primeiro faça a varredura normal da pasta: de uma foto nunca varrida, o primeiro comando abaixo salva apenas os rostos, e as varreduras seguintes a ignoram. Depois execute:

```bash
python facet.py /path/to/photos --pass faces --force
python facet.py --recompute-average
python facet.py --cluster-faces-incremental
```

O primeiro comando lê de novo todas as fotos da pasta e busca rostos em todas; um rosto encontrado de novo mantém seu nome. Ele também atualiza o sinalizador de silhueta. O segundo atualiza as categorias e as pontuações, o terceiro agrupa os novos rostos. `--extract-faces-gpu-incremental` também encontra esses rostos, mas não muda o número de rostos da foto, nem sua categoria ou pontuação.

### Agrupamento de rostos

```json
{
  "face_clustering": {
    "enabled": true,
    "min_faces_per_person": 2,
    "min_samples": 2,
    "clustering_algorithm": "best",
    "leaf_size": 40,
    "use_gpu": "auto",
    "thresholds_by_model": {
      "arcface_buffalo_l": { "auto_merge_distance_percent": 15, "merge_threshold": 0.6 },
      "sface": { "auto_merge_distance_percent": 27.5, "merge_threshold": 0.65 }
    }
  }
}
```

| Configuração | Padrão | Descrição |
|---------|---------|-------------|
| `min_faces_per_person` | `2` | Número mínimo de fotos para criar uma pessoa |
| `min_samples` | `2` | Parâmetro min_samples do HDBSCAN |
| `thresholds_by_model` | ver JSON | Por modelo: `auto_merge_distance_percent` e `merge_threshold` (ArcFace `15` / `0.6`, SFace `27.5` / `0.65`) |
| `use_gpu` | `"auto"` | Modo de GPU: `auto`, `always`, `never` |

### Processamento de rostos

```json
{
  "face_processing": {
    "crop_padding": 0.3,
    "use_db_thumbnails": true,
    "face_thumbnail_size": 640,
    "face_thumbnail_quality": 80,
    "extract_workers": 2,
    "extract_batch_size": 16,
    "refill_workers": 4,
    "refill_batch_size": 100
  }
}
```

## Algoritmos de agrupamento

`clustering_algorithm` define como a CPU agrupa os rostos. Mantenha o padrão, `best`:

| Algoritmo | Pessoas | Como funciona |
|---|---|---|
| `best` | Exatas | Compara muitos rostos de uma vez, em todos os núcleos da CPU |
| `prims_kdtree`, `prims_balltree` | As mesmas de `best` | Um par de rostos por vez, em um só núcleo: muito mais lento |
| `boruvka_balltree`, `boruvka_kdtree` | Podem diferir de `best` | Uma busca aproximada |

**Quanto tempo leva:** em um processador de desktop de 6 núcleos (Ryzen 5 7600X), `best` agrupou os 145.791 rostos de uma biblioteca real em cerca de 8 minutos e 20 mil deles em cerca de 15 segundos. O dobro de rostos leva até quatro vezes mais tempo. `prims_kdtree` levou cerca de 3,5 minutos para os mesmos 20 mil e precisaria de horas para 145.791. Se `best` falhar, por exemplo por falta de memória, um aviso é registrado e o método mais lento de `prims_kdtree` assume.

## Agrupamento em GPU (cuML)

O Facet agrupa rostos no processador, também em suas imagens Docker, que não contêm o cuML. Se você mesmo instalar o RAPIDS cuML (GPU NVIDIA, conda), o Facet o usa nesta etapa. Não foi medido se ele é mais rápido do que o processador.

### Instalação

```bash
# Conda
conda install -c rapidsai -c conda-forge -c nvidia cuml cuda-version=12.0

# Pip
pip install --extra-index-url https://pypi.nvidia.com/ "cuml-cu12"
```

### Configuração

```json
{
  "face_clustering": {
    "use_gpu": "auto"
  }
}
```

| Modo | Comportamento |
|------|----------|
| `"auto"` | Usa GPU se o cuML estiver disponível, com fallback para CPU |
| `"always"` | Tenta a GPU; avisa e faz fallback se indisponível |
| `"never"` | Sempre usa CPU |

**Nota:** O cuML usa sua própria implementação do HDBSCAN. Os parâmetros `algorithm` e `leaf_size` aplicam-se somente ao agrupamento em CPU.

### GPU e CPU não produzem os mesmos grupos

Com os mesmos rostos e parâmetros, o cuML gera grupos ligeiramente mais numerosos e menores do que o agrupamento em CPU (cerca de 1,1 a 1,2× mais). Quem fica agrupado com quem continua praticamente igual, mas a *contagem* de grupos difere entre uma execução em GPU e outra em CPU. Por isso, a primeira execução no processador muda alguns dos grupos que o cuML formou. Para manter as pessoas que já existem, use `--cluster-faces-incremental`; `--cluster-faces-incremental-named` exclui as que não têm nome e `--cluster-faces-force` exclui todas. Os dois mantêm uma pessoa que tenha um rosto adicionado manualmente.

**O cuML também não é determinístico.** Duas execuções em GPU sobre os mesmos rostos dão contagens de grupos quase idênticas, mas rótulos diferentes.

- **Os identificadores de pessoa não são reproduzíveis entre execuções.** Dê nome às pessoas que lhe interessam; as pessoas nomeadas permanecem estáveis.
- **Não compare dois agrupamentos por rótulo.** Compare a pertença dos rostos.

O agrupamento em CPU com um `algorithm` fixo é determinístico para a mesma entrada.

### Reagrupamento e pessoas já nomeadas

`--cluster-faces-incremental` preserva os registros de pessoas existentes, exceto um sem nome que fique sem rostos; `--cluster-faces-incremental-named` preserva apenas os que têm nome; `--cluster-faces-force` não preserva nenhum. Todos os modos preservam uma pessoa que tenha um rosto adicionado manualmente. Os três recalculam a pessoa de cada rosto, exceto os adicionados manualmente.

- **Nada de novo, nada a fazer.** `--cluster-faces-incremental` e `--cluster-faces-incremental-named` terminam imediatamente se a última execução completa usou o mesmo comando e, desde então, nenhum rosto, pessoa, correção ou configuração de agrupamento mudou. Nesse caso, criam apenas as imagens de pessoas que ainda faltam. `--cluster-faces-force` sempre agrupa todos os rostos de novo.
- **Interrupções são seguras.** As alterações são gravadas em uma única etapa no final; uma execução interrompida antes disso não altera nada.
- **Edições no visualizador durante uma execução.** Um rosto que você reatribui enquanto a execução grava seus resultados (os últimos segundos) mantém a sua escolha, e a execução registra quantos ignorou. Um salvamento enviado nesse momento espera pela execução; um que espere mais de 5 s é recusado com «library busy» e precisa ser repetido. Uma edição feita antes, enquanto os rostos ainda são agrupados, é sobrescrita.

Um grupo reconstruído é devolvido a uma pessoa existente quando:

1. o seu embedding médio está dentro de `merge_threshold` (0,6 de cosseno por padrão para ArcFace, 0,65 para SFace) do centroide armazenado dessa pessoa, **ou**
2. pelo menos metade dos seus rostos pertencia a essa pessoa antes da execução.

A regra 2 importa para pessoas fotografadas ao longo de muitos anos: seus rostos se dividem em subgrupos compactos que ficam longe do centroide médio único. Sem ela, a maioria dos rostos de pessoas nomeadas não voltaria a elas.

Como a regra 2 segue a atribuição anterior, um erro antigo é arrastado adiante. Use `--cluster-faces-force` para recomeçar do zero. Quando os rostos de um grupo se dividem igualmente entre duas pessoas, vence a pessoa que possui o rosto já atribuído de menor número do grupo.

## Detecção de piscadas

Usa o Eye Aspect Ratio (EAR) a partir dos 106 pontos de referência (landmarks) do InsightFace.

### Como funciona

O EAR mede a razão entre a altura e a largura do olho. Quando os olhos se fecham, o EAR cai abaixo do limiar.

### Configuração

```json
{
  "face_detection": {
    "blink_ear_threshold": 0.28
  }
}
```

Limiar mais baixo = detecção mais rigorosa (mais fotos sinalizadas como piscadas).

### Recalcular após mudança de limiar

```bash
python facet.py --recompute-blinks
```

Processa apenas fotos com rostos, sem necessidade de GPU.

## Qualidade facial OFIQ opcional (modo comercial)

No modo comercial o modelo restrito de qualidade facial não está disponível. Como substituto opcional, instale o `python-ofiq` (bindings da UNICEF sobre o OFIQ do BSI, ISO/IEC 29794-5; MIT):

```bash
pip install python-ofiq
```

- Só há wheels para Linux x86-64 e macOS arm64 (no Windows, use WSL2 ou Docker). Funciona com numpy 2 e OpenCV 4.8+.
- No primeiro uso, o Facet baixa os modelos OFIQ (cerca de 400 MB, MIT/Apache-2.0, SHA-256 fixado) para `pretrained_models/ofiq/`.
- A pontuação do OFIQ (0-100) é dividida por 10 e guardada em `face_quality_iqa`. O valor de uma foto é 0,7 x o seu pior rosto + 0,3 x a média.
- Sem `python-ofiq`, a coluna fica NULL e o seu peso é distribuído entre as outras métricas.

## Sinais de expressão por rosto (olhos abertos + sorriso)

Cada rosto armazena duas pontuações 0-10, usadas pelo painel de rostos da seleção e pelas pontuações em nível de foto: `eyes_open_score` (10 = totalmente aberto, 0 = totalmente fechado) e `smile_score` (5 = neutro, 10 = sorriso amplo, 0 = carranca).

A pontuação de olhos abertos de uma foto é a mais baixa dos seus rostos principais, os que têm pelo menos 80% da altura do rosto mais alto. Uma varredura a armazena, e a escolha da melhor foto de uma rajada a utiliza. Para fotos analisadas antes, execute `python facet.py --recompute-eyes-expression` e depois `python facet.py --recompute-burst`. Se você já executou a detecção de duplicatas, execute também de novo `python facet.py --detect-duplicates`, que escolhe a melhor foto da mesma forma entre as cópias em resolução total. Se foram analisadas sem o MediaPipe, execute primeiro `python facet.py --recompute-face-signals --force`: ele recalcula as pontuações de cada rosto a partir dos pontos de referência armazenados e também substitui as do MediaPipe.

Dois mecanismos as produzem na mesma escala:

1. **Geometria (sempre disponível).** Calculada a partir dos 106 pontos de referência
   do InsightFace armazenados: Eye Aspect Ratio para os olhos, elevação dos cantos da boca para o sorriso.
   `--recompute-face-signals` pode preenchê-las sem GPU e sem ler imagens.
2. **Blendshapes do MediaPipe (opcional).** Durante a varredura e a extração de rostos, cada
   recorte de rosto passa pelo MediaPipe Face Landmarker, cujos blendshapes
   (`eyeBlink*`, `mouthSmile*`, `mouthFrown*`) mapeiam para as mesmas escalas. Ele lê
   melhor olhos fechados, sorrisos sutis e cabeças viradas, então o seu valor **substitui**
   o geométrico. Se o MediaPipe ou o seu modelo estiverem ausentes, ou o recorte for pequeno
   demais, o valor geométrico é mantido. O log da varredura avisa uma vez: uma linha de informação quando o MediaPipe
   não está instalado, um aviso quando está instalado mas falha ao carregar.

### Instalando o MediaPipe

O MediaPipe é opcional, e o app para macOS não o inclui.

O Facet fixa a versão 0.10.33 porque as wheels mais novas (Windows, macOS e Linux) enviam estatísticas de uso ao Google e não há como impedir ([issue 6291 do MediaPipe](https://github.com/google-ai-edge/mediapipe/issues/6291)); portanto, não o atualize.

**Docker.** Toda imagem x86_64 publicada depois da v1.33.1 traz o MediaPipe 0.10.33 com as bibliotecas GLES/EGL de que ele precisa. Não há nada a instalar.

**Instalação nativa.** Instale-o **sem** o `opencv-contrib-python` empacotado,
que entraria em conflito com o `opencv-python` do Facet (ambos fornecem `cv2`):

```bash
pip install mediapipe==0.10.33 --no-deps
pip install absl-py flatbuffers matplotlib
```

Nunca execute um simples `pip install mediapipe`.

Onde a 0.10.33 não tem wheel (Windows ou Linux em ARM, Macs Intel), execute em vez disso `pip uninstall mediapipe` e não instale o matplotlib para ele.

No Linux, o MediaPipe também precisa das bibliotecas de sistema GLES e EGL. No Debian ou Ubuntu:

```bash
sudo apt-get install libgles2 libegl1
```

Sem elas a importação funciona, mas o face landmarker falha com `libGLESv2.so.2: cannot open shared object file`, e o Facet recorre à geometria.

**Verifique.** Execute `python facet.py --doctor` (Docker: `docker compose exec -u facet facet python facet.py --doctor`) e leia a linha `MediaPipe runtime`:

- `[OK]`: o face landmarker carrega. Se o pacote de modelo ainda não foi baixado, a linha diz que a biblioteca nativa carrega e que o pacote vem na primeira passagem de rostos.
- `[!!]`: o MediaPipe está instalado mas não consegue rodar, ou é mais novo que a versão fixada 0.10.33 e por isso não se sabe se está livre do envio de estatísticas de uso. A linha diz qual é o caso e dá a correção.
- info: o MediaPipe não está instalado, ou `face_detection.blendshapes.enabled` é `false` (uma versão mais nova recebe `[!!]` mesmo assim).

A linha `MediaPipe face_landmarker` ao lado das licenças dos modelos só verifica a licença. Ela não carrega nada.

### Pacote de modelo

O pacote `face_landmarker.task` (~3,6 MiB, Apache-2.0) é baixado no primeiro uso
para `pretrained_models/face_landmarker.task`. Offline, baixe-o de
`https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task`
e coloque-o nesse caminho. Se o download falhar, o Facet avisa uma única vez e usa a geometria.

### Configuração

```json
{
  "face_detection": {
    "blendshapes": {
      "enabled": true,
      "min_crop_size": 192,
      "blink_pose_gate_deg": null
    }
  }
}
```

- `enabled` (padrão `true`): usa blendshapes quando o MediaPipe e o modelo estiverem
  disponíveis. Defina como `false` para forçar apenas geometria.
- `min_crop_size` (padrão `192`): rostos cujo recorte com margem seja menor que este valor
  (px, lado mais curto) usam a geometria em vez de um recorte ampliado.
- `blink_pose_gate_deg` (padrão `null` = desativado): apenas o analisador MediaPipe do modo comercial. Um rosto virado em mais do que este número de graus (|yaw| ou |pitch|) não recebe veredito de piscada nem pontuação de olhos abertos / sorriso, pois uma cabeça virada parece ter os olhos fechados. Os testes não encontraram nenhum limite entre 20° e 45° que ajudasse, então ele vem desativado; defina-o apenas se a sua biblioteca tiver muitos rostos bastante virados. Deve ser um número positivo. Aplica-se a fotos recém-escaneadas; os valores `is_blink` existentes só mudam ao reescanear.

### Recálculo

`--recompute-face-signals` usa apenas os pontos de referência armazenados: é **somente geometria**
e não executa o MediaPipe. Para atualizar as pontuações do MediaPipe, reextraia os rostos com
`--extract-faces-gpu-force`. Ambos mudam apenas os rostos: execute depois
`--recompute-eyes-expression` para a pontuação de olhos abertos das próprias fotos.

## Miniaturas de rostos

As miniaturas são armazenadas no banco de dados para exibição rápida.

### Armazenamento

- Geradas durante a varredura a partir de imagens em resolução total
- Armazenadas na coluna `faces.face_thumbnail` como BLOBs JPEG (cerca de 5 a 10 KB cada)
- Usadas pelo agrupamento e pelo visualizador em vez de serem regeradas

### Regeneração

```bash
# Generate missing thumbnails
python facet.py --refill-face-thumbnails-incremental

# Regenerate ALL thumbnails
python facet.py --refill-face-thumbnails-force
```

Ambos os comandos usam processamento paralelo para maior velocidade. A extração de rostos e a regeneração de miniaturas guardam os resultados em lotes. Um erro de escrita na base de dados interrompe a tarefa e reverte o lote que falhou, enquanto os lotes já confirmados permanecem na biblioteca. Para retomar, execute novamente o mesmo comando numa extração, ou `--refill-face-thumbnails-incremental` para as miniaturas que faltam. `--refill-face-thumbnails-force` recomeça do início; um rosto cuja foto não pode ser lida mantém a miniatura atual. Um arquivo RAW claramente menor do que na varredura, por exemplo uma cópia interrompida, conta como ilegível.

`--extract-faces-gpu-force` substitui os rostos de uma foto, numa única transação, somente depois de a sua nova detecção ter êxito, também quando não encontra nenhum rosto. Por isso, uma execução parada deixa cada foto com os rostos antigos ou com os novos; executá-lo de novo recomeça na primeira foto. Uma foto que não pode ser lida ou analisada (unidade desconectada, arquivo danificado, um RAW cortado como acima, uma decodificação totalmente preta) mantém os seus rostos e é contada e nomeada no fim da execução. As fotos que o Facet enviou para o lixo ou moveu, ou que estão marcadas como ausentes, ficam de fora e mantêm os seus rostos.

## Esquema do banco de dados

### Tabela faces

| Coluna | Tipo | Descrição |
|--------|------|-------------|
| `id` | INTEGER | Chave primária |
| `photo_path` | TEXT | Chave estrangeira para photos |
| `face_index` | INTEGER | Índice dentro da foto |
| `embedding` | BLOB | Embedding de rosto de 512 dimensões |
| `bbox_x1`, `bbox_y1`, `bbox_x2`, `bbox_y2` | INTEGER | Cantos da caixa delimitadora |
| `confidence` | REAL | Confiança de detecção |
| `person_id` | INTEGER | Chave estrangeira para persons |
| `face_thumbnail` | BLOB | Miniatura JPEG |
| `landmark_2d_106` | BLOB | 106 pontos de referência (detecção de piscadas) |
| `embedding_model` | TEXT | Tag do modelo de reconhecimento (padrão `arcface_buffalo_l`) |

### Tabela persons

| Coluna | Tipo | Descrição |
|--------|------|-------------|
| `id` | INTEGER | Chave primária |
| `name` | TEXT | Nome da pessoa (NULL = agrupada automaticamente) |
| `representative_face_id` | INTEGER | Melhor rosto para o avatar |
| `face_count` | INTEGER | Número de rostos |
| `centroid` | BLOB | Embedding do centroide do cluster |
| `auto_clustered` | INTEGER | 1 se gerada automaticamente |
| `face_thumbnail` | BLOB | Miniatura do avatar da pessoa |
| `is_hidden` | INTEGER | 1 = excluída de filtros/sugestões |

## Modos incremental e forçado

### Agrupamento incremental

- Mantém as pessoas existentes, exceto uma sem nome que fique sem rostos
- Agrupa de novo todos os rostos, exceto os adicionados manualmente
- Associa novos clusters a pessoas existentes via similaridade de centroide
- Atualiza os centroides após a mesclagem

**Use quando:** Adicionar novas fotos a uma coleção existente

### Agrupamento forçado

- Exclui todas as pessoas, inclusive as nomeadas, exceto as que têm um rosto adicionado manualmente
- Reagrupa por completo do zero

**Use quando:** Começar do zero ou em grandes mudanças de algoritmo

### Agrupamento incremental-nomeado

- Mantém apenas as pessoas com nome ou com um rosto adicionado manualmente
- Exclui as demais pessoas
- Agrupa de novo todos os rostos, exceto os adicionados manualmente

**Use quando:** Manter nomes curados enquanto atualiza os clusters detectados automaticamente

## Integração com o visualizador

### Filtro por pessoa

- O menu suspenso mostra as pessoas com miniaturas de rostos
- Filtre a galeria por pessoa

### Galeria de pessoa

- Clique em uma pessoa no menu suspenso para ver todas as suas fotos
- Clicar em uma pessoa aplica um filtro `person_id` à galeria (não há rota dedicada por pessoa)

### Página Gerenciar pessoas

Acesse pelo botão no cabeçalho ou por `/persons`:

- **Visualização em grade** - Todas as pessoas reconhecidas
- **Mesclar** - Selecione a origem, clique no destino, confirme
- **Mesclagem em lote** - Selecione várias pessoas e mescle em um único destino
- **Dividir** - Mova os rostos selecionados para uma nova pessoa
- **Ocultar** - Exclua um cluster da lista, dos filtros e das sugestões de mesclagem
- **Excluir** - Remova o cluster de pessoa
- **Renomear** - Clique no nome para editar diretamente

### Criar uma pessoa

Você pode nomear um rosto que o agrupador não capturou diretamente pela galeria:

1. Em um cartão de foto, abra as ações de pessoa e escolha um rosto não atribuído.
2. No seletor de pessoa, escolha **Criar nova pessoa** e digite um nome.
3. O rosto é vinculado à nova pessoa (`auto_clustered = 0`).

Um rosto que já pertence a outra pessoa é movido, e uma pessoa que fica sem
rostos é excluída. No modo multiusuário, você só pode vincular rostos de fotos dos seus
próprios diretórios ou dos compartilhados. API: `POST /api/persons` (veja [API.md](../API.md)).

### Precisa de nome

A página Gerenciar pessoas lista os clusters grandes sem nome em uma aba
**Precisa de nome**, cada um com um campo de nome. Um cluster aparece ali quando tem pelo menos
`viewer.persons.needs_naming_min_faces` rostos (padrão `5`).

Sem nome significa sem nome ou com um nome em branco, venha o cluster do agrupamento ou de uma divisão; pessoas ocultas (ignoradas) ficam de fora. A aba aparece só no modo de edição, ao lado de **Com nome**, que lista só as pessoas com nome, de modo que cada pessoa aparece uma vez; a página abre em **Com nome**.

### Página Sugestões de mesclagem

Acesse por `/merge-suggestions` ou pelo botão "Sugestões de mesclagem" na página Gerenciar pessoas:

- Mostra pares de pessoas cujos rostos se parecem
- **Controle deslizante de limiar** — corte de similaridade (mais baixo = mais sugestões)
- **Mesclagem com um clique** — mescle um par sugerido
- **Mesclagem em lote** — mescle várias sugestões de uma vez. A pessoa com nome é mantida em vez da sem nome; caso contrário, a que tem mais rostos. Depois de uma mesclagem individual, os outros pares mostram a pessoa mantida. A mesclagem em lote ignora um par com uma pessoa que já não existe e mostra quantos foram ignorados

### Cartões de foto

- Pequenas miniaturas de rostos (avatares) exibidas para pessoas reconhecidas
- Configurável via `viewer.face_thumbnails.output_size_px`

## Marcador de espaço de embedding (segurança do modelo de reconhecimento)

Cada rosto armazena em `embedding_model` o modelo de reconhecimento que o produziu (padrão `arcface_buffalo_l`, o modelo InsightFace `buffalo_l` / ArcFace `w600k_r50`). Embeddings de modelos diferentes não podem ser comparados, então o agrupamento usa apenas os rostos do modelo **ativo**. Uma tag `NULL` conta como ArcFace. Se houver rostos de outro modelo, o Facet os exclui e registra um aviso.

### Trocando o modelo de reconhecimento (por exemplo, AdaFace) — plano adiado

O AdaFace (melhor agrupamento de rostos borrados ou espontâneos) **ainda não está implementado**. Adotá-lo exigiria uma reextração e um reagrupamento completos (`--extract-faces-gpu-force` e depois `--cluster-faces-force`), porque os embeddings do ArcFace e do AdaFace não são comparáveis.

### Bibliotecas mistas, reextração e valores desconhecidos

- **Bibliotecas mistas.** Uma biblioteca pode conter rostos ArcFace (512-d) e SFace (128-d) ao mesmo tempo. O agrupamento, as sugestões de mesclagem, a busca de pessoa semelhante e os centroides usam cada um apenas um modelo por vez (`persons.centroid_model` registra qual).
  - Os modos incremental e «só pessoas nomeadas» não tocam nos rostos nem nas pessoas do outro modelo.
  - `--cluster-faces-force` limpa todas as atribuições de rosto e apaga todas as pessoas, inclusive as nomeadas, seja qual for o modelo. Só ficam os rostos adicionados manualmente e as pessoas deles.
  - Para passar uma biblioteca ao modelo ativo, execute `--extract-faces-gpu-force` (extrator permissivo no modo comercial; as pessoas nomeadas são preservadas) e depois `--cluster-faces-incremental`.
- **Avisos.** Uma varredura avisa quando os rostos armazenados usam um modelo diferente do ativo, e `--doctor` também o informa. No modo comercial, `--doctor` lista o que uma varredura realmente carrega (YuNet, SFace, Q-ReAlign, mais OFIQ quando `python-ofiq` está instalado). Em CUDA, uma varredura avisa uma única vez quando o InsightFace roda na CPU; veja a seção ONNX Runtime do `--doctor` e [Instalação › ONNX Runtime para detecção de faces](INSTALLATION.md#onnx-runtime-para-detecção-de-faces).
- **As pessoas nomeadas sobrevivem à reextração.** `--extract-faces-gpu-force` devolve cada rosto redetectado à pessoa nomeada cuja caixa antiga o sobrepõe (IoU >= 0,5, um para um). Rostos sem correspondência esperam a próxima execução de agrupamento. A atribuição passa na mesma transação que os rostos, portanto uma execução parada não perde nenhuma. Reescanear uma foto preserva as suas pessoas nomeadas da mesma forma. Se a imagem de uma foto foi editada ou substituída (o arquivo tem outro tamanho que o armazenado e mostra outra coisa), ambas comparam os próprios rostos em vez da posição deles, e um rosto sem correspondência clara espera a próxima execução de agrupamento. As sugestões que você recusou em **Rever correspondências** (**Não é** *nome*) e a foto que você escolheu para uma pessoa passam para o novo rosto pelas mesmas regras; sem correspondência, são descartadas. Após uma troca do modelo de rostos, um grupo sem nome não mantém a sua foto, mesmo que o seu rosto seja encontrado de novo.
- **Desconhecido não é zero.** Sem o MediaPipe, o analisador permissivo não consegue medir olhos, sorriso nem piscadas, então eles são guardados como NULL; os filtros e as penalidades de piscada tratam NULL como «não é uma piscada». Se a passagem de rostos de uma foto falhar, `face_count`, `face_ratio` e `is_group_portrait` ficam NULL e os rostos armazenados são mantidos, sem a posição deles na imagem se ela foi editada ou substituída; ela é pontuada como sem rosto até ser reescaneada.

## Solução de problemas

| Problema | Solução |
|-------|----------|
| O agrupamento leva horas | Defina `clustering_algorithm` como `best` (o padrão) |
| Clusters pequenos demais em excesso | Aumente `min_faces_per_person` |
| Rostos não se agrupam | Diminua `merge_threshold` |
| O agrupamento em GPU falha | Verifique a instalação do cuML; use `"never"` para forçar a CPU |
| Miniaturas ausentes | Execute `--refill-face-thumbnails-incremental` |
| Detecção de piscada incorreta | Ajuste `blink_ear_threshold` e execute `--recompute-blinks` |
| Aviso "Excluded N faces from non-active embedding space" | Uma mudança de modelo de reconhecimento deixou embeddings misturados — execute `--extract-faces-gpu-force` e depois `--cluster-faces-incremental` |
