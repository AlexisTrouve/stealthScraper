"""
Subscriptions page — /subscriptions
View and manage API subscriptions.
"""

import asyncio
import logging
from typing import Dict, List

from src.utils import extract_text, parse_html

logger = logging.getLogger(__name__)

PATH = "/subscriptions"


class SubscriptionsPage:
    """Subscription management on /subscriptions."""

    def __init__(self, scraper):
        self.s = scraper

    async def navigate(self):
        await self.s._goto(f"{self.s.base_url}{PATH}")
        await asyncio.sleep(2)

    async def list_subscriptions(self) -> List[Dict]:
        """List active subscriptions."""
        await self.navigate()

        html = await self.s._get_html()
        soup = parse_html(html)

        # Check empty
        empty = soup.select_one(".empty-state")
        if empty:
            msg = extract_text(empty).strip()
            logger.info(f"Subscriptions: {msg}")
            return []

        subs = []
        # Parse subscription cards or table
        for card in soup.select(".card, .subscription-card"):
            sub = {}
            title = card.select_one("h3, .title, .name")
            if title:
                title_text = extract_text(title).strip()
                # Skip empty state cards
                if any(x in title_text.lower() for x in ["no active", "no subscription", "empty"]):
                    logger.info(f"Subscriptions: {title_text}")
                    continue
                sub["name"] = title_text

            status = card.select_one(".badge, .status")
            if status:
                sub["status"] = extract_text(status).strip()

            # Key-value pairs
            for dt in card.select("dt"):
                dd = dt.find_next_sibling("dd")
                if dd:
                    sub[extract_text(dt).strip().lower()] = extract_text(dd).strip()

            if sub:
                subs.append(sub)

        return subs
