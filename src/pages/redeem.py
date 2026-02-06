"""
Redeem page — /redeem
Redeem gift/promo codes for account balance.
"""

import asyncio
import logging
from typing import Dict, List, Optional

from src.utils import extract_text, parse_html

logger = logging.getLogger(__name__)

PATH = "/redeem"

SEL = {
    "code_input": "#code",
    "submit_btn": 'button[type="submit"]',
}


class RedeemPage:
    """Redeem codes on /redeem."""

    def __init__(self, scraper):
        self.s = scraper

    async def navigate(self):
        await self.s._goto(f"{self.s.base_url}{PATH}")
        await asyncio.sleep(2)

    async def redeem(self, code: str) -> Dict:
        """
        Submit a redeem code.
        Returns dict with success status and any message.
        """
        await self.navigate()

        logger.info(f"Redeeming code: {code[:4]}***")

        filled = await self.s._find_and_fill(SEL["code_input"], code)
        if not filled:
            logger.error("Could not find code input")
            return {"success": False, "error": "Input field not found"}

        await self.s._delay()

        clicked = await self.s._find_and_click(SEL["submit_btn"])
        if not clicked:
            await self.s.page.keyboard.press("Enter")

        await asyncio.sleep(3)

        # Check result
        html = await self.s._get_html()
        soup = parse_html(html)

        # Look for success/error toasts or alerts
        for sel in [".toast", '[role="alert"]', ".notification", ".alert"]:
            el = soup.select_one(sel)
            if el:
                msg = extract_text(el).strip()
                if "success" in msg.lower() or "redeemed" in msg.lower():
                    return {"success": True, "message": msg}
                return {"success": False, "message": msg}

        # Try JS toast notification
        try:
            msg = await self.s.page.evaluate("""
                () => {
                    const toasts = document.querySelectorAll('[aria-live="polite"] > div');
                    if (toasts.length > 0) return toasts[toasts.length - 1].textContent.trim();
                    return null;
                }
            """)
            if msg:
                success = "success" in msg.lower() or "redeemed" in msg.lower()
                return {"success": success, "message": msg}
        except Exception:
            pass

        return {"success": None, "message": "Code submitted, check balance"}

    async def get_history(self) -> List[Dict]:
        """Get redeem history."""
        await self.navigate()

        html = await self.s._get_html()
        soup = parse_html(html)

        records = []
        # Recent Activity section
        table = soup.select_one("table")
        if not table:
            return []

        headers = [extract_text(th).strip().lower().replace(" ", "_") for th in table.select("thead th")]
        for tr in table.select("tbody tr"):
            cells = tr.select("td")
            row = {}
            for i, cell in enumerate(cells):
                if i < len(headers):
                    row[headers[i]] = extract_text(cell).strip()
            if row:
                records.append(row)

        return records
