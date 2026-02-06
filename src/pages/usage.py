"""
Usage page — /usage
Usage records with filters (API key, date range) and CSV export.
"""

import asyncio
import logging
from typing import Dict, List, Optional

from src.utils import extract_text, parse_html

logger = logging.getLogger(__name__)

PATH = "/usage"

SEL = {
    "key_filter": 'button:has-text("All API Keys")',
    "date_filter": ".date-picker-trigger",
    "reset_btn": 'button:has-text("Reset")',
    "export_btn": 'button:has-text("Export CSV")',
    "table": "table",
    "no_data": '.empty-state, :has-text("No data")',
}


class UsagePage:
    """Extract usage records from /usage."""

    def __init__(self, scraper):
        self.s = scraper

    async def navigate(self):
        await self.s._goto(f"{self.s.base_url}{PATH}")
        await asyncio.sleep(2)

    async def get_records(self) -> List[Dict]:
        """Extract usage records from the table."""
        await self.navigate()

        html = await self.s._get_html()
        soup = parse_html(html)

        # Check empty state
        no_data = soup.select_one(".empty-state")
        if no_data:
            logger.info("No usage data")
            return []

        records = []
        table = soup.select_one(SEL["table"])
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

    async def get_summary(self) -> Dict:
        """Get usage summary visible on the page (stats/totals)."""
        await self.navigate()

        html = await self.s._get_html()
        soup = parse_html(html)

        summary = {}

        # Extract any stat cards or summary blocks
        for card in soup.select(".card"):
            for label_el in card.select("p.text-xs.font-medium, .stat-label"):
                value_el = label_el.find_next_sibling(class_=lambda c: c and ("text-xl" in c or "stat-value" in c))
                if value_el:
                    label = extract_text(label_el).strip()
                    value = extract_text(value_el).strip()
                    summary[label.lower().replace(" ", "_")] = value

        return summary

    async def export_csv(self) -> bool:
        """Click the Export CSV button. Returns True if clicked."""
        await self.navigate()

        clicked = await self.s._find_and_click(SEL["export_btn"])
        if clicked:
            logger.info("Export CSV triggered")
            await asyncio.sleep(2)
        return clicked
