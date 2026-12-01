# 连读练习的网页入口

沿用工作台的 UTF-8 网页表单。POST 使用 `application/x-www-form-urlencoded`，多个同名字段按原签发表单的方式提交。下列入口供连读练习使用。普通签发和领取沿用 README 中的合同。

| 办理 | 入口 | 请求与回读 |
| --- | --- | --- |
| 签练习 | `POST /issue` | 原字段 `lesson` 和 `cards`，另送 `mode=practice`。每个获准省首字的所选原卡提交一个 `omit_first`，值为原卡号。成功页链接到本次练习页。 |
| 查练习 | `GET /practice?number=…` | `number` 为练习号。可用网页继续办理，带 `format=json` 时回读同一现况。 |
| 交实录 | `POST /practice/record` | 提交练习号 `number` 和实录 `transcript`，回显练习页。 |
| 核认 | `POST /practice/credit` | 提交练习号 `number`、原卡号 `card`、起点 `start` 和终点 `end`。首认时若采用整段锁定，表单另送教师所选的两个内部卡界 `cut1`、`cut2`。受理和资格冲突均回显练习页。 |
| 结课 | `POST /practice/finish` | 提交练习号 `number`，成功页链接到结课件。 |
| 查结课件 | `GET /practice/result?number=…` | `number` 为结课号。带 `format=json` 时读取同一结课件。 |

无分隔实录是一条正文，中间没有另加的分卡标记。正文中的空格参与字符比较，网页换行沿用工作台的 LF 约定。

练习 JSON 中 `practice_number` 是练习号，`cards` 按冻结顺序列卡。各卡有 `card_id`、`position`、`name`、`text` 和布尔值 `omit_first`。`transcript` 是固定实录，未收到时为 `null`。`policy` 为 `fixed` 或 `per_card`。`locked` 表示教师是否明确锁了整段。`compatible` 表示当前是否有相容划界，未交实录时为 `null`。`available` 列出尚未核认的可办区间，`credits` 列出实际核认，两处均用 `card_id`、`start`、`end` 表示一项。结课 JSON 用 `result_number`、`practice_number`、`transcript`、`cards` 和 `credits` 回读签出的内容。

`python3 -B -m workspace.application --db qinghe-together.sqlite3 --packet samples/read_together.json --port 8765` 可打开同文课堂。课单中的甲乙丙是不同原卡，正文都是「哈哈」。可为三卡都勾省首字，把「哈哈哈哈」交给练习，再从两个标签页分别尝试核认甲 [0,2) 和丙 [2,4)。这两笔不能同时成立，乙必须在同一条实录中读到非空的一段。普通母体可用同一课单签发和领取普通件。
