# stealthScraper

Stealth browser automation framework for scraping modern SPA platforms protected by Cloudflare Turnstile. Full account lifecycle management through a CLI.

> **Note:** This project was built against a real API gateway platform. All URLs, selectors, group names, and identifying references have been anonymized for portfolio purposes. The code, architecture, and techniques are real and unmodified.

## What it does

Automates interactions with a Vue 3 SPA behind Cloudflare Turnstile CAPTCHA:

- **Registers accounts** (with disposable email + auto-verification)
- **Logs in** (solving Turnstile automatically)
- **Manages API keys** (create, list, delete — with response interception to capture full keys)
- **Extracts dashboard data** (balance, usage stats, group status)
- **Discovers unknown SPAs** (authenticated crawling to map routes, forms, and selectors)

## Technical Highlights

- **Cloudflare Turnstile bypass** — automatic CAPTCHA solving via camoufox-captcha
- **SPA-aware scraping** — handles Vue 3 client-side rendering with proper wait strategies
- **API response interception** — captures data from XHR responses (e.g., full API keys masked in the UI)
- **Stealth browsing** — Camoufox with humanized behavior, random delays, fingerprint evasion
- **Page module architecture** — clean separation with one class per SPA route, lazy-initialized accessors
- **Session persistence** — cookie-based session restore across runs
- **Discovery mode** — authenticated crawling to map unknown SPA structures

## Architecture

```
stealthScraper/
├── main.py                  # CLI (Click) — all commands
├── config.example.json      # Configuration template
├── requirements.txt
├── src/
│   ├── scraper.py           # Core: browser lifecycle, auth, navigation, discovery
│   ├── pages/               # Page modules (one per SPA route)
│   │   ├── dashboard.py     # Stats extraction (balance, usage, groups)
│   │   ├── keys.py          # API key CRUD with response interception
│   │   ├── usage.py         # Usage records and CSV export
│   │   ├── profile.py       # Account info, username/password changes
│   │   ├── recharge.py      # Payment info and fund management
│   │   ├── redeem.py        # Promo code redemption
│   │   └── subscriptions.py # Subscription management
│   ├── api_client.py        # HTTP API client (Bearer token, endpoint discovery)
│   ├── auth.py              # Session/token persistence (JSON)
│   ├── tempmail.py          # Disposable email for registration
│   └── utils.py             # Helpers (delays, HTML parsing, price extraction)
└── data/                    # Runtime data (gitignored)
```

## Key Patterns

### Stealth Browser Automation
```python
# Camoufox with anti-detection and cross-origin iframe access (for CAPTCHA)
browser = await AsyncCamoufox(
    headless=True,
    humanize=True,
    i_know_what_im_doing=True,
    config={"forceScopeAccess": True},
    disable_coop=True,
)
```

### API Response Interception
```python
# Capture full API key from server response (UI only shows masked version)
async def _on_response(response):
    body = await response.text()
    match = re.search(r'(sk-[a-zA-Z0-9_-]{20,})', body)
    if match:
        captured_key = match.group(1)

page.on("response", _on_response)
```

### Page Module Pattern
```python
# Lazy-initialized page accessors on the scraper
@property
def keys(self) -> KeysPage:
    if not self._keys:
        self._keys = KeysPage(self)
    return self._keys

# Each page module handles its own navigation and data extraction
class KeysPage:
    async def create_key(self, name, group=None) -> Optional[str]:
        await self.navigate()
        # Click create -> fill modal -> select group -> submit -> intercept response
```

### SPA Discovery
```python
# Authenticated crawling: login first, then map all reachable routes
async def explore(self, email, password) -> List[Dict]:
    await self.login(email, password)
    # Capture dashboard -> extract links -> try common paths -> JS router extraction
    # Returns structured data for each page (forms, buttons, selectors, nav)
```

## Commands

```bash
# Discovery — map the SPA structure (run first on unknown targets)
python main.py explore --visible
python main.py browse /dashboard --visible

# Authentication
python main.py login
python main.py register --tempmail --visible

# Dashboard & Profile
python main.py dashboard
python main.py profile

# API Key Management (full CRUD)
python main.py keys list
python main.py keys create --name my-key
python main.py keys delete my-key

# Financial
python main.py recharge
python main.py redeem PROMO-CODE

# Usage & Subscriptions
python main.py usage
python main.py subscriptions
```

## Setup

```bash
pip install -r requirements.txt
cp config.example.json config.json
# Edit config.json with target URL and credentials
python main.py explore --visible   # Map the target SPA first
```

## Tech Stack

| Tool | Purpose |
|------|---------|
| **Camoufox** | Stealth Firefox automation (anti-fingerprinting) |
| **camoufox-captcha** | Cloudflare Turnstile solving |
| **Playwright** | Browser control (via Camoufox) |
| **BeautifulSoup4** | HTML parsing and data extraction |
| **Click** | CLI framework |
| **aiohttp** | Async HTTP client for API mode |
| **asyncio** | Async orchestration |

## License

MIT
