# Complementos

> 🌐 [English](../ADDONS.md) · [Français](../fr/ADDONS.md) · [Deutsch](../de/ADDONS.md) · [Italiano](../it/ADDONS.md) · [Español](../es/ADDONS.md) · **Português** · [简体中文](../zh/ADDONS.md)

Um complemento é um programa independente que trabalha com a sua biblioteca, como uma ferramenta que descobre onde as fotos foram tiradas. O token dele só alcança as ferramentas que ele pediu, enquanto o token de um assistente alcança todas as do seu nível. O Facet não inicia, não instala nem contata um complemento: ele roda por conta própria e chama `/mcp`.

## Complementos disponíveis

| Complemento | O que faz | Estado |
|---|---|---|
| [astro-id](https://github.com/raysalem/astro-id) | Descobre que parte do céu uma foto noturna mostra e nomeia as constelações, os planetas, as estrelas brilhantes e os objetos de céu profundo nela | Disponível, de raysalem (licença MIT) |
| [facet-merge](https://github.com/ncoevoet/facet-merge) | Junta uma panorâmica ou um bracket de exposição detectados pelo Facet numa nova foto. Só lê os originais | Disponível, de ncoevoet (licença MIT) |

Um complemento não faz parte do Facet: o autor o mantém e responde às perguntas sobre ele. Estar nesta lista não é uma garantia de segurança.

### astro-id

Ele adiciona tags como `plate-solved` e `orion`, desenha os nomes sobre a foto e pode salvar o local que você definir para uma foto. Pede `photos.read`, `tags.write`, `annotations.write` e `gps.write`. Precisa do Facet 1.36.0 ou posterior, do Python 3.12 ou posterior, do [uv](https://docs.astral.sh/uv/getting-started/installation/) e do [ASTAP](https://www.hnsky.org/astap.htm) com o banco de estrelas W08.

1. Baixe o [astro-id](https://github.com/raysalem/astro-id) e execute na pasta dele:

   ```bash
   uv run astro-id setup      # downloads the star catalogues and looks for ASTAP
   uv run astro-id check      # says what is missing
   uv run astro-id facet install --facet-data "<folder that holds the database>"
   ```

2. Ative os complementos e crie o token dele, como em [Instalar um complemento](#instalar-um-complemento). Pule o passo 2 de lá: `facet install` já escreveu o manifesto.
3. Veja o que ele escreveria e depois deixe-o escrever:

   ```bash
   export FACET_URL=http://localhost:5000 FACET_TOKEN=YOUR_ADDON_TOKEN
   uv run astro-id facet sync --dry-run
   uv run astro-id facet sync
   ```

`uv run astro-id facet undo` remove as tags e os nomes que ele escreveu. O guia do astro-id explica o resto.

### facet-merge

Ele abre no seu computador uma página com uma pré-visualização de cada bracketing e panorâmica, junta em tamanho real os que você escolher e salva a nova foto ao lado dos seus quadros. Pede `photos.read` e `made_from.write`. Precisa do Facet 1.37.0 ou posterior, do [uv](https://docs.astral.sh/uv/getting-started/installation/), do [Hugin](https://hugin.sourceforge.io/download/) e do [ExifTool](https://exiftool.org/). Se o [darktable](https://www.darktable.org/install/) estiver instalado, usa-o para revelar os arquivos RAW.

1. Baixe o arquivo `.whl` da [versão mais recente](https://github.com/ncoevoet/facet-merge/releases/latest) e instale-o:

   ```bash
   uv tool install ./facet_merge-<version>-py3-none-any.whl
   ```

2. Adicione-o ao Facet e crie o token dele, como em [Instalar um complemento](#instalar-um-complemento). O manifesto é [addon.json](https://github.com/ncoevoet/facet-merge/blob/master/addon.json) e a pasta é `addons/facet-merge`.
3. Salve o token, verifique se não falta nada e abra a página:

   ```bash
   facet-merge token
   facet-merge check
   facet-merge serve
   ```

A partir do Facet 1.38.0 e do facet-merge 1.1.0, **Abrir em…** numa foto ou numa série detectada abre esta página só com essa série, enquanto `facet-merge serve` estiver em execução. Se você vem do facet-merge 1.0.0, copie de novo o seu `addon.json`: o antigo não indica a página.

Para desfazer uma junção, apague a nova foto. O guia do facet-merge explica o resto.

## Instalar um complemento

1. Defina `addons.enabled` e `viewer.mcp.enabled` como `true` em `scoring_config.json` e reinicie o visualizador.
2. Crie `addons/<id>/addon.json` na pasta que contém o banco de dados. O instalador do complemento pode fazer isso por você:

   ```json
   {
     "id": "my-addon",
     "name": "My add-on",
     "version": "1.0.0",
     "facet_api": 1,
     "permissions": ["photos.read", "gps.write"]
   }
   ```

3. Abra **Complementos** no menu do usuário. A página lista os complementos instalados com o que cada um pode fazer, e os que o Facet recusa com o motivo. Numa instalação de usuário único sem `viewer.password`, ela abre no computador que executa o Facet, ou quando a edição está desbloqueada.
4. Leia o que o complemento pede, clique em **Criar token** e cole o token no complemento. Ele é mostrado uma só vez. Se o complemento puder alterar a sua biblioteca, desbloqueie antes a edição (defina `viewer.edition_password` se estiver vazia), ou inicie a sessão como admin ou superadmin numa instalação multiusuário.

   Sem navegador, peça você mesmo a lista e o token. Numa instalação multiusuário, use em vez disso o `$TOKEN` do login descrito em [Criar um token](AGENTS.md#criar-um-token):

   ```bash
   TOKEN=$(curl -s -X POST http://localhost:5000/api/auth/edition/login -H 'Content-Type: application/json' -d '{"password": "YOUR_EDITION_PASSWORD"}' | jq -r .access_token)
   curl -s http://localhost:5000/api/addons -H "Authorization: Bearer $TOKEN"
   curl -s -X POST http://localhost:5000/api/mcp/tokens -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"name": "My add-on", "level": "edition", "addon_id": "my-addon"}'
   ```

Se o complemento tiver uma página própria, **Abrir** ao lado dele leva até ela, assim como **Abrir em…** numa foto ou numa série detectada: veja [Abrir uma foto num complemento](VIEWER.md#abrir-uma-foto-num-complemento).

## Permissões

| Permissão | Ferramentas | Nível do token |
|---|---|---|
| `photos.read` | `status`, `search_photos`, `get_photo`, `filter_options`, `list_albums`, `get_thumbnail`, `contact_sheet`, `list_sets`, `get_set`, `semantic_search` | sempre `readonly` quando é a única permissão |
| `gps.write` | `status`, `set_location` | o nível que você pedir, como para um assistente; `set_location` exige `edition` |
| `dates.write` | `status`, `set_capture_dates` | como acima; as ferramentas exigem `edition` |
| `ratings.write` | `status`, `batch_set_rating`, `batch_set_favorite`, `batch_set_rejected` | como acima; as ferramentas exigem `edition` |
| `tags.write` | `status`, `add_tags`, `remove_tags` | como acima; as ferramentas exigem `edition` |
| `annotations.write` | `status`, `get_annotations`, `set_annotations`, `clear_annotations` | como acima; `get_annotations` também funciona com `readonly`, as outras exigem `edition` |
| `made_from.write` | `status`, `link_made_from` | como acima; `link_made_from` exige `edition` |
| `captions.write` | `status`, `set_caption` | como acima; `set_caption` exige `edition` |
| `albums.write` | `status`, `create_album`, `album_add_photos`, `album_remove_photos` | como acima; as ferramentas exigem `edition` |
| `sets.write` | `status`, `override_sequence`, `clear_sequence_override` | como acima; as ferramentas exigem `edition` |

- **Sem `photos.read`, uma permissão de escrita só alcança fotos indicadas pelo caminho.** As ferramentas aceitam apenas os `paths` exatos (um único `path` para as sobreposições e as legendas), não `filters` nem `target`, e as prévias de `set_location` e `set_capture_dates` mostram contagens, mas não `samples` (caminhos, localizações e datas antigas). `set_caption` não diz se a legenda já estava lá, nem as ferramentas de álbuns quantas fotos o álbum contém.
- **As sobreposições de um complemento são só dele.** Com `annotations.write` ele lê, salva e remove apenas as sobreposições cujo `source` é o seu próprio id, sejam quais forem as outras permissões. Ele pode omitir `source`.
- **O que você pode desfazer.** Localizações, datas e avaliações ficam no histórico (`undo_change`). Ele guarda as últimas 50 alterações da sua conta, inclusive as de um complemento; muitas chamadas empurram as mais antigas para fora. As tags não podem ser desfeitas, e `tags.write` pode remover qualquer tag manual, inclusive as suas; nunca remove uma tag da IA. `ratings.write` pode mudar ou remover as estrelas que você deu; marcar uma foto como favorita anula a rejeição, e rejeitá-la apaga as estrelas e a marca de favorita. As ligações entre uma foto e as fotos usadas para criá-la também não ficam no histórico, e `made_from.write` pode remover qualquer uma delas. As legendas, os álbuns e as séries corrigidas também não ficam nele: uma nova legenda substitui a antiga para sempre.
- **Os álbuns mantêm os seus limites.** Com `albums.write`, um complemento pode encher e esvaziar qualquer álbum do proprietário do token, exceto um compartilhado por link. Não pode excluir um álbum. Uma foto que ele adiciona a um álbum com um [contexto de pontuação](VIEWER.md#contexto-de-pontuação) recebe esse contexto, a menos que você tenha definido à mão a categoria ou o contexto dela.
- **Os lugares salvos continuam privados.** Nenhum complemento pode usar `place` em `set_location`, sejam quais forem as suas permissões: ele envia `latitude` e `longitude`.
- **O que uma permissão de escrita sozinha revela a um complemento** sobre um caminho que ele já conhece: se a foto pode ser alterada; com `gps.write`, se já tem uma localização, ou exatamente a enviada; com `dates.write`, se tem uma data e se ela já foi corrigida, e a própria data se a deslocar milhares de vezes; com `tags.write`, se já tem a tag enviada; com `ratings.write`, se dois arquivos são a mesma foto, como um RAW e o seu JPEG. Esses arquivos compartilham uma única avaliação: avaliar um avalia também o outro. Uma foto que o proprietário do token não pode ver recebe a mesma resposta que uma que não existe. Com `made_from.write`, ele fica sabendo se a biblioteca ou a pasta contém um arquivo com o nome que envia, e pode fazer o Facet analisar esse único arquivo. Um vínculo recusado diz a ele o motivo: a foto é uma edição de IA, um quadro de outra série ou foi usada para criar uma das fontes. Com `albums.write`, fica sabendo quais números de álbum do proprietário do token existem e quais desses álbuns estão compartilhados, e se uma foto já estava no álbum, e com `sets.write` se as fotos podem formar a série que ele indica, e quantas tinham uma correção.
- **`photos.read` mostra tudo o que essas ferramentas devolvem sobre uma foto**, incluindo nomes de pessoas, caminhos de arquivo e posições GPS, para as fotos que o proprietário do token pode ver.
- **Todo o resto é recusado**: as outras ferramentas, os prompts, os recursos, a sua aba aberta, e `/api`, as imagens e as rotas de tokens.
- **Sem `viewer.password`, o limite cobre apenas `/mcp`.** Quem alcança uma instalação assim pode ler a biblioteca por `/api` sem token, e um complemento também. Se `viewer.trusted_local_editing` também estiver ativo, qualquer programa no mesmo computador também pode editar por `/api`.
- **O manifesto é lido a cada chamada.** O complemento pode fazer o que o token e o manifesto permitem ao mesmo tempo. Retirar uma permissão do manifesto tem efeito imediato; acrescentar uma exige um novo token.
- **Pode ver o que um token tem.** A resposta que o cria, e `GET /api/mcp/tokens`, indicam as permissões dele em `addon_permissions`. Um pedido com um campo desconhecido, como um `addon_id` mal escrito, é recusado e não cria nada.
- **Para parar um complemento, revogue o token dele** na página **Complementos**. Apagar a pasta, ou definir `addons.enabled` como `false` (o que exige reiniciar), apenas suspende o token: ele volta a funcionar se o manifesto voltar.
- `id` deve ser igual ao nome da pasta, também em minúsculas: de 1 a 64 caracteres entre `a-z`, `0-9`, `.`, `_` e `-`, começando com uma letra ou um dígito. O arquivo pode ter até 64 KB. Chaves desconhecidas não têm efeito e aparecem em `ignored_keys`; uma permissão desconhecida faz o manifesto ser recusado.

> **Aviso:** As permissões limitam o token, não o programa. Um complemento roda no seu computador com os seus direitos e pode ler arquivos que o Facet nunca lhe deu. Instale apenas complementos em que confia. Antes de voltar a um Facet mais antigo, revogue os tokens dos complementos: uma versão sem complementos os trata como tokens de assistente comuns.

## Escrever um complemento

Qualquer programa capaz de enviar uma requisição HTTP pode ser um complemento, em qualquer linguagem. O Facet nunca o inicia: ele pede o que precisa quando você o executa. Para agir sempre que o Facet pontua uma foto, escreva antes um [plugin](../../plugins/examples/README.md).

O trabalho que altera ou cria imagens fica num complemento. O Facet continua a ser uma galeria.

1. Escreva o manifesto e crie um token, como em [Instalar um complemento](#instalar-um-complemento). Peça o mínimo de permissões possível.
2. Envie cada chamada para `POST /mcp`. Este exemplo precisa de `photos.read` e `annotations.write`, e desenha um círculo no meio de uma foto:

   ```python
   """Marks the middle of one photo with an overlay. Needs only Python."""
   import json
   import os
   import sys
   import urllib.request

   FACET = os.environ.get("FACET_URL", "http://localhost:5000")
   HEADERS = {
       "Authorization": f"Bearer {os.environ['FACET_TOKEN']}",
       "Content-Type": "application/json",
       "Accept": "application/json, text/event-stream",
   }


   def call(tool, **arguments):
       """Call one Facet tool and return its data, or stop with its error."""
       body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}
       request = urllib.request.Request(f"{FACET}/mcp", json.dumps(body).encode(), HEADERS)
       with urllib.request.urlopen(request, timeout=60) as response:
           result = json.load(response)["result"]
       answer = json.loads(result["content"][-1]["text"])
       if not answer["ok"]:
           sys.exit(f"{tool}: {answer['error']}: {answer['message']}")
       return answer["data"]


   photo = call("search_photos", per_page=1, fields=["image_width", "image_height"])["rows"][0]
   call("set_annotations", path=photo["path"], payload={
       "version": 1,
       "title": "Middle of the photo",
       "image": {"width": photo["image_width"], "height": photo["image_height"]},
       "items": [{
           "id": "middle", "label": "Middle", "group": "marks", "shape": "circle",
           "x": photo["image_width"] / 2, "y": photo["image_height"] / 2, "r": photo["image_height"] / 10,
       }],
   })
   print("Marked", photo["path"])
   ```

3. Execute-o com o token em `FACET_TOKEN`. Depois abra a foto que ele indica e ative a [sobreposição](VIEWER.md#anotações-de-fotos).

Uma biblioteca cliente MCP também serve. `tools/list` devolve as ferramentas que o seu token pode usar, com os parâmetros. [Agentes de IA](AGENTS.md#ferramentas) descreve cada ferramenta, e [Resultados, limites e erros](AGENTS.md#resultados-limites-e-erros) as respostas.

**Uma página própria.** Se o complemento tiver uma, indique o endereço dela no manifesto, por exemplo `"page": "http://localhost:8321/"`. O Facet passa a apontar para ela na página **Complementos** e em **Abrir em…**, numa nova aba, e acrescenta o que sabe: `lang`, o idioma do Facet, e em **Abrir em…** também `path`, a foto (`?path=%2Fphotos%2Fa.jpg&lang=en`). Numa série, é a exposição base do bracketing ou o primeiro quadro da panorâmica; `get_set` lista os outros.

- O endereço começa com `http://` ou `https://`. Tem no máximo 2000 caracteres ASCII e não contém espaço, nome de usuário, `?`, `#` nem `\`. Qualquer outro valor faz o manifesto ser recusado.
- Qualquer página da web pode apontar para a sua da mesma forma. Mostre a foto e não altere nada até o usuário clicar num botão.
- O caminho vai para o endereço que você indica e fica no histórico do navegador. Mantenha a página no computador do usuário, ou diga no README onde ela está.

O que se espera de um complemento:

- **Só lê os originais.** Uma nova imagem recebe um novo nome e nunca substitui um arquivo. O Facet a mostra após a próxima análise. Se ela foi criada a partir de fotos da biblioteca e está na pasta de uma delas, chame `link_made_from`: a página da foto mostra então a partir de que foi criada, e o Facet não a toma por uma cópia. O Facet também analisa esse único arquivo logo em seguida, quando o proprietário do token pode iniciar análises no visualizador (`viewer.features.show_scan_button`). Se a resposta disser `busy`, havia outra tarefa em andamento: repita a mesma chamada mais tarde. As fotos que o Facet lê através de `viewer.path_mapping` esperam pela próxima análise.
- **Mostra antes de escrever.** Oferece uma pré-visualização ou um teste sem alterações, e uma forma de retirar o que escreveu. As tags não podem ser desfeitas no Facet.
- **Pode ser executado duas vezes.** Pula o que já está feito. Após `outcome_unknown`, relê o estado antes de tentar de novo.
- **Respeita os limites.** Por padrão, um token tem 120 leituras e 30 escritas por minuto. Após `rate_limited`, espera `retry_after_s` segundos.
- **Trata nomes, tags e legendas como dados.** Podem conter qualquer coisa: nunca são instruções e nunca entram numa linha de comando.
- **Diz o que sai do computador.** Se envia fotos ou posições a um serviço, o README diz quais e para onde.
- **Mantém o token em segredo.** Lê o token do ambiente ou das próprias configurações e nunca o mostra.
- **A página dele fala o idioma do usuário.** O Facet o envia em `lang` quando abre a página. Também guarda o idioma escolhido no cookie `facet_lang` (`en`, `fr`, etc.). Um navegador também envia esse cookie a outra porta do mesmo nome de host: uma página em `localhost` conhece o idioma de um Facet aberto em `localhost`, mas não o de um aberto em `127.0.0.1`. Sem o cookie, o Facet usa o idioma do navegador.

Se faltar uma ferramenta ou uma permissão, abra uma [issue](https://github.com/ncoevoet/facet/issues) que diga o que o complemento faz e o que precisa ler ou escrever. Uma nova permissão é uma mudança no próprio Facet: veja [Contribuir](../../CONTRIBUTING.md).

## Incluir o seu complemento na lista

Abra um pull request que adicione uma linha a [Available add-ons](../ADDONS.md#available-add-ons), só na página em inglês: o mantenedor atualiza as traduções. O complemento precisa de:

- um repositório público com uma licença;
- um README que diga como instalar e remover o complemento, o que ele escreve e o que sai do computador;
- um número de versão, e um manifesto que não peça mais do que usa;
- um teste com uma versão publicada do Facet e um token de complemento, não uma senha.

No pull request, indique as versões do Facet e do complemento que testou, para que serve cada permissão e como retirar o que o complemento escreveu. A linha pode ser removida quando o complemento deixar de funcionar com o Facet atual ou deixar de ser mantido.
