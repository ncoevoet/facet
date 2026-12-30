# 附加组件

> 🌐 [English](../ADDONS.md) · [Français](../fr/ADDONS.md) · [Deutsch](../de/ADDONS.md) · [Italiano](../it/ADDONS.md) · [Español](../es/ADDONS.md) · [Português](../pt/ADDONS.md) · **简体中文**

附加组件是与您的图库协同工作的独立程序，例如用来找出照片拍摄地点的工具。它的令牌只能使用它所申请的工具，而助手的令牌可以使用其级别内的所有工具。Facet 不会启动、安装或联系附加组件：附加组件自行运行，并调用 `/mcp`。

## 可用的附加组件

| 附加组件 | 功能 | 状态 |
|---|---|---|
| [astro-id](https://github.com/raysalem/astro-id) | 找出夜空照片拍到的是哪片天空，并标出其中的星座、行星、亮星和深空天体 | 可用，作者 raysalem（MIT 许可证） |
| [facet-merge](https://github.com/ncoevoet/facet-merge) | 把 Facet 检测到的全景照片或包围曝光合并成一张新照片。只读取原始文件 | 可用，作者 ncoevoet（MIT 许可证） |

附加组件不属于 Facet：由其作者维护并解答相关问题。列入此清单不代表通过了安全检查。

### astro-id

它会添加 `plate-solved`、`orion` 之类的标签，把名称画在照片上，并可以保存您为照片设置的地点。它申请 `photos.read`、`tags.write`、`annotations.write` 和 `gps.write`。它需要 Facet 1.36.0 或更高版本、Python 3.12 或更高版本、[uv](https://docs.astral.sh/uv/getting-started/installation/)，以及带有 W08 星表的 [ASTAP](https://www.hnsky.org/astap.htm)。

1. 下载 [astro-id](https://github.com/raysalem/astro-id)，然后在其文件夹中运行：

   ```bash
   uv run astro-id setup      # downloads the star catalogues and looks for ASTAP
   uv run astro-id check      # says what is missing
   uv run astro-id facet install --facet-data "<folder that holds the database>"
   ```

2. 按照[安装附加组件](#安装附加组件)启用附加组件并创建它的令牌。跳过那里的第 2 步：`facet install` 已经写好了清单。
3. 先查看它会写入什么，再让它写入：

   ```bash
   export FACET_URL=http://localhost:5000 FACET_TOKEN=YOUR_ADDON_TOKEN
   uv run astro-id facet sync --dry-run
   uv run astro-id facet sync
   ```

`uv run astro-id facet undo` 会移除它写入的标签和天体名称。其余内容见 astro-id 的指南。

### facet-merge

它在您的计算机上打开一个页面，显示每组包围曝光和全景的预览，将您选择的组以完整尺寸合并，并把新照片保存在其源照片旁边。它申请 `photos.read` 和 `made_from.write`。它需要 Facet 1.37.0 或更高版本、[uv](https://docs.astral.sh/uv/getting-started/installation/)、[Hugin](https://hugin.sourceforge.io/download/) 和 [ExifTool](https://exiftool.org/)。如果安装了 [darktable](https://www.darktable.org/install/)，则用它冲洗 RAW 文件。

1. 下载[最新版本](https://github.com/ncoevoet/facet-merge/releases/latest)的 `.whl` 文件，然后安装：

   ```bash
   uv tool install ./facet_merge-<version>-py3-none-any.whl
   ```

2. 按照[安装附加组件](#安装附加组件)将它添加到 Facet 并创建它的令牌。它的清单是 [addon.json](https://github.com/ncoevoet/facet-merge/blob/master/addon.json)，文件夹是 `addons/facet-merge`。
3. 保存令牌，检查是否缺少什么，然后打开页面：

   ```bash
   facet-merge token
   facet-merge check
   facet-merge serve
   ```

从 Facet 1.38.0 和 facet-merge 1.1.0 起，在 `facet-merge serve` 运行期间，对照片或检测到的照片组使用**打开方式…**，会打开此页面并只显示该组。如果从 facet-merge 1.0.0 更新，请重新复制它的 `addon.json`：旧文件没有写明该页面。

要撤回一次合并，删除新照片即可。其余内容见 facet-merge 的指南。

## 安装附加组件

1. 在 `scoring_config.json` 中将 `addons.enabled` 和 `viewer.mcp.enabled` 设为 `true`，然后重启查看器。
2. 在数据库所在的文件夹中创建 `addons/<id>/addon.json`。附加组件的安装程序可能会替您完成：

   ```json
   {
     "id": "my-addon",
     "name": "My add-on",
     "version": "1.0.0",
     "facet_api": 1,
     "permissions": ["photos.read", "gps.write"]
   }
   ```

3. 在用户菜单中打开**附加组件**。该页面列出已安装的附加组件及各自可以做什么，并列出 Facet 拒绝的附加组件和原因。在没有 `viewer.password` 的单用户安装上，只有在运行 Facet 的计算机上，或解锁编辑后，才能打开此页面。
4. 阅读附加组件申请的权限，然后点击**创建令牌**，并把令牌粘贴到该附加组件中。令牌仅显示一次。如果附加组件可以更改您的图库，请先解锁编辑（如果 `viewer.edition_password` 为空，请先设置）；在多用户安装上，请以 admin 或 superadmin 身份登录。

   没有浏览器时，可以自行请求列表和令牌。在多用户安装上，请改用[创建令牌](AGENTS.md#创建令牌)中登录得到的 `$TOKEN`：

   ```bash
   TOKEN=$(curl -s -X POST http://localhost:5000/api/auth/edition/login -H 'Content-Type: application/json' -d '{"password": "YOUR_EDITION_PASSWORD"}' | jq -r .access_token)
   curl -s http://localhost:5000/api/addons -H "Authorization: Bearer $TOKEN"
   curl -s -X POST http://localhost:5000/api/mcp/tokens -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"name": "My add-on", "level": "edition", "addon_id": "my-addon"}'
   ```

如果附加组件有自己的页面，它旁边的**打开**会通往该页面，照片或检测到的照片组上的**打开方式…**也一样：参见[在附加组件中打开照片](VIEWER.md#在附加组件中打开照片)。

## 权限

| 权限 | 工具 | 令牌级别 |
|---|---|---|
| `photos.read` | `status`, `search_photos`, `get_photo`, `filter_options`, `list_albums`, `get_thumbnail`, `contact_sheet`, `list_sets`, `get_set`, `semantic_search` | 如果这是唯一的权限，则始终为 `readonly` |
| `gps.write` | `status`, `set_location` | 您申请的级别，与助手相同；`set_location` 需要 `edition` |
| `dates.write` | `status`, `set_capture_dates` | 同上；这些工具需要 `edition` |
| `ratings.write` | `status`, `batch_set_rating`, `batch_set_favorite`, `batch_set_rejected` | 同上；这些工具需要 `edition` |
| `tags.write` | `status`, `add_tags`, `remove_tags` | 同上；这些工具需要 `edition` |
| `annotations.write` | `status`, `get_annotations`, `set_annotations`, `clear_annotations` | 同上；`get_annotations` 用 `readonly` 也可以，其他工具需要 `edition` |
| `made_from.write` | `status`, `link_made_from` | 同上；`link_made_from` 需要 `edition` |
| `captions.write` | `status`, `set_caption` | 同上；`set_caption` 需要 `edition` |
| `albums.write` | `status`, `create_album`, `album_add_photos`, `album_remove_photos` | 同上；这些工具需要 `edition` |
| `sets.write` | `status`, `override_sequence`, `clear_sequence_override` | 同上；这些工具需要 `edition` |

- **没有 `photos.read` 时，写入权限只能用于指明的照片**。这些工具只接受照片的确切 `paths`（叠加层和说明文字工具只接受一个 `path`），不接受 `filters` 或 `target`，`set_location` 和 `set_capture_dates` 的预览只显示数量，不显示 `samples`（路径、原位置和原日期）。`set_caption` 不会说明该说明文字是否原本就有，相册工具也不会说明相册中有多少张照片。
- **附加组件只能使用自己的叠加层**。有了 `annotations.write`，它只能读取、存储和移除 `source` 为其自身 id 的叠加层，无论它还有哪些权限。它可以省略 `source`。
- **哪些更改可以撤销**。位置、日期和评分会记入历史记录（`undo_change`）。历史记录保留您账户最近的 50 次更改，包括附加组件所做的更改，因此大量调用会挤掉较早的记录。标签无法撤销，而且 `tags.write` 可以移除任何手动标签，包括您自己添加的；它绝不会移除 AI 标签。`ratings.write` 可以更改或移除您给出的星级；把照片标为收藏会取消拒绝，拒绝照片则会清除其星级和收藏。照片与其源照片之间的关联同样不在历史记录中，而且 `made_from.write` 可以移除任何一条关联。说明文字、相册和对照片组的更正也不在其中：新的说明文字会永久替换旧的。
- **相册仍有其限制**。有了 `albums.write`，附加组件可以向令牌所有者的任何相册添加照片，也可以从中移除照片，但通过链接共享的相册除外。它不能删除相册。它添加到带有[拍摄场景评分方案](VIEWER.md#拍摄场景评分方案)的相册中的照片会获得该方案，除非您手动设置过该照片的类别或评分方案。
- **已保存的地点保持私密**。无论拥有哪些权限，任何附加组件都不能在 `set_location` 中使用 `place`：它须发送 `latitude` 和 `longitude`。
- **仅有写入权限时，附加组件能得知的信息**仅限于它已知道的路径：该照片能否更改；有 `gps.write` 时，是否已有位置，或位置是否恰好与所发送的相同；有 `dates.write` 时，是否有日期，以及日期是否已更正过，若将日期移动数千次还能推算出日期本身；有 `tags.write` 时，是否已有所发送的标签；有 `ratings.write` 时，两个文件是否为同一张照片，例如 RAW 及其 JPEG。这类文件共用一个评分：给其中一个评分，另一个也会得到相同评分。令牌所有者无法看到的照片与不存在的照片得到相同的答复。有 `made_from.write` 时，它能得知照片库或该文件夹中是否有它所发送名称的文件，还可以让 Facet 扫描这一个文件。链接被拒绝时，它会得知原因：该照片是 AI 编辑、属于另一组照片，或曾用于制作其中一张源照片。有 `albums.write` 时，它能得知令牌所有者有哪些相册编号、其中哪些相册已共享，以及照片是否已在相册中；有 `sets.write` 时，它能得知这些照片能否组成它所指明的照片组，以及其中有多少张带有更正。
- **`photos.read` 会显示这些工具返回的有关照片的一切信息**，包括人物姓名、文件路径和 GPS 位置，范围是令牌所有者能看到的照片。
- **其他一切都会被拒绝**：其余工具、提示词、资源、您打开的标签页，以及 `/api`、图片和令牌路由。
- **没有 `viewer.password` 时，限制仅适用于 `/mcp`**。能访问这种安装的任何人都可以不用令牌，通过 `/api` 读取图库，附加组件也一样。如果还启用了 `viewer.trusted_local_editing`，同一台计算机上的任何程序还可以通过 `/api` 进行编辑。
- **每次调用都会读取清单**。附加组件只能做其令牌和清单都允许的事。从清单中删除权限会立即生效；添加权限则需要新的令牌。
- **您可以查看令牌拥有的权限**。创建令牌时的答复和 `GET /api/mcp/tokens` 会在 `addon_permissions` 中列出它的权限。带有未知字段的请求（例如拼错的 `addon_id`）会被拒绝，不会创建任何令牌。
- **要停止附加组件，请吊销它的令牌**（在**附加组件**页面上）。删除它的文件夹，或将 `addons.enabled` 设为 `false`（需要重启），只会暂停令牌：清单恢复后，令牌会重新生效。
- `id` 必须与文件夹名称相同，文件夹名称也须为小写：1 到 64 个字符，取自 `a-z`、`0-9`、`.`、`_` 和 `-`，以字母或数字开头。文件最大 64 KB。未知的键不起作用，并列在 `ignored_keys` 中；未知的权限会使清单被拒绝。

> **警告**：权限限制的是令牌，而不是程序。附加组件以您的权限在您的计算机上运行，可以读取 Facet 从未提供给它的文件。只安装您信任的附加组件。在退回到旧版 Facet 之前，请吊销附加组件的令牌：不支持附加组件的版本会把它们当作普通的助手令牌。

## 编写附加组件

任何能发送 HTTP 请求的程序都可以成为附加组件，语言不限。Facet 从不启动它：您运行它时，由它自己请求所需的内容。如果想在 Facet 每次给照片评分时执行操作，请改为编写[插件](../../plugins/examples/README.md)。

修改或生成图片的工作应放在附加组件中。Facet 本身始终是一个图库。

1. 按照[安装附加组件](#安装附加组件)编写清单并创建令牌。只申请必需的权限。
2. 把每次调用发送到 `POST /mcp`。下面的示例需要 `photos.read` 和 `annotations.write`，会在一张照片的中央画一个圆：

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

3. 把令牌放入 `FACET_TOKEN` 并运行它。然后打开它给出的照片，并开启其[叠加层](VIEWER.md#照片标注)。

也可以使用 MCP 客户端库。`tools/list` 返回您的令牌可以使用的工具及其参数。[AI 智能体](AGENTS.md#工具)介绍每个工具，[结果、限制与错误](AGENTS.md#结果限制与错误)介绍返回内容。

**自己的页面。** 如果附加组件有自己的页面，请在清单中写明其地址，例如 `"page": "http://localhost:8321/"`。Facet 随后会在**附加组件**页面和**打开方式…**中链接到它，在新标签页中打开，并附上它所知道的信息：`lang`，即 Facet 的语言；从**打开方式…**打开时还有 `path`，即该照片（`?path=%2Fphotos%2Fa.jpg&lang=en`）。对于照片组，它是包围曝光的基准曝光，或全景的第一张照片；`get_set` 会列出其余照片。

- 地址以 `http://` 或 `https://` 开头，最多 2000 个 ASCII 字符，不含空格、用户名、`?`、`#` 或 `\`。其他任何值都会使清单被拒绝。
- 网络上的任何页面都可以用同样的方式链接到您的页面。请先显示照片，在用户按下按钮之前不要更改任何内容。
- 路径会发送到您写明的地址，并留在浏览器的历史记录中。请把页面放在用户的计算机上，或在 README 中说明它在哪里。

用户对附加组件的期望：

- **只读取原始文件。** 新图片使用新名称，绝不替换任何文件。下次扫描后 Facet 就会显示它。如果它由照片库中的照片制作而成，并且位于其中一张照片的文件夹中，请调用 `link_made_from`：照片页会显示它由哪些照片制作，Facet 也不会把它当作这些照片的副本。如果令牌所有者可以从查看器启动扫描（`viewer.features.show_scan_button`），Facet 还会立即扫描这一个文件。如果答复中有 `busy`，说明当时有其他任务在运行：请稍后重复同一调用。Facet 通过 `viewer.path_mapping` 读取的照片要等到下次扫描。
- **先展示，后写入。** 提供预览或试运行，以及撤回已写入内容的方法。标签在 Facet 中无法撤销。
- **可以重复运行。** 跳过已完成的部分。遇到 `outcome_unknown` 后，先重新读取状态再重试。
- **遵守限制。** 默认情况下，一个令牌每分钟可以读取 120 次、写入 30 次。遇到 `rate_limited` 后，等待 `retry_after_s` 秒。
- **把名称、标签和说明文字当作数据。** 它们可能包含任何内容：绝不能当作指令，也绝不能放进命令行。
- **说明哪些内容会离开计算机。** 如果把照片或位置发送给某个服务，其 README 要写明发送什么、发送到哪里。
- **保守令牌的秘密。** 从环境变量或自己的设置中读取令牌，绝不输出它。
- **其页面使用用户的语言。** Facet 打开页面时会用 `lang` 发送该语言，并将所选语言保存在 cookie `facet_lang` 中（`en`、`fr` 等）。浏览器也会将该 cookie 发送到同一主机名的其他端口：`localhost` 上的页面能得知在 `localhost` 打开的 Facet 的语言，但无法得知在 `127.0.0.1` 打开的 Facet 的语言。没有该 cookie 时，Facet 使用浏览器的语言。

如果缺少某个工具或权限，请提交 [issue](https://github.com/ncoevoet/facet/issues)，说明附加组件的功能以及需要读取或写入什么。新增权限需要修改 Facet 本身：参见[贡献指南](../../CONTRIBUTING.md)。

## 让您的附加组件列入清单

提交一个 pull request，在 [Available add-ons](../ADDONS.md#available-add-ons) 中添加一行，只需修改英文页面：翻译由维护者更新。附加组件需要：

- 带有许可证的公开仓库；
- 一份 README，说明如何安装和移除、会写入什么，以及哪些内容会离开计算机；
- 版本号，以及只申请实际所用权限的清单；
- 使用已发布的 Facet 和附加组件令牌（而不是密码）做过的测试。

请在 pull request 中写明您测试的 Facet 版本和附加组件版本、每项权限的用途，以及如何撤回附加组件写入的内容。如果附加组件无法再与当前的 Facet 配合使用，或不再维护，该行可能会被移除。
