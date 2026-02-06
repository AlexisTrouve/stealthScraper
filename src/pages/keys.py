"""
API Keys page — /keys
Create, list, copy, and delete API keys.
Table columns: Name, API Key, Group, Usage, Status, Created, Actions.
"""

import asyncio
import logging
from typing import Dict, List, Optional

from src.utils import extract_text, parse_html

logger = logging.getLogger(__name__)

PATH = "/keys"

# Selectors from discovery
SEL = {
    "create_btn": 'button[data-tour="create-btn"]',
    "create_btn_alt": 'button.btn.btn-primary',
    "table": "table",
    "table_rows": "tbody tr",
    "table_cells": "td",
    "modal": '[role="dialog"]',
    "modal_name": 'input[data-tour="form-name"]',
    "modal_group_trigger": '[data-tour="form-group"] button.select-trigger',
    "modal_group_option": '[data-tour="form-group"] li, [role="option"], [role="listbox"] li',
    "modal_submit": '#key-form button[type="submit"]',
    "modal_close": 'button[aria-label="Close modal"]',
    "empty_state": ".empty-state",
    "token_display": "code, pre, input[readonly], .font-mono, [class*='break-all']",
    "copy_btn": 'button:has-text("Copy"), button[title*="Copy"]',
}


class KeysPage:
    """Manage API keys on /keys page."""

    def __init__(self, scraper):
        self.s = scraper

    async def navigate(self):
        await self.s._goto(f"{self.s.base_url}{PATH}")
        await asyncio.sleep(2)

    async def list_keys(self) -> List[Dict]:
        """List all API keys from the table."""
        await self.navigate()

        html = await self.s._get_html()
        soup = parse_html(html)

        # Check for empty state
        empty = soup.select_one(SEL["empty_state"])
        if empty:
            logger.info("No API keys yet")
            return []

        keys = []
        table = soup.select_one(SEL["table"])
        if not table:
            return []

        # Parse header columns
        headers = []
        for th in table.select("thead th"):
            headers.append(extract_text(th).strip().lower().replace(" ", "_"))

        # Parse rows
        for tr in table.select("tbody tr"):
            cells = tr.select("td")
            if len(cells) <= 1:
                continue  # Skip empty state row

            row = {}
            for i, cell in enumerate(cells):
                if i < len(headers):
                    row[headers[i]] = extract_text(cell).strip()
            if row:
                keys.append(row)

        return keys

    async def create_key(self, name: str = "stealthScraper", group: Optional[str] = None) -> Optional[str]:
        """
        Click 'Create API Key', fill name, select group, submit, capture the generated key.
        Returns the API key string or None.
        """
        await self.navigate()

        logger.info(f"Creating API key '{name}'...")

        # Click create button
        clicked = await self.s._find_and_click(SEL["create_btn"], timeout=5000)
        if not clicked:
            clicked = await self.s._find_and_click(SEL["create_btn_alt"])
        if not clicked:
            logger.error("Could not find Create API Key button")
            return None
        logger.debug("Create button clicked")

        await asyncio.sleep(1)

        # Wait for modal
        try:
            await self.s.page.wait_for_selector(SEL["modal"], timeout=5000)
            logger.debug("Create modal opened")
        except Exception:
            logger.error("Modal did not appear after clicking Create")
            return None

        # Fill name
        name_filled = await self.s._find_and_fill(SEL["modal_name"], name, timeout=3000)
        if name_filled:
            logger.debug(f"Key name set to '{name}'")
        else:
            logger.warning("Could not fill key name field")

        await self.s._delay()

        # Select group — click the dropdown trigger, then pick first option
        try:
            trigger = await self.s.page.wait_for_selector(SEL["modal_group_trigger"], timeout=3000)
            if trigger:
                await trigger.click()
                await asyncio.sleep(1)

                # Pick specified group or first available
                if group:
                    option = await self.s.page.query_selector(f'li:has-text("{group}"), [role="option"]:has-text("{group}")')
                else:
                    option = await self.s.page.query_selector('[role="option"], [role="listbox"] li, .select-trigger ~ * li')

                if not option:
                    # Try broader selector for dropdown options
                    options = await self.s.page.query_selector_all('li')
                    for opt in options:
                        text = await opt.text_content()
                        if text and text.strip() and "select" not in text.strip().lower():
                            option = opt
                            break

                if option:
                    opt_text = await option.text_content()
                    await option.click()
                    logger.debug(f"Group selected: {(opt_text or '').strip()}")
                    await asyncio.sleep(0.5)
                else:
                    logger.warning("No group options available")
        except Exception as e:
            logger.warning(f"Group selection failed: {e}")

        await self.s._delay()

        # Intercept API response to capture the full key
        captured_key = None

        async def _on_response(response):
            nonlocal captured_key
            try:
                url = response.url
                if response.status in (200, 201) and ("key" in url.lower() or "token" in url.lower() or "api" in url.lower()):
                    body = await response.text()
                    if "sk-" in body:
                        import json as _json
                        try:
                            data = _json.loads(body)
                            # Look for key in response data
                            for field in ["key", "api_key", "token", "apiKey", "data"]:
                                if field in data:
                                    val = data[field]
                                    if isinstance(val, str) and val.startswith("sk-"):
                                        captured_key = val
                                    elif isinstance(val, dict):
                                        for k, v in val.items():
                                            if isinstance(v, str) and v.startswith("sk-"):
                                                captured_key = v
                        except Exception:
                            # Try regex extraction
                            import re
                            match = re.search(r'(sk-[a-zA-Z0-9_-]{20,})', body)
                            if match:
                                captured_key = match.group(1)
            except Exception:
                pass

        self.s.page.on("response", _on_response)

        # Submit the form
        submitted = await self.s._find_and_click(SEL["modal_submit"])
        if not submitted:
            try:
                await self.s.page.evaluate('document.querySelector("#key-form")?.requestSubmit()')
                submitted = True
            except Exception:
                await self.s.page.keyboard.press("Enter")
                submitted = True
        logger.debug(f"Submit clicked: {submitted}")

        await asyncio.sleep(3)

        # Remove listener
        self.s.page.remove_listener("response", _on_response)

        # Use intercepted key if available
        if captured_key:
            logger.info(f"Captured key from API response: {captured_key[:10]}...")
            self.s.auth.save_token(captured_key, name)
            return captured_key

        # Fallback: try to extract from page
        token = await self._extract_token()
        if token:
            self.s.auth.save_token(token, name)
            logger.info(f"API key created and saved as '{name}'")
            return token

        # Fallback 2: try clicking the copy button on the first key row
        try:
            copy_btn = await self.s.page.query_selector('td code + button[title*="Copy"], td button[title*="clipboard"]')
            if copy_btn:
                # Grant clipboard permissions and read
                await self.s.page.context.grant_permissions(["clipboard-read", "clipboard-write"])
                await copy_btn.click()
                await asyncio.sleep(0.5)
                clipboard = await self.s.page.evaluate("navigator.clipboard.readText()")
                if clipboard and self._looks_like_api_key(clipboard):
                    logger.info(f"Captured key from clipboard: {clipboard[:10]}...")
                    self.s.auth.save_token(clipboard, name)
                    return clipboard
        except Exception as e:
            logger.debug(f"Clipboard fallback failed: {e}")

        logger.warning("Key was created but could not capture the full value (it's masked in the table)")
        return None

    async def _extract_token(self) -> Optional[str]:
        """Try to extract the generated token from page/modal."""
        html = await self.s._get_html()
        soup = parse_html(html)

        # Check modals first
        for modal_sel in SEL["modal"].split(","):
            for modal in soup.select(modal_sel.strip()):
                for elem in modal.select("code, pre, input[readonly], .font-mono, [class*='break-all'], input[type='text']"):
                    text = (extract_text(elem) or elem.get("value", "")).strip()
                    if self._looks_like_api_key(text):
                        return text

        # Check anywhere on page
        for sel in SEL["token_display"].split(","):
            for elem in soup.select(sel.strip()):
                text = (extract_text(elem) or elem.get("value", "")).strip()
                if self._looks_like_api_key(text):
                    return text

        # Try to get via JS (value of readonly input)
        try:
            token = await self.s.page.evaluate("""
                () => {
                    const inputs = document.querySelectorAll('input[readonly], input[type="text"]');
                    for (const input of inputs) {
                        const val = input.value;
                        if (val && val.length >= 20 && /^[a-zA-Z0-9_-]+$/.test(val.replace(/^sk-/, ''))) {
                            return val;
                        }
                    }
                    const codes = document.querySelectorAll('code, .font-mono, [class*="break-all"]');
                    for (const el of codes) {
                        const text = el.textContent.trim();
                        if (text && text.length >= 20 && /^[a-zA-Z0-9_-]+$/.test(text.replace(/^sk-/, ''))) {
                            return text;
                        }
                    }
                    return null;
                }
            """)
            if token:
                return token
        except Exception:
            pass

        return None

    @staticmethod
    def _looks_like_api_key(text: str) -> bool:
        """Heuristic: API keys are long alphanumeric strings, often starting with sk-."""
        if not text or len(text) < 20:
            return False
        clean = text.replace("sk-", "").replace("-", "").replace("_", "")
        return clean.isalnum()

    async def delete_key(self, key_name: str) -> bool:
        """Delete an API key by name."""
        await self.navigate()

        logger.info(f"Deleting key '{key_name}'...")

        # Find the row containing the key name via JS (more reliable than CSS selectors)
        try:
            row_index = await self.s.page.evaluate(f"""
                () => {{
                    const rows = document.querySelectorAll('tbody tr');
                    for (let i = 0; i < rows.length; i++) {{
                        const cells = rows[i].querySelectorAll('td');
                        if (cells.length > 0 && cells[0].textContent.trim().toLowerCase().includes('{key_name.lower()}')) {{
                            return i;
                        }}
                    }}
                    return -1;
                }}
            """)

            if row_index < 0:
                logger.error(f"Key '{key_name}' not found in table")
                return False

            logger.debug(f"Found key at row {row_index}")

            # Find and click the Delete button in that row's actions
            deleted = await self.s.page.evaluate(f"""
                () => {{
                    const row = document.querySelectorAll('tbody tr')[{row_index}];
                    if (!row) return false;
                    const buttons = row.querySelectorAll('button');
                    for (const btn of buttons) {{
                        const text = btn.textContent.trim().toLowerCase();
                        if (text.includes('delete')) {{
                            btn.click();
                            return true;
                        }}
                    }}
                    // Try clicking last button (often actions/menu)
                    if (buttons.length > 0) {{
                        buttons[buttons.length - 1].click();
                        return 'menu';
                    }}
                    return false;
                }}
            """)

            if deleted == 'menu':
                # Opened an actions menu — look for Delete option
                await asyncio.sleep(1)
                delete_btn = await self.s.page.evaluate("""
                    () => {
                        const items = document.querySelectorAll('[role="menuitem"], [role="option"], .dropdown-item, li a, li button');
                        for (const item of items) {
                            if (item.textContent.trim().toLowerCase().includes('delete')) {
                                item.click();
                                return true;
                            }
                        }
                        return false;
                    }
                """)
                if not delete_btn:
                    logger.error("Delete option not found in menu")
                    return False

            if deleted:
                await asyncio.sleep(1)

                # Handle confirmation dialog
                confirm = await self.s.page.evaluate("""
                    () => {
                        // Check for confirmation modal
                        const dialog = document.querySelector('[role="dialog"], .modal');
                        if (dialog) {
                            const btns = dialog.querySelectorAll('button');
                            for (const btn of btns) {
                                const text = btn.textContent.trim().toLowerCase();
                                if (text.includes('confirm') || text.includes('delete') || text.includes('yes')) {
                                    btn.click();
                                    return true;
                                }
                            }
                        }
                        return false;
                    }
                """)

                await asyncio.sleep(2)
                logger.info(f"Key '{key_name}' deleted")
                return True

        except Exception as e:
            logger.warning(f"Delete failed: {e}")

        return False
