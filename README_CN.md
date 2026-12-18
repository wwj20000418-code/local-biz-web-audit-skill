# 本地商家网站体检

输入商家资料或网址，得到最多三项改进建议、手机端演示页和一封联系邮件草稿。

[English](README.md)

## 能做什么

向智能助手提供网址、Google 地图商家页面或商家名称。即使商家只有预约页面，
也可以生成[一页体检报告](templates/health-check-1pager.md)、移动优先的设计简报和单文件 HTML 演示页，
以及供人工审核的邮件草稿。独立 Python 脚本按优先级排列 CSV 记录，不会发送邮件。

## 检查项目

| 类别 | 批量脚本 | 智能助手复核 |
| --- | --- | --- |
| 网站 | 官网、第三方链接或缺少网址 | 核实商家身份和公开资料 |
| 访问 | 跳转、HTTP 状态、TLS 证书有效性和到期日 | 确认是否真的无法访问 |
| 移动端 | 视口标签、HTML 大小和响应时间 | 布局、图片和整页加载 |
| 搜索 | 标题、描述、H1 数量、语言、缺失的 alt 和占位文字 | 文案、导航和相关性 |
| 联系 | 电话和邮箱链接 | 服务、营业时间、路线、预约和社交账号 |

## 快速开始

在仓库根目录执行以下命令。使用 Codex 或 Cursor 时，将 `.claude/skills` 换成
`.codex/skills` 或 `.cursor/skills`。如果工具的技能目录不同，可直接打开 [SKILL.md](SKILL.md)。

```sh
dest=.claude/skills/local-biz-web-audit
mkdir -p "$dest"
cp -R SKILL.md scripts templates "$dest/"
```

示例提示：“请用 local-biz-web-audit 检查 Example Cafe（https://example.com），生成三份交付物。”

在仓库根目录用 Python 3 批量检查。只用标准库即可运行。同时安装了 `requests` 和
`beautifulsoup4` 时，脚本会使用它们。

```sh
python3 scripts/audit_leads.py examples/sample-leads.csv -o audit.csv
python3 scripts/audit_leads.py --help
```

使用 UTF-8 CSV。常用列名包括 `name`、`business`、`firm`、`website`、`url`、
`website_url`、`current_web_presence`、`other_contact` 和 `notes`。
运行前请核对文本字段中的网址。示例包含一个专门用于测试过期证书的网址。

## 命令和输出示例

```sh
python3 scripts/audit_leads.py leads.csv -o results.csv --timeout 15 --workers 6 --name-col Business --url-col Website
```

以下为虚构商家的示意结果节选，实际结果可能不同。

| 商家 | 检查网址 | 状态 | 分数 | 优先级 | 发现 |
| --- | --- | --- | ---: | --- | --- |
| Example Bakery | — | no_website | 55 | Medium | 未提供官网网址 |
| Example Cafe | https://example.com | ok | 14 | Low | 缺少页面描述（+8）和电话链接（+6） |

最高 100 分，60 分起为高优先级，30 至 59 分为中优先级，其余为低优先级。
同分时按 `review_count` 降序排列。首条数据的行号为 1。`reasons` 列包含加分原因、
语言、邮箱链接和图片检查结果。跳过的项目需人工复核。计时只覆盖最终 HTML 请求，
最多解析 5 MiB，不执行 JavaScript。证书验证失败后，脚本可能在不验证证书的情况下
请求公开页面以判断能否访问。此类响应不可信，联系商家前请核实所有发现。

## 合规说明

遵守 robots.txt，只检查公开页面。公开发布社交媒体内容时请隐去商家身份。
切勿承诺搜索排名。发送草稿前先确认当地反垃圾邮件法规。
根据澳大利亚 [《2003 年垃圾邮件法》](https://www.legislation.gov.au/C2004A01214/latest/text)，
应核实同意依据、明确发件人身份及联系方式，并提供有效的退订方式。
仅凭邮箱公开不能推定同意。请按附表 2 核实是否经授权显著公开、有无拒收声明，
以及邮件是否与收件人的工作职责直接相关。

## 后续计划

- 增加商家资料格式和跳转的回归测试。
- 支持导出适合打印的报告。

## 许可证

[MIT](LICENSE) © W Studio

Built by W Studio
