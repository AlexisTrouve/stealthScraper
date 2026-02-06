"""
Dashboard page — /dashboard
Stats overview: balance, API keys, requests, tokens, costs, performance.
Group load status, charts, recent usage, quick actions.
"""

import asyncio
import logging
from typing import Dict, Optional

from bs4 import Tag

from src.utils import extract_text, parse_html

logger = logging.getLogger(__name__)

# Route
PATH = "/dashboard"


class DashboardPage:
    """Extract dashboard stats and data."""

    def __init__(self, scraper):
        self.s = scraper

    async def navigate(self):
        await self.s._goto(f"{self.s.base_url}{PATH}")
        await asyncio.sleep(3)  # SPA needs time to render

    async def get_stats(self) -> Dict:
        """Extract all dashboard statistics."""
        await self.navigate()

        html = await self.s._get_html()
        soup = parse_html(html)

        stats = {}

        # Header balance badge (visible on all console pages)
        balance_badge = soup.select_one("span.text-sm.font-semibold.text-primary-700, span.text-sm.font-semibold.text-primary-300")
        if balance_badge:
            stats["balance"] = extract_text(balance_badge).strip()

        # Stat cards: each `.card.p-4` has a label (.text-xs.font-medium) and value (.text-xl.font-bold)
        for card in soup.select(".card.p-4"):
            label_el = card.select_one("p.text-xs.font-medium")
            value_el = card.select_one("p.text-xl.font-bold")
            if label_el and value_el:
                label = extract_text(label_el).strip()
                value = extract_text(value_el).strip()
                key = label.lower().replace(" ", "_").replace(".", "")
                stats[key] = value

            # Sub-stats (e.g. "Total: 0", "Input: 0 / Output: 0")
            for sub in card.select("p.text-xs.text-gray-500, p.text-xs.text-gray-400, p.text-xs"):
                sub_text = extract_text(sub).strip()
                if sub_text and sub_text != label_el.text.strip() if label_el else True:
                    if ":" in sub_text:
                        for part in sub_text.split(","):
                            part = part.strip()
                            if ":" in part:
                                sk, sv = part.split(":", 1)
                                sk = sk.strip().lower().replace(" ", "_")
                                sv = sv.strip()
                                if sk and sv:
                                    stats[f"{key}_{sk}"] = sv

        # Group status cards
        groups = []
        for card in soup.select(".group-status-card"):
            group = {}
            name_el = card.select_one("h3")
            if name_el:
                group["name"] = extract_text(name_el).strip()

            # Health status
            status_el = card.select_one("span.inline-flex")
            if status_el:
                group["status"] = extract_text(status_el).strip()

            # RPM load bar
            bar = card.select_one("div.h-2 > div.h-full")
            if bar and bar.get("style"):
                style = bar["style"]
                if "width:" in style:
                    group["rpm_load"] = style.split("width:")[1].split(";")[0].strip()

            # Active users and sessions
            for span in card.select("span.font-semibold"):
                parent_text = extract_text(span.parent) if span.parent else ""
                val = extract_text(span).strip()
                if "user" in parent_text.lower():
                    group["active_users"] = val
                elif "session" in parent_text.lower():
                    group["sessions"] = val

            if group.get("name"):
                groups.append(group)

        if groups:
            stats["groups"] = groups

        # User info from header
        user_name = soup.select_one(".text-sm.font-medium.text-gray-900, .text-sm.font-medium.text-white")
        if user_name:
            stats["username"] = extract_text(user_name).strip()

        user_role = soup.select_one(".text-xs.capitalize")
        if user_role:
            stats["role"] = extract_text(user_role).strip()

        return stats

    async def get_balance(self) -> Optional[str]:
        """Quick method to get just the balance."""
        stats = await self.get_stats()
        return stats.get("balance") or stats.get("available_balance")
