"""
Stealth SPA scraper using Camoufox
Browser automation for login, account management, and API token operations.
Clean page module architecture with lazy-initialized accessors.
"""

import asyncio
import json
import logging
import random
from pathlib import Path
from typing import Dict, List, Optional

from bs4 import BeautifulSoup
from camoufox.async_api import AsyncCamoufox
from camoufox_captcha import solve_captcha

from src.auth import AuthManager
from src.utils import async_random_delay, parse_html, extract_text, clean_price
from src.pages.dashboard import DashboardPage
from src.pages.keys import KeysPage
from src.pages.usage import UsagePage
from src.pages.profile import ProfilePage
from src.pages.recharge import RechargePage
from src.pages.redeem import RedeemPage
from src.pages.subscriptions import SubscriptionsPage

logger = logging.getLogger(__name__)

# Selectors — tuned from discovery run (Vue 3 SPA + Tailwind + Cloudflare Turnstile).
SELECTORS = {
    "login": {
        "email": '#email',
        "password": '#password',
        "submit": 'button[type="submit"]',
    },
    "register": {
        "email": '#email',
        "password": '#password',
        "password_confirm": '#confirmPassword',
        "submit": 'button[type="submit"]',
    },
    "captcha": {
        "turnstile_wrapper": '.turnstile-wrapper',
        "turnstile_container": '.turnstile-container',
        "turnstile_response": 'input[name="cf-turnstile-response"]',
        "turnstile_iframe": 'iframe[src*="challenges.cloudflare"]',
    },
    "nav": {
        "console": 'button:has-text("Console")',
        "login_link": 'a[href="/login"]',
        "register_link": 'a[href="/register"]',
        "logout": 'button:has-text("Logout"), button:has-text("Sign out"), a[href*="logout"]',
        "model_market": 'a[href="/model"]',
    },
    "token_page": {
        "generate_btn": 'button:has-text("Generate"), button:has-text("Create"), button:has-text("New")',
        "token_display": 'code, pre, .token, input[readonly], .api-key, [data-token]',
        "token_name": 'input[name="name"], input[name="token_name"], input[placeholder*="name"]',
    },
    "funds": {
        "amount_input": 'input[name="amount"], input[type="number"], #amount',
        "submit": 'button[type="submit"]',
    },
}

# Turnstile captcha timeout/retry
TURNSTILE_TIMEOUT = 120  # seconds
TURNSTILE_POLL = 3       # seconds between checks


class StealthScraper:
    """
    Main scraper class for stealth SPA automation.
    Uses Camoufox for stealth browsing with anti-detection.
    """

    def __init__(self, config: Dict, auth_manager: AuthManager, headless: bool = True):
        self.config = config
        self.auth = auth_manager
        self.headless = headless
        self.base_url = config.get("base_url", "https://acme-api.example.com")
        self.stealth = config.get("stealth", {})
        self.min_delay = self.stealth.get("min_delay_seconds", 1)
        self.max_delay = self.stealth.get("max_delay_seconds", 3)
        self.browser = None
        self.page = None

        # Page modules — lazy init after browser start
        self._dashboard = None
        self._keys = None
        self._usage = None
        self._profile = None
        self._recharge = None
        self._redeem = None
        self._subscriptions = None

    # ── Page accessors ──────────────────────────────────────────────

    @property
    def dashboard(self) -> DashboardPage:
        if not self._dashboard:
            self._dashboard = DashboardPage(self)
        return self._dashboard

    @property
    def keys(self) -> KeysPage:
        if not self._keys:
            self._keys = KeysPage(self)
        return self._keys

    @property
    def usage_page(self) -> UsagePage:
        if not self._usage:
            self._usage = UsagePage(self)
        return self._usage

    @property
    def profile(self) -> ProfilePage:
        if not self._profile:
            self._profile = ProfilePage(self)
        return self._profile

    @property
    def recharge(self) -> RechargePage:
        if not self._recharge:
            self._recharge = RechargePage(self)
        return self._recharge

    @property
    def redeem(self) -> RedeemPage:
        if not self._redeem:
            self._redeem = RedeemPage(self)
        return self._redeem

    @property
    def subscriptions(self) -> SubscriptionsPage:
        if not self._subscriptions:
            self._subscriptions = SubscriptionsPage(self)
        return self._subscriptions

    # ── Browser lifecycle ──────────────────────────────────────────

    async def start(self, headless: Optional[bool] = None):
        """Launch Camoufox browser and create a page."""
        headless_mode = headless if headless is not None else self.headless
        try:
            import platform
            if platform.system() == "Linux" and headless:
                headless_mode = "virtual"
        except Exception:
            pass

        self.browser = await AsyncCamoufox(
            headless=headless_mode,
            humanize=True,
            i_know_what_im_doing=True,
            config={"forceScopeAccess": True},  # Required for captcha solving
            disable_coop=True,                   # Required for cross-origin iframe access
        ).__aenter__()
        self.page = await self.browser.new_page()

        # Restore cookies from saved session
        session = self.auth.load_session()
        if session and session.get("cookies"):
            try:
                await self.page.context.add_cookies(session["cookies"])
                logger.info("Session cookies restored")
            except Exception as e:
                logger.debug(f"Could not restore cookies: {e}")

        return self

    async def stop(self):
        """Close browser and save session."""
        if self.page:
            try:
                await self._save_cookies()
            except Exception:
                pass
        if self.browser:
            await self.browser.__aexit__(None, None, None)
            self.browser = None
            self.page = None

    async def __aenter__(self):
        await self.start()
        return self

    async def __aexit__(self, *args):
        await self.stop()

    # ── Navigation helpers ─────────────────────────────────────────

    async def _delay(self):
        """Random human-like delay."""
        await async_random_delay(self.min_delay, self.max_delay)

    async def _goto(self, url: str, wait_until: str = "domcontentloaded"):
        """Navigate to URL with stealth delay."""
        await self._delay()
        logger.debug(f"Navigating to {url}")
        await self.page.goto(url, wait_until=wait_until, timeout=60000)

    async def _get_html(self) -> str:
        """Get current page HTML content."""
        return await self.page.content()

    async def _save_cookies(self):
        """Save browser cookies to session file."""
        cookies = await self.page.context.cookies()
        session_data = {
            "cookies": cookies,
            "base_url": self.base_url,
        }
        self.auth.save_session(session_data)
        logger.debug("Cookies saved")

    async def _find_and_click(self, selectors: str, timeout: int = 5000) -> bool:
        """Try multiple selectors, click the first match."""
        for selector in selectors.split(", "):
            selector = selector.strip()
            try:
                elem = await self.page.wait_for_selector(selector, timeout=timeout)
                if elem:
                    await elem.click()
                    return True
            except Exception:
                continue
        return False

    async def _find_and_fill(self, selectors: str, value: str, timeout: int = 5000) -> bool:
        """Try multiple selectors, fill the first match."""
        for selector in selectors.split(", "):
            selector = selector.strip()
            try:
                elem = await self.page.wait_for_selector(selector, timeout=timeout)
                if elem:
                    await elem.fill(value)
                    return True
            except Exception:
                continue
        return False

    async def _wait_for_navigation(self, timeout: int = 15000):
        """Wait for page navigation/load after an action."""
        try:
            await self.page.wait_for_load_state("domcontentloaded", timeout=timeout)
        except Exception:
            await asyncio.sleep(2)

    async def _is_logged_in(self) -> bool:
        """Check if currently logged in by looking for authenticated indicators."""
        html = await self._get_html()
        lower = html.lower()
        # Logged in indicators
        logged_in = any(x in lower for x in [
            "logout", "sign out", "log out",
            "dashboard", "console", "my account",
        ])
        # Login page indicators (means NOT logged in)
        on_login = any(x in lower for x in [
            'href="/login"', 'href="/register"',
            "sign in", "create account",
        ])
        # If we see dashboard-like content without login form, we're logged in
        return logged_in and not on_login

    async def _solve_turnstile(self) -> bool:
        """
        Solve Cloudflare Turnstile captcha using camoufox-captcha.

        Returns True if solved (or no captcha found), False on failure.
        """
        logger.info("Checking for Cloudflare Turnstile captcha...")

        # Look for the turnstile container
        container = None
        for sel in [".turnstile-wrapper", ".turnstile-container", "[class*='turnstile']", "[class*='cf-turnstile']"]:
            try:
                container = await self.page.wait_for_selector(sel, timeout=5000)
                if container:
                    logger.debug(f"Turnstile found via {sel}")
                    break
            except Exception:
                continue

        if not container:
            logger.debug("No Turnstile captcha found — proceeding")
            return True

        logger.info("Turnstile detected — solving with camoufox-captcha...")

        try:
            success = await solve_captcha(
                container,
                captcha_type="cloudflare",
                challenge_type="turnstile",
            )
            if success:
                logger.info("Turnstile solved!")
                await asyncio.sleep(1)
                return True
            else:
                logger.warning("camoufox-captcha returned False — retrying...")
        except Exception as e:
            logger.warning(f"camoufox-captcha error: {e}")

        # Retry: try with the page directly
        try:
            logger.info("Retrying solve_captcha with page object...")
            success = await solve_captcha(
                self.page,
                captcha_type="cloudflare",
                challenge_type="turnstile",
            )
            if success:
                logger.info("Turnstile solved on retry!")
                await asyncio.sleep(1)
                return True
        except Exception as e:
            logger.warning(f"Retry failed: {e}")

        # Last resort: wait and check if it solved itself
        logger.info("Waiting for Turnstile to self-resolve...")
        for _ in range(20):
            try:
                response = await self.page.evaluate(
                    'document.querySelector(\'input[name="cf-turnstile-response"]\')?.value || ""'
                )
                if response and len(response) > 10:
                    logger.info("Turnstile resolved!")
                    return True
            except Exception:
                pass
            await asyncio.sleep(TURNSTILE_POLL)

        logger.error("Turnstile captcha could not be solved")
        return False

    # ── Discovery ──────────────────────────────────────────────────

    async def discover(self, url: Optional[str] = None, save_html: bool = True) -> Dict:
        """
        Navigate to a page and capture its structure.
        Used to map the SPA before implementing specific flows.

        Returns dict with url, title, links, forms, html_file.
        """
        target = url or self.base_url
        await self._goto(target)
        await asyncio.sleep(3)  # Let SPA render

        html = await self._get_html()
        soup = parse_html(html)
        title = soup.title.string if soup.title else "N/A"

        # Extract all links
        links = []
        for a in soup.find_all("a", href=True):
            links.append({
                "text": extract_text(a) or "",
                "href": a["href"],
            })

        # Extract all forms
        forms = []
        for form in soup.find_all("form"):
            inputs = []
            for inp in form.find_all(["input", "select", "textarea"]):
                inputs.append({
                    "tag": inp.name,
                    "type": inp.get("type", ""),
                    "name": inp.get("name", ""),
                    "id": inp.get("id", ""),
                    "placeholder": inp.get("placeholder", ""),
                })
            forms.append({
                "action": form.get("action", ""),
                "method": form.get("method", ""),
                "inputs": inputs,
            })

        # Extract buttons
        buttons = []
        for btn in soup.find_all("button"):
            buttons.append({
                "text": extract_text(btn) or "",
                "type": btn.get("type", ""),
                "id": btn.get("id", ""),
            })

        result = {
            "url": target,
            "title": title,
            "links": links,
            "forms": forms,
            "buttons": buttons,
            "logged_in": await self._is_logged_in(),
        }

        if save_html:
            out_dir = Path("data/discovery")
            out_dir.mkdir(parents=True, exist_ok=True)
            slug = target.replace("https://", "").replace("http://", "").replace("/", "_").replace(":", "_")
            html_path = out_dir / f"{slug}.html"
            html_path.write_text(html, encoding="utf-8")
            result["html_file"] = str(html_path)
            logger.info(f"HTML saved to {html_path}")

        return result

    async def discover_site(self) -> List[Dict]:
        """
        Discover multiple key pages on the site.
        Returns list of discovery results.
        """
        pages_to_check = [
            self.base_url,
            f"{self.base_url}/login",
            f"{self.base_url}/register",
            f"{self.base_url}/signup",
            f"{self.base_url}/sign-in",
            f"{self.base_url}/dashboard",
            f"{self.base_url}/api",
            f"{self.base_url}/tokens",
            f"{self.base_url}/account",
            f"{self.base_url}/pricing",
            f"{self.base_url}/docs",
        ]

        results = []
        for page_url in pages_to_check:
            try:
                logger.info(f"Discovering: {page_url}")
                result = await self.discover(page_url)
                results.append(result)
                logger.info(f"  Title: {result['title']} | Links: {len(result['links'])} | Forms: {len(result['forms'])} | Buttons: {len(result['buttons'])}")
            except Exception as e:
                logger.warning(f"  Failed: {e}")
                results.append({"url": page_url, "error": str(e)})

        return results

    async def explore(self, email: str, password: str) -> List[Dict]:
        """
        Authenticated exploration: login then crawl all reachable pages.
        Discovers the real SPA structure post-login.

        Returns list of page discovery results.
        """
        logger.info("Starting authenticated exploration...")

        # Step 1: Login
        ok = await self.login(email, password)
        if not ok:
            logger.error("Cannot explore — login failed")
            return []

        out_dir = Path("data/discovery/auth")
        out_dir.mkdir(parents=True, exist_ok=True)

        visited = set()
        results = []
        to_visit = set()

        # Step 2: Capture current page (dashboard)
        dashboard_result = await self._capture_page(self.page.url, out_dir, visited)
        if dashboard_result:
            results.append(dashboard_result)
            # Collect links from dashboard
            for link in dashboard_result.get("links", []):
                href = link.get("href", "")
                if self._is_internal_link(href):
                    to_visit.add(self._normalize_url(href))

        # Step 3: Also try common authenticated paths
        common_paths = [
            "/dashboard", "/console", "/tokens", "/api-tokens",
            "/account", "/profile", "/settings", "/billing",
            "/usage", "/models", "/model", "/docs", "/playground",
            "/topup", "/top-up", "/credits", "/keys", "/api-keys",
            "/chat", "/logs", "/history", "/admin",
        ]
        for path in common_paths:
            to_visit.add(f"{self.base_url}{path}")

        # Step 4: Crawl all discovered + common pages
        for url in sorted(to_visit):
            if url in visited:
                continue
            try:
                result = await self._capture_page(url, out_dir, visited)
                if result:
                    results.append(result)
                    # Discover more links
                    for link in result.get("links", []):
                        href = link.get("href", "")
                        if self._is_internal_link(href):
                            new_url = self._normalize_url(href)
                            if new_url not in visited:
                                to_visit.add(new_url)
            except Exception as e:
                logger.debug(f"Failed to capture {url}: {e}")

        # Step 5: Check for nav/sidebar links via JS (Vue router links)
        try:
            js_links = await self.page.evaluate("""
                () => {
                    const links = [];
                    document.querySelectorAll('a[href], [data-href], [onclick]').forEach(el => {
                        const href = el.getAttribute('href') || el.dataset.href || '';
                        if (href && href.startsWith('/') && !href.startsWith('//')) {
                            links.push(href);
                        }
                    });
                    // Also check Vue router if available
                    if (window.__vue_app__ || document.querySelector('[data-v-app]')) {
                        document.querySelectorAll('[class*="nav"], [class*="sidebar"], [class*="menu"]').forEach(nav => {
                            nav.querySelectorAll('a, button, [role="link"]').forEach(el => {
                                const href = el.getAttribute('href') || '';
                                if (href && href.startsWith('/')) links.push(href);
                            });
                        });
                    }
                    return [...new Set(links)];
                }
            """)
            for href in js_links:
                url = self._normalize_url(href)
                if url not in visited:
                    try:
                        result = await self._capture_page(url, out_dir, visited)
                        if result:
                            results.append(result)
                    except Exception:
                        pass
        except Exception as e:
            logger.debug(f"JS link extraction failed: {e}")

        logger.info(f"Exploration complete: {len(results)} pages captured")
        return results

    async def _capture_page(self, url: str, out_dir: Path, visited: set) -> Optional[Dict]:
        """Navigate to a page, capture its structure, save HTML."""
        if url in visited:
            return None
        visited.add(url)

        await self._goto(url)
        await asyncio.sleep(2)

        # Check if we got redirected to login (session expired)
        current = self.page.url
        if "/login" in current and "/login" not in url:
            logger.debug(f"Redirected to login from {url} — skipping")
            return None

        html = await self._get_html()
        soup = parse_html(html)
        title = soup.title.string if soup.title else "N/A"

        # Extract links
        links = []
        for a in soup.find_all("a", href=True):
            links.append({"text": extract_text(a) or "", "href": a["href"]})

        # Extract forms
        forms = []
        for form in soup.find_all("form"):
            inputs = []
            for inp in form.find_all(["input", "select", "textarea"]):
                inputs.append({
                    "tag": inp.name,
                    "type": inp.get("type", ""),
                    "name": inp.get("name", ""),
                    "id": inp.get("id", ""),
                    "placeholder": inp.get("placeholder", ""),
                    "class": " ".join(inp.get("class", [])),
                })
            forms.append({
                "action": form.get("action", ""),
                "method": form.get("method", ""),
                "inputs": inputs,
            })

        # Extract buttons
        buttons = []
        for btn in soup.find_all("button"):
            buttons.append({
                "text": extract_text(btn) or "",
                "type": btn.get("type", ""),
                "id": btn.get("id", ""),
                "class": " ".join(btn.get("class", [])),
            })

        # Extract nav structure
        nav_items = []
        for nav in soup.select('nav, [class*="sidebar"], [class*="nav-"], [role="navigation"]'):
            for item in nav.find_all(["a", "button"]):
                nav_items.append({
                    "text": extract_text(item) or "",
                    "href": item.get("href", ""),
                    "tag": item.name,
                })

        # Extract key visible text sections
        sections = []
        for heading in soup.find_all(["h1", "h2", "h3"]):
            sections.append({
                "level": heading.name,
                "text": extract_text(heading) or "",
            })

        # Save HTML
        slug = url.replace("https://", "").replace("http://", "").replace("/", "_").replace(":", "_")
        html_path = out_dir / f"{slug}.html"
        html_path.write_text(html, encoding="utf-8")

        result = {
            "url": url,
            "final_url": current,
            "title": title,
            "links": links,
            "forms": forms,
            "buttons": buttons,
            "nav_items": nav_items,
            "sections": sections,
            "html_file": str(html_path),
        }

        logger.info(f"  {url} -> {title} | nav:{len(nav_items)} links:{len(links)} forms:{len(forms)} btns:{len(buttons)} headings:{len(sections)}")
        return result

    def _is_internal_link(self, href: str) -> bool:
        """Check if a link is internal to the site."""
        if not href:
            return False
        if href.startswith("/") and not href.startswith("//"):
            return True
        if self.base_url in href:
            return True
        if "acme-api.example.com" in href:
            return True
        return False

    def _normalize_url(self, href: str) -> str:
        """Normalize a link to a full URL."""
        if href.startswith("http"):
            return href.split("?")[0].split("#")[0].rstrip("/")
        if href.startswith("/"):
            return f"{self.base_url}{href}".split("?")[0].split("#")[0].rstrip("/")
        return href

    async def navigate_to(self, path: str) -> Dict:
        """
        Navigate to a specific path and return page info.
        Useful for interactive browsing.
        """
        url = path if path.startswith("http") else f"{self.base_url}{path}"
        await self._goto(url)
        await asyncio.sleep(2)

        html = await self._get_html()
        soup = parse_html(html)

        return {
            "url": self.page.url,
            "title": soup.title.string if soup.title else "N/A",
            "html": html,
            "soup": soup,
        }

    async def get_page_data(self) -> Dict:
        """
        Extract structured data from the current page.
        Works on any page — returns all visible text, tables, forms, etc.
        """
        html = await self._get_html()
        soup = parse_html(html)

        data = {
            "url": self.page.url,
            "title": soup.title.string if soup.title else "N/A",
        }

        # Tables
        tables = []
        for table in soup.find_all("table"):
            rows = []
            for tr in table.find_all("tr"):
                cells = [extract_text(td) or "" for td in tr.find_all(["td", "th"])]
                if any(cells):
                    rows.append(cells)
            if rows:
                tables.append(rows)
        if tables:
            data["tables"] = tables

        # Key-value pairs (dt/dd, label/span, etc.)
        kv = {}
        for dt in soup.find_all("dt"):
            dd = dt.find_next_sibling("dd")
            if dd:
                k, v = extract_text(dt), extract_text(dd)
                if k and v:
                    kv[k] = v
        for label in soup.find_all("label"):
            sib = label.find_next_sibling(["input", "span", "div", "p", "select"])
            if sib:
                k = extract_text(label)
                v = sib.get("value") or extract_text(sib)
                if k and v:
                    kv[k.rstrip(":")] = v
        if kv:
            data["key_values"] = kv

        # Cards / stat blocks
        stats = {}
        for card in soup.select('[class*="card"], [class*="stat"], [class*="metric"]'):
            heading = card.select_one("h2, h3, h4, strong, .title, .label")
            value = card.select_one(".value, .count, .number, p, span")
            if heading and value:
                h_text = extract_text(heading)
                v_text = extract_text(value)
                if h_text and v_text and h_text != v_text:
                    stats[h_text] = v_text
        if stats:
            data["stats"] = stats

        # Headings
        headings = []
        for h in soup.find_all(["h1", "h2", "h3", "h4"]):
            text = extract_text(h)
            if text:
                headings.append(f"[{h.name}] {text}")
        if headings:
            data["headings"] = headings

        # Visible text blocks (paragraphs)
        paragraphs = []
        for p in soup.find_all("p"):
            text = extract_text(p)
            if text and len(text) > 10:
                paragraphs.append(text)
        if paragraphs:
            data["text"] = paragraphs[:20]

        return data

    # ── Auth flows ─────────────────────────────────────────────────

    async def login(self, email: str, password: str) -> bool:
        """
        Login to target platform (Vue 3 SPA + Turnstile captcha).

        Returns True if login successful.
        """
        logger.info("Starting login flow...")

        # Navigate to login page
        await self._goto(f"{self.base_url}/login")
        await asyncio.sleep(2)

        # Fill email (#email)
        filled_email = await self._find_and_fill(SELECTORS["login"]["email"], email)
        if not filled_email:
            logger.error("Could not find email field (#email)")
            return False
        logger.debug("Email filled")

        await self._delay()

        # Fill password (#password)
        filled_pw = await self._find_and_fill(SELECTORS["login"]["password"], password)
        if not filled_pw:
            logger.error("Could not find password field (#password)")
            return False
        logger.debug("Password filled")

        await self._delay()

        # Wait for Turnstile captcha to be solved
        captcha_solved = await self._solve_turnstile()
        if not captcha_solved:
            logger.error("Turnstile captcha not solved — try with --visible for manual solve")
            return False

        # Click submit button
        clicked = await self._find_and_click(SELECTORS["login"]["submit"])
        if not clicked:
            await self.page.keyboard.press("Enter")
        logger.debug("Form submitted")

        # Wait for response — Vue SPA might not navigate, just re-render
        await asyncio.sleep(3)

        # Check current URL — successful login likely redirects to /dashboard or /console
        url = self.page.url
        if any(x in url for x in ["/dashboard", "/console", "/home"]):
            await self._save_cookies()
            logger.info(f"Login successful — redirected to {url}")
            return True

        # Check page content
        if await self._is_logged_in():
            await self._save_cookies()
            logger.info("Login successful")
            return True

        # Check for error messages
        html = await self._get_html()
        soup = parse_html(html)
        for sel in [".error", ".alert", '[role="alert"]', ".text-red", ".text-danger"]:
            err = soup.select_one(sel)
            if err:
                msg = extract_text(err)
                if msg:
                    logger.error(f"Login error: {msg}")
                    return False

        # Check if still on login page
        if "/login" in self.page.url:
            logger.error("Still on login page — credentials may be wrong")
            return False

        logger.warning("Login status uncertain — saving cookies optimistically")
        await self._save_cookies()
        return True

    async def register(self, email: str, password: str, username: Optional[str] = None) -> bool:
        """
        Create a new account on target platform.
        Form: email + password + confirmPassword + Turnstile captcha.

        Returns True if registration successful.
        """
        logger.info("Starting registration flow...")

        # Navigate to register page
        await self._goto(f"{self.base_url}/register")
        await asyncio.sleep(2)

        # Fill email (#email)
        filled_email = await self._find_and_fill(SELECTORS["register"]["email"], email)
        if not filled_email:
            logger.error("Could not find email field (#email)")
            return False
        logger.debug("Email filled")

        await self._delay()

        # Fill password (#password)
        filled_pw = await self._find_and_fill(SELECTORS["register"]["password"], password)
        if not filled_pw:
            logger.error("Could not find password field (#password)")
            return False
        logger.debug("Password filled")

        await self._delay()

        # Fill confirm password (#confirmPassword)
        filled_confirm = await self._find_and_fill(SELECTORS["register"]["password_confirm"], password)
        if not filled_confirm:
            logger.error("Could not find confirm password field (#confirmPassword)")
            return False
        logger.debug("Confirm password filled")

        await self._delay()

        # Wait for Turnstile captcha
        captcha_solved = await self._solve_turnstile()
        if not captcha_solved:
            logger.error("Turnstile captcha not solved — try with --visible for manual solve")
            return False

        # Submit
        clicked = await self._find_and_click(SELECTORS["register"]["submit"])
        if not clicked:
            await self.page.keyboard.press("Enter")
        logger.debug("Form submitted")

        # Wait for response
        await asyncio.sleep(3)

        # Check URL — success likely redirects away from /register
        url = self.page.url
        if "/register" not in url and "/signup" not in url:
            await self._save_cookies()
            logger.info(f"Registration successful — redirected to {url}")
            return True

        # Check page content for success indicators
        html = await self._get_html()
        lower = html.lower()

        if any(x in lower for x in ["dashboard", "console", "welcome", "account created", "verify", "check your email"]):
            await self._save_cookies()
            logger.info("Registration successful")
            return True

        # Check for errors
        soup = parse_html(html)
        for sel in [".error", ".alert", '[role="alert"]', ".text-red", ".text-danger"]:
            err = soup.select_one(sel)
            if err:
                msg = extract_text(err)
                if msg:
                    logger.error(f"Registration error: {msg}")
                    return False

        logger.warning("Registration status uncertain — may have succeeded")
        return False

    async def logout(self) -> bool:
        """Logout from target platform."""
        logger.info("Logging out...")

        clicked = await self._find_and_click(SELECTORS["nav"]["logout"], timeout=5000)

        if not clicked:
            # Try navigating to /logout directly
            try:
                await self._goto(f"{self.base_url}/logout")
            except Exception:
                pass

        await asyncio.sleep(2)
        self.auth.clear_session()
        logger.info("Logged out and session cleared")
        return True

    # ── Account info ───────────────────────────────────────────────

    async def get_account_info(self) -> Optional[Dict]:
        """
        Scrape account information page.

        Returns dict with available account fields.
        """
        logger.info("Fetching account info...")

        # Try multiple paths
        for path in ["/account", "/profile", "/settings", "/dashboard"]:
            try:
                await self._goto(f"{self.base_url}{path}")
                await asyncio.sleep(2)

                html = await self._get_html()
                lower = html.lower()

                # Check if we're on an account-like page
                if any(x in lower for x in ["email", "username", "account", "profile"]):
                    break
            except Exception:
                continue

        html = await self._get_html()
        soup = parse_html(html)

        info = {}

        # Extract email
        email_elem = soup.select_one('input[name="email"], [data-email], .email')
        if email_elem:
            info["email"] = email_elem.get("value") or extract_text(email_elem) or ""

        # Extract username/name
        name_elem = soup.select_one('input[name="username"], input[name="name"], [data-username], .username, .name')
        if name_elem:
            info["username"] = name_elem.get("value") or extract_text(name_elem) or ""

        # Extract balance/credits
        for sel in [".balance", ".credits", ".credit-balance", '[data-balance]', '[data-credits]']:
            bal_elem = soup.select_one(sel)
            if bal_elem:
                text = extract_text(bal_elem)
                if text:
                    info["balance"] = text
                    price = clean_price(text)
                    if price is not None:
                        info["balance_value"] = price
                break

        # Extract plan/tier
        for sel in [".plan", ".tier", ".subscription", '[data-plan]']:
            plan_elem = soup.select_one(sel)
            if plan_elem:
                info["plan"] = extract_text(plan_elem)
                break

        # Grab all key-value pairs from common patterns (dt/dd, label/value, th/td)
        for dt in soup.find_all("dt"):
            dd = dt.find_next_sibling("dd")
            if dd:
                key = extract_text(dt)
                val = extract_text(dd)
                if key and val:
                    info[key.lower().replace(" ", "_")] = val

        for label in soup.find_all("label"):
            sibling = label.find_next_sibling(["input", "span", "div", "p"])
            if sibling:
                key = extract_text(label)
                val = sibling.get("value") or extract_text(sibling)
                if key and val:
                    info[key.lower().replace(" ", "_").rstrip(":")] = val

        if not info:
            logger.warning("Could not extract account info — page structure not recognized")

        return info or None

    # ── Token management ───────────────────────────────────────────

    async def generate_api_token(self, token_name: str = "default") -> Optional[str]:
        """
        Navigate to API settings and generate a new token.

        Returns the token string or None.
        """
        logger.info("Generating API token...")

        # Navigate to token/API page
        for path in ["/tokens", "/api-tokens", "/api/tokens", "/settings/tokens", "/settings/api", "/dashboard/api"]:
            try:
                await self._goto(f"{self.base_url}{path}")
                await asyncio.sleep(2)
                html = await self._get_html()
                if any(x in html.lower() for x in ["token", "api key", "generate", "create"]):
                    break
            except Exception:
                continue

        # Fill token name if field exists
        await self._find_and_fill(SELECTORS["token_page"]["token_name"], token_name, timeout=3000)
        await self._delay()

        # Click generate button
        clicked = await self._find_and_click(SELECTORS["token_page"]["generate_btn"])
        if not clicked:
            logger.error("Could not find generate button")
            return None

        await asyncio.sleep(3)

        # Look for the generated token
        html = await self._get_html()
        soup = parse_html(html)

        token = None

        # Try common token display patterns
        for selector in SELECTORS["token_page"]["token_display"].split(", "):
            selector = selector.strip()
            for elem in soup.select(selector):
                text = extract_text(elem) or elem.get("value", "")
                # Tokens are typically long alphanumeric strings
                if text and len(text) >= 20 and text.replace("-", "").replace("_", "").isalnum():
                    token = text
                    break
            if token:
                break

        # Also check for modal/dialog that may have appeared
        for modal in soup.select(".modal, [role='dialog'], .dialog, .popup"):
            for elem in modal.select("code, pre, input[readonly], .token"):
                text = extract_text(elem) or elem.get("value", "")
                if text and len(text) >= 20:
                    token = text
                    break

        if token:
            self.auth.save_token(token, token_name)
            logger.info(f"Token generated and saved as '{token_name}'")
            return token

        logger.warning("Could not capture generated token — check the page manually")
        return None

    async def get_token_usage(self) -> Optional[Dict]:
        """
        Scrape token usage / consumption statistics.

        Returns dict with usage info.
        """
        logger.info("Fetching token usage...")

        for path in ["/usage", "/tokens/usage", "/dashboard/usage", "/api/usage", "/billing", "/consumption"]:
            try:
                await self._goto(f"{self.base_url}{path}")
                await asyncio.sleep(2)
                html = await self._get_html()
                if any(x in html.lower() for x in ["usage", "consumption", "tokens used", "requests"]):
                    break
            except Exception:
                continue

        html = await self._get_html()
        soup = parse_html(html)

        usage = {}

        # Look for common usage display patterns
        # Key-value in tables
        for row in soup.select("tr"):
            cells = row.find_all(["td", "th"])
            if len(cells) >= 2:
                key = extract_text(cells[0])
                val = extract_text(cells[1])
                if key and val:
                    usage[key.lower().replace(" ", "_")] = val

        # Key-value in definition lists
        for dt in soup.find_all("dt"):
            dd = dt.find_next_sibling("dd")
            if dd:
                key = extract_text(dt)
                val = extract_text(dd)
                if key and val:
                    usage[key.lower().replace(" ", "_")] = val

        # Stats cards pattern
        for card in soup.select(".stat, .card, .metric, .usage-stat, [data-stat]"):
            label_elem = card.select_one(".label, .title, .name, h3, h4, dt, small")
            value_elem = card.select_one(".value, .count, .number, h2, dd, strong, .stat-value")
            if label_elem and value_elem:
                key = extract_text(label_elem)
                val = extract_text(value_elem)
                if key and val:
                    usage[key.lower().replace(" ", "_")] = val

        if not usage:
            logger.warning("Could not extract usage data — page structure not recognized")

        return usage or None

    # ── Funds ──────────────────────────────────────────────────────

    async def add_funds(self, amount: float) -> bool:
        """
        Navigate to billing page and add funds.

        Returns True if submission was successful (doesn't guarantee payment processed).
        """
        logger.info(f"Adding ${amount} to account...")

        for path in ["/billing", "/add-funds", "/credits", "/dashboard/billing", "/account/billing", "/payment"]:
            try:
                await self._goto(f"{self.base_url}{path}")
                await asyncio.sleep(2)
                html = await self._get_html()
                if any(x in html.lower() for x in ["add fund", "credit", "billing", "payment", "amount"]):
                    break
            except Exception:
                continue

        # Fill amount
        filled = await self._find_and_fill(SELECTORS["funds"]["amount_input"], str(amount))
        if not filled:
            logger.error("Could not find amount input field")
            return False

        await self._delay()

        # Submit
        clicked = await self._find_and_click(SELECTORS["funds"]["submit"])
        if not clicked:
            logger.error("Could not find submit button")
            return False

        await self._wait_for_navigation()
        await asyncio.sleep(3)

        # Check result
        html = await self._get_html()
        lower = html.lower()

        if any(x in lower for x in ["success", "payment", "confirmed", "receipt", "thank"]):
            logger.info(f"Funds added successfully: ${amount}")
            return True

        logger.warning("Funds submission completed but could not confirm success")
        return True  # Optimistic — form was submitted
