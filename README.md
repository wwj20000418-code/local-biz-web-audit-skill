# Local Biz Web Audit

Turn a local listing or homepage into three practical fixes, a mobile demo and a draft email.

[简体中文](README_CN.md)

## What it does

Give your agent a URL, a Google Maps listing or a business name. Even if the only
link is a booking page, it can prepare a [one-page health check](templates/health-check-1pager.md),
a mobile-first brief with a single HTML file and a polite email for human review.
The standalone Python script ranks CSV rows for follow-up. It never sends mail.

## The checks

| Area | Batch script | Agent review |
| --- | --- | --- |
| Presence | Own site, platform link or missing URL | Confirm identity and listing |
| Access | Redirects, HTTP status, TLS trust and expiry | Verify any outage |
| Mobile | Viewport, HTML KB and response time | Layout, images and full page load |
| Search | Title, description, H1 count, language, missing alt, placeholders | Copy, navigation and relevance |
| Contact | Phone and email links | Services, hours, directions, booking and socials |

## Quick start

From this repo, choose one project skill directory and copy the skill into it.
For Codex or Cursor replace `.claude/skills` with `.codex/skills` or `.cursor/skills`.
If your host uses another discovery path, open [SKILL.md](SKILL.md) directly.

```sh
dest=.claude/skills/local-biz-web-audit
mkdir -p "$dest"
cp -R SKILL.md scripts templates "$dest/"
```

Try “Use local-biz-web-audit for Example Cafe at https://example.com and draft all three outputs.”

Run batches from the repo with Python 3. The standard library works on its own.
If both `requests` and `beautifulsoup4` are installed, the script uses them.

```sh
python3 scripts/audit_leads.py examples/sample-leads.csv -o audit.csv
python3 scripts/audit_leads.py --help
```

Use UTF-8 CSV. Common headers include `name`, `business`, `firm`, `website`, `url`,
`website_url`, `current_web_presence`, `other_contact` and `notes`. Check free-text
URLs before running. The sample includes an intentionally expired certificate.

## Example command and output

```sh
python3 scripts/audit_leads.py leads.csv -o results.csv --timeout 15 --workers 6 --name-col Business --url-col Website
```

Illustrative excerpt for fictional leads. Live results vary.

| Name | Checked URL | Status | Score | Priority | Finding |
| --- | --- | --- | ---: | --- | --- |
| Example Bakery | — | no_website | 55 | Medium | No own URL supplied |
| Example Cafe | https://example.com | ok | 14 | Low | Missing description (+8), no phone link (+6) |

Scores cap at 100. High starts at 60, Medium at 30. Ties use descending
`review_count`. Row numbers start at 1 after the header. Read `reasons` for points,
language, email links and image findings. A skipped check needs manual review.
Timing covers the final HTML request only. Parsing stops at 5 MiB and runs no JavaScript.
A certificate failure may trigger a public diagnostic fetch without verification.
Treat that response as untrusted. Confirm flags before contacting anyone.

## Compliance

Respect robots.txt and use public pages only. Anonymize businesses in social posts.
Never promise rankings. Check local anti-spam rules before sending any draft.
Under Australia's [Spam Act 2003](https://www.legislation.gov.au/C2004A01214/latest/text),
verify consent, identify the sender with contact details and provide a working unsubscribe.
A public email alone is insufficient. Check Schedule 2 for authorised conspicuous
publication, no anti-solicitation notice and direct relevance to the recipient's role.

## Roadmap

- Add regression fixtures for listing formats and redirects.
- Add a printable report export.

## License

[MIT](LICENSE) © W Studio

Built by W Studio
