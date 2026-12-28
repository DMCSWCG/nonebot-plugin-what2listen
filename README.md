<p align="center">
  <img src="https://raw.githubusercontent.com/DMCSWCG/nonebot-plugin-what2listen/main/docs/icon.svg" width="146" alt="今天听什么">
</p>

<h1 align="center">今天听什么</h1>

<p align="center">
  <a href="https://github.com/DMCSWCG/nonebot-plugin-what2listen/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0-orange" alt="GPL v3"></a>
  <a href="https://github.com/nonebot/nonebot2"><img src="https://img.shields.io/badge/NoneBot-2.5%20%7C%202.6-red" alt="NoneBot2"></a>
  <a href="https://pypi.org/project/nonebot-plugin-what2listen/"><img src="https://img.shields.io/pypi/v/nonebot-plugin-what2listen" alt="PyPI"></a>
</p>

群友每人推荐一首歌，攒成一张本群歌单。想换换口味时，发一句 `/今天听什么`，机器人就会随机挑一首，优先用 QQ 原生音乐卡片分享平台歌曲。手动添加的歌曲以文字推荐。

## 快速体验

以下示例展示抽到群友推荐歌曲时的回复。

```text
群友甲    /添加歌曲 夜航 | 海边乐队
机器人    已添加 #1 夜航 · 海边乐队 [手动]
群友乙    /今天听什么
机器人    今天听这首吧 🎧
          夜航 · 海边乐队 [手动]
```

也可以发 `/添加歌曲 夜航` 搜索 QQ 音乐和网易云音乐。收到候选图片后，90 秒内发送 `/选歌 1` 确认。搜索序号只对当前群的发起人有效，取消请发 `/选歌 取消`。

## 安装

在已配置 OneBot V11 的机器人环境中运行以下命令。

```bash
nb plugin install nonebot-plugin-what2listen
```

也可以执行 `python -m pip install -U nonebot-plugin-what2listen`，再将 `nonebot_plugin_what2listen` 加入机器人项目的插件列表，或在入口调用 `nonebot.load_plugin("nonebot_plugin_what2listen")`。重启机器人后在群中发送 `/歌单帮助`。

## 群内指令

示例以 `/` 为前缀，实际以机器人的 `COMMAND_START` 为准。歌名、页码、编号和开关前请留空格。

| 指令 | 用途 |
| --- | --- |
| `/今天听什么` | 随机推荐一首，小歌单会按比例补歌。也支持 `/现在听什么`、`/现在听啥` 和 `/今天听啥` |
| `/添加歌曲 歌名` | 两个平台各返回至多 3 首候选，使用 `/选歌 序号` 确认 |
| `/添加歌曲 歌名 \| 歌手` | 手动添加，无需联网 |
| `/本群歌单 2` | 查看第 2 页，每页 8 首，兼容 `/听什么歌单` |
| `/我的推荐` | 查看自己在本群添加的歌曲，可附页码 |
| `/删除歌曲 12` | 按歌单中的固定编号删除自己的歌曲 |
| `/推荐榜` | 按当前保留的歌曲数列出前十位推荐人，也可用 `/谁的品味最好` |
| `/导出歌单 1` | 发送方便复制的纯文本歌单，按页附上平台链接 |

同一平台按歌曲 ID 去重。不同平台可保留同一首歌，手动添加按歌名和歌手去重。插件只保存和分享歌曲信息，不下载或转发音频。平台搜索可能随接口变化失效，此时仍可手动添加。

## 随机补歌

默认阈值为 20 首。每次点歌和每日推荐都只发一首。本群有 5 首时，抽中本群歌曲的概率是 25%，其余 75% 从内置的 30 首 QQ 音乐歌曲中随机选取。10 首时各占一半，达到 20 首后只抽本群歌曲。空群也可以直接试用。

机器人先按「本群歌曲数 ÷ 阈值」决定是否抽本群，再在选中的范围内等概率抽取。补歌时排除与本群歌曲平台和编号相同，或歌名和歌手相同的候选。候选用完时只抽本群。补歌只用公开歌曲信息，不读取其他群的歌单，不写入本群歌单、个人推荐、榜单或导出结果。

发送 `/补歌阈值` 查询本群设置，`/补歌阈值 30` 将本群阈值改成 30 首，`/补歌阈值 0` 关闭补歌，`/补歌阈值 默认` 恢复跟随全局配置。关闭补歌后，空群会收到添加歌曲提示，每日推荐会等到群里有歌才发送。

## 开关与权限

| 指令 | 默认值 | 谁可以修改 |
| --- | --- | --- |
| `/歌单设置 关闭` | 开启 | 超级用户、获授权的群主和管理员 |
| `/补歌阈值 20` | 20 首 | 超级用户、获授权的群主和管理员 |
| `/每日推荐 开启` | 关闭 | 超级用户、获授权的群主和管理员 |
| `/歌单管理权限 关闭` | 开启 | 仅 NoneBot 的 `SUPERUSERS` |
| `/导入旧歌单` | 手动执行 | 仅超级用户 |

有管理权限的用户可以发送 `/歌单设置` 查询三个开关，也可以删除本群其他人添加的歌曲。超级用户发送 `/歌单管理权限 关闭` 后，群主和管理员失去上述管理权限，仍能和普通群友一样管理自己的歌曲。恢复时发送 `/歌单管理权限 开启`。

关闭歌单会暂停本群的推荐、增删和查看，保留歌曲及每日推荐设置。每日推荐在指定的北京时间整点所在小时内检查，机器人在线且有可推荐歌曲时，每群每天最多尝试发送一次。发送失败当天不重发，错过该小时不补发。

## 配置和数据

以下是机器人 `.env` 中可选的默认配置。群内设置优先，按机器人账号和群号隔离。

```dotenv
# WHAT2LISTEN_PATH=./data/what2listen
WHAT2LISTEN_ENABLED=true
WHAT2LISTEN_ALLOW_GROUP_ADMIN=true
WHAT2LISTEN_ONLINE=true
WHAT2LISTEN_IMAGE=true
WHAT2LISTEN_MUSIC_CARD=true
WHAT2LISTEN_SNOWLUMA_SHARE=false
# WHAT2LISTEN_FONT=/path/to/chinese-font.ttf
WHAT2LISTEN_DAILY_HOUR=20
WHAT2LISTEN_THRESHOLD=20
```

- 默认把搜索结果、本群歌单和我的推荐绘制成 PNG。可用 `WHAT2LISTEN_FONT` 指定中文字体。找不到字体、绘图失败或关闭 `WHAT2LISTEN_IMAGE` 时发送文字。导出歌单一直使用文字。
- 随机推荐和每日推荐通过 OneBot V11 的 `music` 消息段发送。协议端可能调用第三方签名服务，提交平台和歌曲编号。设置 `WHAT2LISTEN_MUSIC_CARD=false` 可改发文字链接。图片或卡片被协议端明确拒绝时回退到文字，超时不重复发送。
- `WHAT2LISTEN_THRESHOLD` 为非负整数，设为 0 关闭默认补歌。已有群内阈值的群保持原设置。
- `WHAT2LISTEN_DAILY_HOUR` 取 0 至 23。设定时间后仍需在目标群开启每日推荐。
- `WHAT2LISTEN_ONLINE=false` 可关闭在线搜歌。开启时只向音乐平台提交搜索关键词和查询参数。查看推荐榜时通过 OneBot 查询群名片。
- **SnowLuma 用户**如果遇到“发送者版本过低”或歌曲编号无法解析，可开启 `WHAT2LISTEN_SNOWLUMA_SHARE=true`。此时插件会向 SnowLuma 默认使用的第三方卡片服务 `ss.xingzhige.com` 提交平台名、歌名、歌手及平台链接，生成可点击的歌曲分享卡片，点击后跳转到音乐平台。群内没有播放按钮。服务超时、返回内容无效或链接不一致时改发文字链接。此选项默认关闭，关闭 `WHAT2LISTEN_MUSIC_CARD` 后也不会请求卡片服务。
- 从 0.2.1 起，新安装默认使用 `nonebot-plugin-localstore` 的插件数据目录。若旧版默认路径 `./data/what2listen/playlist.db` 已有数据库，升级会继续使用，无需搬迁。显式配置的 `WHAT2LISTEN_PATH` 优先级最高。旧歌单 `music.json` 应与数据库放在同一目录。
- 数据目录中的 `playlist.db` 保存机器人、群和添加者标识及歌曲信息。请勿将该目录上传到公开仓库。
- 迁移 HyperBot 时，将旧版 `what2listen/music.json` 复制到数据目录，在目标群执行 `/导入旧歌单`。旧版共用一张歌单，导入前请核对内容。重复执行会跳过已存在的歌曲，旧歌不计入个人排行。插件不会修改原文件。

## 兼容版本与测试

| 组件 | 支持范围 |
| --- | --- |
| Python | `>=3.10,<4` |
| NoneBot2 | `>=2.5,<3`，Python 3.10 使用 2.5.x |
| nonebot-adapter-onebot | `>=2.4.6,<3`，仅 OneBot V11 |
| nonebot-plugin-localstore | `>=0.7.4,<1` |
| Pydantic | `>=2,<3` |
| Pillow | `>=10` |
| HTTPX | `>=0.27,<1` |

本地测试使用模拟 OneBot 消息和临时数据库，无需登录 QQ。

```bash
python -m pip install -e . "nonebot2[fastapi]>=2.5,<3" pytest pytest-asyncio
python -m pytest -q
```

## 来源与许可

从 HyperBot 的 What2Listen 模块独立维护，使用 [GPL v3](https://github.com/DMCSWCG/nonebot-plugin-what2listen/blob/main/LICENSE) 许可。
