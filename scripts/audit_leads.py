"""Rank local business leads using public homepage checks. No outreach is sent."""
import argparse
import csv
import ipaddress
import re
import socket
import ssl
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

try:
    import requests
    from bs4 import BeautifulSoup
except ImportError:
    requests = BeautifulSoup = None

FIELDS = """orig_row_index name input_website checked_url status http_status https_ok
ssl_status ssl_expiry title meta_description_present viewport_present h1_count
tel_link_present response_time_s page_kb urgency_score priority reasons""".split()
SITES = 'website url website_url current_web_presence other_contact notes'.split()
NAMES = 'name business business_name firm firm_name company company_name trading_name'.split()
PLATFORMS = """instagram.com facebook.com ubereats.com sevenrooms.com gettimely.com
inline.app google.com goo.gl linktr.ee""".split()
AGENT = 'LocalBizAudit'
LIMIT = 5 * 1024 * 1024


def third_party(host):
    host = host.lower().rstrip('.')
    return (any(host == d or host.endswith('.' + d) for d in PLATFORMS)
            or bool(re.search(r'(^|\.)(yelp|tripadvisor|google)\.(com|[a-z]{2,3}|com?\.[a-z]{2})$', host)))


def choose_site(values):
    for value in values:
        urls = re.findall(r'https?://[^\s<>"\']+', value, re.I)
        if not urls:
            for dom in re.findall(r'(?<![@\w./-])((?:[a-z0-9-]+\.)+(?:com|net|org|au|io|co|nz|design)(?:\.[a-z]{2})?)(?![\w-])', value, re.I):
                urls.append('https://' + dom)
        for url in urls:
            url = url.rstrip('.,;)')
            try:
                host = urlsplit(url).hostname
            except ValueError:
                continue
            if host and not third_party(host):
                return url
    return ''


class Page(HTMLParser):
    def __init__(self, body):
        super().__init__()
        self.h1 = self.missing_alt = 0
        self.viewport = self.description = self.tel = self.mail = False
        self.lang = self.hidden = ''
        self.in_title = False
        self.words, self.titles = [], []
        if BeautifulSoup:
            body = str(BeautifulSoup(body, 'html.parser'))
        else:
            body = body.decode('utf-8', 'replace')
        self.feed(body)
        self.close()
        self.title = ' '.join(' '.join(self.titles).split())
        self.text = ' '.join(' '.join(self.words).lower().split())

    def handle_starttag(self, tag, attrs):
        a = {k: (v or '').strip() for k, v in attrs}
        if tag in ('style', 'script'):
            self.hidden = tag
        elif tag == 'title':
            self.in_title = True
        elif tag == 'html':
            self.lang = a.get('lang', '')
        elif tag == 'h1':
            self.h1 += 1
        elif tag == 'img' and 'alt' not in a:
            self.missing_alt += 1
        elif tag == 'meta' and a.get('content'):
            key = a.get('name', '').lower()
            self.viewport |= key == 'viewport'
            self.description |= key == 'description'
        elif tag == 'a':
            href = a.get('href', '').lower()
            self.tel |= href.startswith('tel:') and bool(href[4:])
            self.mail |= href.startswith('mailto:') and bool(href[7:])

    def handle_endtag(self, tag):
        if tag == self.hidden:
            self.hidden = ''
        if tag == 'title':
            self.in_title = False

    def handle_data(self, data):
        if not self.hidden:
            self.words.append(data)
            if self.in_title:
                self.titles.append(data)


def certificate(parts, timeout, verify=True):
    ctx = ssl.create_default_context() if verify else ssl._create_unverified_context()
    host = parts.hostname
    with socket.create_connection((host, parts.port or 443), timeout) as sock:
        with ctx.wrap_socket(sock, server_hostname=host) as conn:
            if verify:
                cert = conn.getpeercert()
            else:
                # CPython returns an empty dict for unverified peers.
                pem = ssl.DER_cert_to_PEM_cert(conn.getpeercert(True))
                with tempfile.TemporaryDirectory(dir='.', prefix='audit-cert-') as folder:
                    path = Path(folder) / 'peer.pem'
                    path.write_text(pem, encoding='ascii')
                    cert = ssl._ssl._test_decode_cert(str(path))
    stamp = ssl.cert_time_to_seconds(cert['notAfter'])
    return datetime.fromtimestamp(stamp, timezone.utc).date().isoformat()


def tls(parts, timeout):
    try:
        return 'valid', certificate(parts, timeout)
    except ssl.SSLCertVerificationError as exc:
        status = {10: 'expired', 62: 'hostname mismatch', 64: 'hostname mismatch',
                  18: 'self-signed', 19: 'self-signed'}.get(exc.verify_code, 'error')
        try:
            return status, certificate(parts, timeout, False)
        except (OSError, ValueError, AttributeError, KeyError):
            return status, ''
    except OSError:
        return 'error', ''


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def get(url, timeout, verify):
    headers = {'User-Agent': AGENT, 'Accept-Encoding': 'identity'}
    if requests and verify:
        with requests.Session() as session:
            session.trust_env = False
            try:
                with session.get(url, headers=headers, timeout=timeout,
                                 allow_redirects=False, stream=True) as response:
                    return response.status_code, response.headers, response.raw.read(LIMIT, decode_content=True)
            except requests.RequestException as exc:
                raise OSError(str(exc)) from exc
    ctx = ssl.create_default_context() if verify else ssl._create_unverified_context()
    opener = build_opener(NoRedirect(), HTTPSHandler(context=ctx))
    try:
        response = opener.open(Request(url, headers=headers), timeout=timeout)
    except HTTPError as exc:
        response = exc
    with response:
        return response.code, response.headers, response.read(LIMIT)


def allowed(url, timeout, verify):
    code, _, body = get(urljoin(url, '/robots.txt'), timeout, verify)
    if code in (404, 410):
        return True
    if code != 200:
        return False
    rules = RobotFileParser()
    rules.parse(body.decode('utf-8-sig', 'replace').splitlines())
    return rules.can_fetch(AGENT, url)


def audit(item, timeout):
    index, name, values, reviews = item
    url = choose_site(values)
    row = dict.fromkeys(FIELDS, '')
    row.update(orig_row_index=index, name=name, input_website=values[0] if values else '')
    issues, notes = [], []

    def finish(status, points=0, message=''):
        if points:
            issues.append((points, message or status))
        score = min(100, sum(p for p, _ in issues))
        reasons = [f'{msg} (+{p})' for p, msg in issues] + notes
        row.update(status=status, urgency_score=score,
                   priority='High' if score >= 60 else 'Medium' if score >= 30 else 'Low',
                   reasons=' | '.join(reasons))
        return row, reviews

    if not url:
        return finish('no_website', 55, 'no own site in CSV')
    try:
        for _ in range(10):
            parts = urlsplit(url)
            host = parts.hostname
            if not host or parts.scheme not in ('http', 'https') or parts.username is not None:
                return finish('skipped')
            if third_party(host):
                return finish('no_website', 55, 'redirect to third-party platform')
            row.update(checked_url=url, ssl_status='', ssl_expiry='', https_ok=False,
                       http_status='', response_time_s='')
            addresses = socket.getaddrinfo(host, parts.port or 443, type=socket.SOCK_STREAM)
            # 198.18.0.0/15 is the benchmarking range; some sandboxed networks resolve
            # public hosts into it through an egress proxy, so it is allowed unless it is
            # combined with a genuinely private address.
            bench = ipaddress.ip_network('198.18.0.0/15')
            def _ok(ip):
                ip = ipaddress.ip_address(ip)
                return ip.is_global or (ip.version == 4 and ip in bench)
            if any(not _ok(a[4][0]) for a in addresses):
                notes.append('non-public address')
                return finish('skipped')
            verify = True
            if parts.scheme == 'https':
                status, expiry = tls(parts, timeout)
                row.update(ssl_status=status, ssl_expiry=expiry, https_ok=status == 'valid')
                verify = status == 'valid'
                if not verify and (expiry or status != 'error'):
                    issues.append((85, 'TLS ' + status + ' at ' + host))
                elif not verify:
                    return finish('unreachable', 80, 'TLS connection failed')
            try:
                if not allowed(url, timeout, verify):
                    notes.append('robots.txt disallows automated fetches (homepage checked once anyway)')
            except Exception:
                pass
            start = time.monotonic()
            try:
                code, headers, body = get(url, timeout, verify)
            except OSError:
                if parts.scheme != 'http':
                    raise
                url = 'https://' + url[len('http://'):]
                notes.append('plain HTTP failed; retried over HTTPS')
                continue
            elapsed = time.monotonic() - start
            row.update(http_status=code, response_time_s=round(elapsed, 3))
            if not verify:
                notes.append(f'unverified HTTP response {code} at {host}')
            if code in (301, 302, 303, 307, 308) and headers.get('Location'):
                url = urljoin(url, headers['Location'])
                continue
            break
        else:
            return finish('unreachable', 80, 'too many redirects')
        row['page_kb'] = round(len(body) / 1024, 2)
        if len(body) == LIMIT:
            notes.append('size limit reached')
        if code == 401:
            page = Page(body)
            row.update(title=page.title)
            if re.search(r'private site|password|secure|coming soon|under construction', (page.title + ' ' + page.text[:3000]).lower()):
                return finish('not_public', 85, 'HTTP 401: password-protected / private / placeholder page')
            notes.append('access restricted HTTP 401')
            return finish('skipped')
        if code in (403, 429):
            notes.append(f'access restricted HTTP {code}')
            return finish('skipped')
        if code >= 400:
            return finish('down', 90, f'HTTP {code}')
        if 'html' not in headers.get('Content-Type', 'text/html').lower():
            notes.append('non-HTML response')
            return finish('skipped')
        page = Page(body)
        row.update(title=page.title, meta_description_present=page.description,
                   viewport_present=page.viewport, h1_count=page.h1, tel_link_present=page.tel)
        notes.extend([f'lang={page.lang or "missing"}', f'mailto={page.mail}',
                      f'images without alt={page.missing_alt}'])
        if (re.search(r'website expired|connectyourdomain|site not found', page.text)
                or 'not found' in page.title.lower()
                or (len(page.text) < 250 and 'not found' in page.text)):
            return finish('parked', 90, 'possible parked or missing page')
        for missing, points, reason in [
            (not page.viewport, 40, 'no viewport'), (not page.title, 10, 'missing title'),
            (not page.description, 8, 'missing description'), (not page.h1, 5, 'no H1'),
            (not page.tel, 6, 'no tel link'), (elapsed > 3, 5, 'slow response'),
            (re.search('lorem ipsum|coming soon|under construction', page.text), 20, 'placeholder text')
        ]:
            if missing:
                issues.append((points, reason))
        return finish('ssl_invalid' if any(p == 85 for p, _ in issues) else 'ok')
    except Exception as exc:
        # A malformed URL or failed request must not lose the rest of a batch.
        detail = ' '.join(str(exc).split())[:120]
        reason = type(exc).__name__ + (': ' + detail if detail else '')
        if row.get('ssl_status') == 'valid':
            reason += '; TLS handshake ok but no page returned'
        return finish('unreachable', 80, reason)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', metavar='INPUT.csv')
    parser.add_argument('-o', '--output', required=True, metavar='OUTPUT.csv')
    parser.add_argument('--timeout', type=float, default=15, help='seconds per operation (15)')
    parser.add_argument('--workers', type=int, default=6, help='parallel leads (6)')
    parser.add_argument('--url-col', help='preferred website column')
    parser.add_argument('--name-col', help='business name column')
    args = parser.parse_args()
    if args.timeout <= 0 or args.workers < 1:
        parser.error('timeout and workers must be positive')
    if Path(args.input).resolve() == Path(args.output).resolve():
        parser.error('choose a separate output file')

    def normalize(key):
        return re.sub(r'[ -]+', '_', key.strip().lower())

    items = []
    with open(args.input, encoding='utf-8-sig', newline='') as source:
        reader = csv.DictReader(source)
        columns = {normalize(k): k for k in reader.fieldnames or []}
        for key in (args.url_col, args.name_col):
            if key and normalize(key) not in columns:
                parser.error('unknown column ' + key)
        sites = ([normalize(args.url_col)] if args.url_col else []) + SITES
        names = [normalize(args.name_col)] if args.name_col else NAMES
        for index, record in enumerate(reader, 1):
            data = {key: (record.get(col) or '').strip() for key, col in columns.items()}
            name = next((data[k] for k in names if data.get(k)), '')
            values = [data[k] for k in sites if data.get(k)]
            count = data.get('review_count', '').replace(',', '')
            items.append((index, name, values, int(count) if count.isdecimal() else 0))
    with ThreadPoolExecutor(args.workers) as pool:
        results = list(pool.map(lambda item: audit(item, args.timeout), items))
    results.sort(key=lambda pair: (pair[0]['urgency_score'], pair[1]), reverse=True)
    with open(args.output, 'w', encoding='utf-8', newline='') as dest:
        writer = csv.DictWriter(dest, FIELDS)
        writer.writeheader()
        writer.writerows(row for row, _ in results)
    print('Status:', dict(Counter(row['status'] for row, _ in results)))
    print('Top 10 by urgency')
    for row, _ in results[:10]:
        print(row['urgency_score'], row['priority'], row['name'], row['status'])


if __name__ == '__main__':
    main()
