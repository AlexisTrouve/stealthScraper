#!/usr/bin/env python3
"""
stealthScraper - Stealth SPA scraper and API client
Main entry point for CLI commands.
"""

import asyncio
import json
import logging
import sys
from pathlib import Path

import click

from src.auth import AuthManager
from src.scraper import StealthScraper
from src.api_client import StealthAPIClient
from src.tempmail import TempMail

logger = logging.getLogger("stealthScraper")


def setup_logging(debug: bool = False):
    level = logging.DEBUG if debug else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


def load_config() -> dict:
    config_path = Path("config.json")
    if not config_path.exists():
        click.echo("Error: config.json not found. Copy config.example.json to config.json and fill it in.")
        sys.exit(1)
    with open(config_path, encoding="utf-8") as f:
        return json.load(f)


def get_auth(config: dict) -> AuthManager:
    return AuthManager(
        session_file=config.get("session_file", "data/sessions.json"),
        tokens_file=config.get("tokens_file", "data/tokens.json"),
    )


def _safe_echo(text: str):
    """Echo text with fallback encoding for Windows console."""
    try:
        click.echo(text)
    except UnicodeEncodeError:
        click.echo(text.encode("ascii", "replace").decode("ascii"))


def _print_dict(data: dict, indent: int = 2):
    """Pretty-print a dict with safe encoding."""
    prefix = " " * indent
    for k, v in data.items():
        if isinstance(v, list):
            _safe_echo(f"{prefix}{k}:")
            for item in v:
                if isinstance(item, dict):
                    for ik, iv in item.items():
                        _safe_echo(f"{prefix}  {ik}: {iv}")
                    _safe_echo(f"{prefix}  ---")
                else:
                    _safe_echo(f"{prefix}  - {item}")
        elif isinstance(v, dict):
            _safe_echo(f"{prefix}{k}:")
            _print_dict(v, indent + 2)
        else:
            _safe_echo(f"{prefix}{k}: {v}")


# Helper: login + run action
async def _login_and_run(config, auth, visible, action):
    """Login then execute an action with the scraper."""
    email = config.get("email")
    password = config.get("password")
    if not email or not password:
        click.echo("Error: email and password required in config.json")
        sys.exit(1)

    async with StealthScraper(config, auth, headless=not visible) as s:
        ok = await s.login(email, password)
        if not ok:
            click.echo("Login failed")
            sys.exit(1)
        return await action(s)


# ── CLI root ───────────────────────────────────────────────────────

NO_CONFIG_COMMANDS = {"tempmail"}


@click.group()
@click.option("--debug", is_flag=True, help="Enable debug logging")
@click.pass_context
def cli(ctx, debug):
    """stealthScraper - Stealth SPA scraper and API client"""
    setup_logging(debug)
    ctx.ensure_object(dict)
    ctx.obj["DEBUG"] = debug

    invoked = ctx.invoked_subcommand
    if invoked not in NO_CONFIG_COMMANDS:
        ctx.obj["CONFIG"] = load_config()


# ── Discover (unauthenticated) ────────────────────────────────────

@cli.command()
@click.option("--url", default=None, help="Specific URL to discover (default: all key pages)")
@click.option("--visible", is_flag=True, help="Show browser window")
@click.pass_context
def discover(ctx, url, visible):
    """Discover site structure (unauthenticated). Run 'explore' for authenticated."""
    config = ctx.obj["CONFIG"]
    auth = get_auth(config)

    async def _run():
        async with StealthScraper(config, auth, headless=not visible) as s:
            if url:
                result = await s.discover(url)
                _print_discovery([result])
            else:
                results = await s.discover_site()
                _print_discovery(results)

    asyncio.run(_run())


def _print_discovery(results):
    for r in results:
        if "error" in r:
            _safe_echo(f"\n  {r['url']} -> ERROR: {r['error']}")
            continue
        _safe_echo(f"\n  {r['url']}")
        _safe_echo(f"    Title:   {r.get('title', 'N/A')}")
        _safe_echo(f"    Links:   {len(r.get('links', []))}")
        _safe_echo(f"    Forms:   {len(r.get('forms', []))}")
        _safe_echo(f"    Buttons: {len(r.get('buttons', []))}")
        _safe_echo(f"    Logged:  {r.get('logged_in', '?')}")
        if r.get("html_file"):
            _safe_echo(f"    HTML:    {r['html_file']}")
        for form in r.get("forms", []):
            _safe_echo(f"    Form: action={form['action']} method={form['method']}")
            for inp in form["inputs"]:
                _safe_echo(f"      <{inp['tag']}> type={inp['type']} name={inp['name']} id={inp['id']} placeholder={inp['placeholder']}")
        for btn in r.get("buttons", []):
            _safe_echo(f"    Button: '{btn['text']}' type={btn['type']} id={btn['id']}")


# ── Explore (authenticated discovery) ─────────────────────────────

@cli.command()
@click.option("--visible", is_flag=True, help="Show browser window")
@click.pass_context
def explore(ctx, visible):
    """Login then crawl all pages to map the authenticated SPA structure."""
    config = ctx.obj["CONFIG"]
    auth = get_auth(config)
    email = config.get("email")
    password = config.get("password")

    if not email or not password:
        click.echo("Error: email and password required in config.json")
        sys.exit(1)

    async def _run():
        async with StealthScraper(config, auth, headless=not visible) as s:
            results = await s.explore(email, password)

            if not results:
                click.echo("Exploration failed — no pages captured")
                sys.exit(1)

            click.echo(f"\n{'='*60}")
            click.echo(f"  Exploration complete: {len(results)} pages")
            click.echo(f"{'='*60}")

            for r in results:
                _safe_echo(f"\n  {r['url']}")
                if r.get("final_url") != r.get("url"):
                    _safe_echo(f"    -> redirected to: {r['final_url']}")
                _safe_echo(f"    Title:    {r.get('title', 'N/A')}")
                _safe_echo(f"    Nav:      {len(r.get('nav_items', []))}")
                _safe_echo(f"    Links:    {len(r.get('links', []))}")
                _safe_echo(f"    Forms:    {len(r.get('forms', []))}")
                _safe_echo(f"    Buttons:  {len(r.get('buttons', []))}")
                _safe_echo(f"    Headings: {len(r.get('sections', []))}")
                if r.get("html_file"):
                    _safe_echo(f"    HTML:     {r['html_file']}")

                for nav in r.get("nav_items", []):
                    _safe_echo(f"      [{nav['tag']}] {nav['text']} -> {nav['href']}")
                for sec in r.get("sections", []):
                    _safe_echo(f"      [{sec['level']}] {sec['text']}")
                for form in r.get("forms", []):
                    _safe_echo(f"    Form: action={form['action']} method={form['method']}")
                    for inp in form["inputs"]:
                        _safe_echo(f"      <{inp['tag']}> type={inp['type']} name={inp['name']} id={inp['id']} class={inp.get('class', '')}")
                for btn in r.get("buttons", []):
                    _safe_echo(f"    Btn: '{btn['text']}' type={btn['type']} id={btn['id']}")

            summary_path = Path("data/discovery/auth/summary.json")
            summary_path.parent.mkdir(parents=True, exist_ok=True)
            summary_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
            click.echo(f"\nSummary saved to {summary_path}")

    asyncio.run(_run())


# ── Browse (navigate specific page) ──────────────────────────────

@cli.command()
@click.argument("path")
@click.option("--visible", is_flag=True, help="Show browser window")
@click.pass_context
def browse(ctx, path, visible):
    """Navigate to a specific page and show its content. Example: browse /dashboard"""
    config = ctx.obj["CONFIG"]
    auth = get_auth(config)

    async def action(s):
        page_info = await s.navigate_to(path)
        click.echo(f"\nURL:   {page_info['url']}")
        click.echo(f"Title: {page_info['title']}")

        data = await s.get_page_data()

        if data.get("headings"):
            click.echo("\nHeadings:")
            for h in data["headings"]:
                _safe_echo(f"  {h}")
        if data.get("stats"):
            click.echo("\nStats:")
            _print_dict(data["stats"])
        if data.get("key_values"):
            click.echo("\nData:")
            _print_dict(data["key_values"])
        if data.get("tables"):
            click.echo("\nTables:")
            for i, table in enumerate(data["tables"]):
                click.echo(f"  Table {i+1}:")
                for row in table:
                    _safe_echo(f"    {' | '.join(row)}")
        if data.get("text"):
            click.echo("\nText:")
            for p in data["text"][:10]:
                _safe_echo(f"  {p}")

        out_dir = Path("data/discovery/auth")
        out_dir.mkdir(parents=True, exist_ok=True)
        slug = path.lstrip("/").replace("/", "_") or "root"
        html_path = out_dir / f"browse_{slug}.html"
        html_path.write_text(page_info["html"], encoding="utf-8")
        click.echo(f"\nHTML saved to {html_path}")

    asyncio.run(_login_and_run(config, auth, visible, action))


# ── Login / Logout ────────────────────────────────────────────────

@cli.command()
@click.option("--email", default=None, help="Email override (default: config)")
@click.option("--password", default=None, help="Password override (default: config)")
@click.option("--visible", is_flag=True, help="Show browser window")
@click.pass_context
def login(ctx, email, password, visible):
    """Login to target platform"""
    config = ctx.obj["CONFIG"]
    auth = get_auth(config)
    email = email or config.get("email")
    password = password or config.get("password")

    if not email or not password:
        click.echo("Error: email and password required (via --email/--password or config.json)")
        sys.exit(1)

    async def _run():
        async with StealthScraper(config, auth, headless=not visible) as s:
            ok = await s.login(email, password)
            if ok:
                click.echo("Login successful")
            else:
                click.echo("Login failed")
                sys.exit(1)

    asyncio.run(_run())


@cli.command()
@click.option("--visible", is_flag=True, help="Show browser window")
@click.pass_context
def logout(ctx, visible):
    """Logout from target platform"""
    config = ctx.obj["CONFIG"]
    auth = get_auth(config)

    async def _run():
        async with StealthScraper(config, auth, headless=not visible) as s:
            await s.logout()
            click.echo("Logged out")

    asyncio.run(_run())


# ── Register ──────────────────────────────────────────────────────

@cli.command()
@click.option("--email", default=None, help="Account email (omit with --tempmail)")
@click.option("--password", default=None, help="Account password (auto-generated with --tempmail)")
@click.option("--username", default=None, help="Username (optional)")
@click.option("--visible", is_flag=True, help="Show browser window")
@click.option("--tempmail", is_flag=True, help="Generate a disposable email via mail.tm")
@click.option("--verify/--no-verify", default=True, help="Wait for verification email (with --tempmail)")
@click.pass_context
def register(ctx, email, password, username, visible, tempmail, verify):
    """Create a new account on target platform"""
    config = ctx.obj["CONFIG"]
    auth = get_auth(config)

    if not tempmail and not email:
        click.echo("Error: --email required (or use --tempmail for disposable email)")
        sys.exit(1)

    async def _run():
        temp = None
        reg_email = email
        reg_password = password

        if tempmail:
            temp = TempMail()
            await temp.__aenter__()
            try:
                creds = await temp.create_account()
                reg_email = creds["address"]
                reg_password = reg_password or creds["password"]
                click.echo(f"Temp email: {reg_email}")
            except Exception as e:
                click.echo(f"Temp email creation failed: {e}")
                sys.exit(1)

        if not reg_password:
            click.echo("Error: --password required (or use --tempmail)")
            sys.exit(1)

        try:
            async with StealthScraper(config, auth, headless=not visible) as s:
                ok = await s.register(reg_email, reg_password, username)
                if ok:
                    click.echo("Registration submitted")
                else:
                    click.echo("Registration failed")
                    sys.exit(1)

                if tempmail and temp and verify:
                    click.echo("Waiting for verification email...")
                    link = await temp.extract_verification_link(timeout=120)
                    if link:
                        click.echo(f"Verification link: {link}")
                        await s._goto(link)
                        await asyncio.sleep(3)
                        click.echo("Verification link visited")
                    else:
                        click.echo("No verification email received (timeout)")

                creds_file = Path("data/account.json")
                creds_file.parent.mkdir(parents=True, exist_ok=True)
                creds_file.write_text(json.dumps({
                    "email": reg_email,
                    "password": reg_password,
                    "tempmail": tempmail,
                }, indent=2), encoding="utf-8")
                click.echo(f"Credentials saved to {creds_file}")

        finally:
            if temp:
                await temp.__aexit__(None, None, None)

    asyncio.run(_run())


# ══════════════════════════════════════════════════════════════════
# PAGE COMMANDS — use real selectors from authenticated discovery
# ══════════════════════════════════════════════════════════════════


# ── Dashboard ─────────────────────────────────────────────────────

@cli.command()
@click.option("--visible", is_flag=True, help="Show browser window")
@click.pass_context
def dashboard(ctx, visible):
    """Show dashboard stats (balance, keys, requests, tokens, costs)"""
    config = ctx.obj["CONFIG"]
    auth = get_auth(config)

    async def action(s):
        stats = await s.dashboard.get_stats()
        if not stats:
            click.echo("Could not fetch dashboard stats")
            return
        click.echo("Dashboard:")
        _print_dict(stats)

    asyncio.run(_login_and_run(config, auth, visible, action))


# ── API Keys ──────────────────────────────────────────────────────

@cli.group(name="keys")
def keys_group():
    """API key management (list, create, delete)"""
    pass


@keys_group.command(name="list")
@click.option("--visible", is_flag=True, help="Show browser window")
@click.pass_context
def keys_list(ctx, visible):
    """List all API keys"""
    config = ctx.obj["CONFIG"]
    auth = get_auth(config)

    async def action(s):
        keys = await s.keys.list_keys()
        if not keys:
            click.echo("No API keys")
            return
        click.echo(f"API Keys ({len(keys)}):")
        for key in keys:
            _print_dict(key)
            click.echo("  ---")

    asyncio.run(_login_and_run(config, auth, visible, action))


@keys_group.command(name="create")
@click.option("--name", default="stealthScraper", help="Key name")
@click.option("--group", default=None, help="Group name (default: first available)")
@click.option("--visible", is_flag=True, help="Show browser window")
@click.pass_context
def keys_create(ctx, name, group, visible):
    """Create a new API key"""
    config = ctx.obj["CONFIG"]
    auth = get_auth(config)

    async def action(s):
        token = await s.keys.create_key(name, group)
        if token:
            click.echo(f"API Key ({name}): {token}")
        else:
            click.echo("Could not capture key — try with --visible")
            sys.exit(1)

    asyncio.run(_login_and_run(config, auth, visible, action))


@keys_group.command(name="delete")
@click.argument("name")
@click.option("--visible", is_flag=True, help="Show browser window")
@click.pass_context
def keys_delete(ctx, name, visible):
    """Delete an API key by name"""
    config = ctx.obj["CONFIG"]
    auth = get_auth(config)

    async def action(s):
        ok = await s.keys.delete_key(name)
        if ok:
            click.echo(f"Key '{name}' deleted")
        else:
            click.echo(f"Could not delete key '{name}'")

    asyncio.run(_login_and_run(config, auth, visible, action))


# ── Profile / Account Info ────────────────────────────────────────

@cli.command()
@click.option("--visible", is_flag=True, help="Show browser window")
@click.pass_context
def profile(ctx, visible):
    """Show profile information (email, balance, role, concurrency)"""
    config = ctx.obj["CONFIG"]
    auth = get_auth(config)

    async def action(s):
        info = await s.profile.get_info()
        if not info:
            click.echo("Could not fetch profile info")
            return
        click.echo("Profile:")
        _print_dict(info)

    asyncio.run(_login_and_run(config, auth, visible, action))


@cli.command(name="set-username")
@click.argument("username")
@click.option("--visible", is_flag=True, help="Show browser window")
@click.pass_context
def set_username(ctx, username, visible):
    """Set your username"""
    config = ctx.obj["CONFIG"]
    auth = get_auth(config)

    async def action(s):
        ok = await s.profile.set_username(username)
        if ok:
            click.echo(f"Username set to '{username}'")
        else:
            click.echo("Failed to update username")

    asyncio.run(_login_and_run(config, auth, visible, action))


@cli.command(name="change-password")
@click.option("--old", "old_pw", required=True, prompt=True, hide_input=True, help="Current password")
@click.option("--new", "new_pw", required=True, prompt=True, hide_input=True, confirmation_prompt=True, help="New password")
@click.option("--visible", is_flag=True, help="Show browser window")
@click.pass_context
def change_password(ctx, old_pw, new_pw, visible):
    """Change your account password"""
    config = ctx.obj["CONFIG"]
    auth = get_auth(config)

    async def action(s):
        ok = await s.profile.change_password(old_pw, new_pw)
        if ok:
            click.echo("Password changed")
        else:
            click.echo("Failed to change password")

    asyncio.run(_login_and_run(config, auth, visible, action))


# ── Usage ─────────────────────────────────────────────────────────

@cli.command()
@click.option("--visible", is_flag=True, help="Show browser window")
@click.pass_context
def usage(ctx, visible):
    """Show usage records"""
    config = ctx.obj["CONFIG"]
    auth = get_auth(config)

    async def action(s):
        records = await s.usage_page.get_records()
        if not records:
            click.echo("No usage records")
            return
        click.echo(f"Usage records ({len(records)}):")
        for rec in records:
            _print_dict(rec)
            click.echo("  ---")

    asyncio.run(_login_and_run(config, auth, visible, action))


# ── Recharge (add funds) ─────────────────────────────────────────

@cli.command()
@click.option("--amount", type=float, default=None, help="Amount in USD (50-5000)")
@click.option("--visible", is_flag=True, help="Show browser window")
@click.pass_context
def recharge(ctx, amount, visible):
    """Show balance or recharge account. Without --amount, shows current balance."""
    config = ctx.obj["CONFIG"]
    auth = get_auth(config)

    async def action(s):
        if amount is None:
            info = await s.recharge.get_info()
            if not info:
                click.echo("Could not fetch recharge info")
                return
            click.echo("Recharge info:")
            _print_dict(info)
        else:
            ok = await s.recharge.recharge(amount)
            if ok:
                click.echo(f"Recharge ${amount} submitted")
            else:
                click.echo("Recharge failed")

    asyncio.run(_login_and_run(config, auth, visible, action))


# ── Redeem ────────────────────────────────────────────────────────

@cli.command()
@click.argument("code")
@click.option("--visible", is_flag=True, help="Show browser window")
@click.pass_context
def redeem(ctx, code, visible):
    """Redeem a promo/gift code"""
    config = ctx.obj["CONFIG"]
    auth = get_auth(config)

    async def action(s):
        result = await s.redeem.redeem(code)
        if result.get("success"):
            click.echo(f"Redeemed! {result.get('message', '')}")
        elif result.get("success") is False:
            click.echo(f"Failed: {result.get('message', 'Unknown error')}")
        else:
            click.echo(f"Submitted: {result.get('message', 'Check balance')}")

    asyncio.run(_login_and_run(config, auth, visible, action))


# ── Subscriptions ─────────────────────────────────────────────────

@cli.command()
@click.option("--visible", is_flag=True, help="Show browser window")
@click.pass_context
def subscriptions(ctx, visible):
    """List your subscriptions"""
    config = ctx.obj["CONFIG"]
    auth = get_auth(config)

    async def action(s):
        subs = await s.subscriptions.list_subscriptions()
        if not subs:
            click.echo("No active subscriptions")
            return
        click.echo(f"Subscriptions ({len(subs)}):")
        for sub in subs:
            _print_dict(sub)
            click.echo("  ---")

    asyncio.run(_login_and_run(config, auth, visible, action))


# ── Legacy token/account groups (keep for backward compat) ────────

@cli.group()
def token():
    """API token management (legacy — use 'keys' instead)"""
    pass


@token.command()
@click.option("--name", default="default", help="Token name")
@click.option("--visible", is_flag=True, help="Show browser window")
@click.pass_context
def generate(ctx, name, visible):
    """Generate a new API token via browser (legacy — use 'keys create')"""
    config = ctx.obj["CONFIG"]
    auth = get_auth(config)

    async def action(s):
        tok = await s.keys.create_key(name)
        if tok:
            click.echo(f"Token ({name}): {tok}")
        else:
            click.echo("Could not capture token — try with --visible")
            sys.exit(1)

    asyncio.run(_login_and_run(config, auth, visible, action))


@token.command()
@click.pass_context
def show(ctx):
    """Show saved API tokens"""
    config = ctx.obj["CONFIG"]
    auth = get_auth(config)
    tokens = auth.load_tokens()

    if not tokens:
        click.echo("No tokens saved")
        return

    for name, tok in tokens.items():
        if len(tok) > 10:
            masked = tok[:6] + "..." + tok[-4:]
        else:
            masked = tok
        click.echo(f"  {name}: {masked}")


# ── API discovery ─────────────────────────────────────────────────

@cli.command(name="api-discover")
@click.pass_context
def api_discover(ctx):
    """Probe API endpoints to discover what's available"""
    config = ctx.obj["CONFIG"]
    auth = get_auth(config)
    api_token = auth.get_token()

    async def _run():
        async with StealthAPIClient(api_token=api_token) as client:
            click.echo("Probing API endpoints...")
            results = await client.discover_endpoints()
            found = {k: v for k, v in results.items() if v is not None}
            not_found = [k for k, v in results.items() if v is None]

            if found:
                click.echo(f"\nFound {len(found)} active endpoint(s):")
                for ep, data in found.items():
                    keys = list(data.keys()) if isinstance(data, dict) else str(data)
                    click.echo(f"  /{ep} -> {keys}")
            if not_found:
                click.echo(f"\n{len(not_found)} endpoint(s) not found: {', '.join('/' + e for e in not_found)}")

    asyncio.run(_run())


# ── Temp mail ─────────────────────────────────────────────────────

@cli.command(name="tempmail")
@click.option("--wait", type=int, default=0, help="Wait N seconds for incoming email (0 = just create)")
@click.option("--subject", default=None, help="Filter emails by subject")
@click.pass_context
def tempmail_cmd(ctx, wait, subject):
    """Create a disposable email and optionally wait for messages"""

    async def _run():
        async with TempMail() as tm:
            creds = await tm.create_account()
            click.echo(f"Email:    {creds['address']}")
            click.echo(f"Password: {creds['password']}")

            if wait > 0:
                click.echo(f"\nWaiting {wait}s for email...")
                msg = await tm.wait_for_email(timeout=wait, subject_contains=subject)
                if msg:
                    click.echo(f"\nFrom:    {msg.get('from', {}).get('address', 'N/A')}")
                    click.echo(f"Subject: {msg.get('subject', 'N/A')}")
                    click.echo(f"Text:    {(msg.get('text') or msg.get('intro') or 'N/A')[:500]}")
                else:
                    click.echo("No email received")

    asyncio.run(_run())


if __name__ == "__main__":
    cli(obj={})
