"""
Recharge page — /recharge
Add funds via payment gateway. Quick presets ($50-$5000) or custom amount.
Shows current balance, payment method, recharge history.
"""

import asyncio
import logging
from typing import Dict, List, Optional

from src.utils import extract_text, parse_html

logger = logging.getLogger(__name__)

PATH = "/recharge"

SEL = {
    "amount_input": "#amount",
    "submit_btn": 'button[type="submit"]',
    "current_balance": "p.text-4xl.font-bold.text-white",
}

# Quick option amounts mapped to their button text
QUICK_OPTIONS = [50, 100, 300, 500, 1000, 2000, 5000]


class RechargePage:
    """Recharge operations on /recharge."""

    def __init__(self, scraper):
        self.s = scraper

    async def navigate(self):
        await self.s._goto(f"{self.s.base_url}{PATH}")
        await asyncio.sleep(2)

    async def get_balance(self) -> Optional[str]:
        """Get current balance displayed on recharge page."""
        await self.navigate()

        html = await self.s._get_html()
        soup = parse_html(html)

        bal = soup.select_one(SEL["current_balance"])
        if bal:
            return extract_text(bal).strip()

        return None

    async def get_info(self) -> Dict:
        """Get recharge page information including balance and available options."""
        await self.navigate()

        html = await self.s._get_html()
        soup = parse_html(html)

        info = {}

        # Current balance
        bal = soup.select_one(SEL["current_balance"])
        if bal:
            info["balance"] = extract_text(bal).strip()

        # Quick options
        options = []
        for btn in soup.select("button[type='button']"):
            text = extract_text(btn).strip()
            if "$" in text and "Pay" in text:
                options.append(text)
        if options:
            info["quick_options"] = options

        # Payment methods
        methods = []
        for btn in soup.select("button.flex.w-full"):
            text = extract_text(btn).strip()
            if "Pay" in text or "Payment" in text:
                methods.append(text.split("\n")[0] if "\n" in text else text)
        if methods:
            info["payment_methods"] = methods

        return info

    async def recharge(self, amount: float) -> bool:
        """
        Set amount and submit recharge form.
        Returns True if form was submitted.
        """
        await self.navigate()

        logger.info(f"Recharging ${amount}...")

        # Check if amount matches a quick option
        if int(amount) in QUICK_OPTIONS:
            # Click the quick option button
            try:
                btns = await self.s.page.query_selector_all("button[type='button']")
                for btn in btns:
                    text = await btn.text_content()
                    if f"${int(amount)}" in (text or ""):
                        await btn.click()
                        await asyncio.sleep(1)
                        logger.debug(f"Quick option ${int(amount)} selected")
                        break
            except Exception:
                pass

        # Fill or override amount input
        filled = await self.s._find_and_fill(SEL["amount_input"], str(int(amount)))
        if not filled:
            logger.error("Could not find amount input")
            return False

        await self.s._delay()

        # Submit
        clicked = await self.s._find_and_click(SEL["submit_btn"])
        if not clicked:
            logger.error("Could not click Recharge Now button")
            return False

        await asyncio.sleep(3)

        # Check result — may redirect to external payment page
        current_url = self.s.page.url
        if "pay" in current_url.lower():
            logger.info(f"Redirected to payment: {current_url}")
            return True

        html = await self.s._get_html()
        if any(x in html.lower() for x in ["success", "payment", "qr", "scan"]):
            logger.info("Recharge submitted — check payment")
            return True

        logger.warning("Recharge submitted but result unclear")
        return True

    async def get_history(self) -> List[Dict]:
        """Get recharge history records."""
        await self.navigate()

        html = await self.s._get_html()
        soup = parse_html(html)

        # Check empty
        empty = soup.select_one(".empty-state")
        if empty:
            return []

        records = []
        table = soup.select_one("table")
        if not table:
            return []

        headers = [extract_text(th).strip().lower().replace(" ", "_") for th in table.select("thead th")]
        for tr in table.select("tbody tr"):
            cells = tr.select("td")
            if len(cells) <= 1:
                continue
            row = {}
            for i, cell in enumerate(cells):
                if i < len(headers):
                    row[headers[i]] = extract_text(cell).strip()
            if row:
                records.append(row)

        return records
