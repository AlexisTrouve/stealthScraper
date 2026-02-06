"""
Profile page — /profile
Account info: email, role, balance, concurrency limit, member since.
Edit: username, change password.
"""

import asyncio
import logging
from typing import Dict, Optional

from src.utils import extract_text, parse_html

logger = logging.getLogger(__name__)

PATH = "/profile"

SEL = {
    "username_input": "#username",
    "update_btn": 'button[type="submit"]:has-text("Update Profile")',
    "old_password": "#old_password",
    "new_password": "#new_password",
    "confirm_password": "#confirm_password",
    "change_pw_btn": 'button[type="submit"]:has-text("Change Password")',
}


class ProfilePage:
    """Profile info and settings on /profile."""

    def __init__(self, scraper):
        self.s = scraper

    async def navigate(self):
        await self.s._goto(f"{self.s.base_url}{PATH}")
        await asyncio.sleep(2)

    async def get_info(self) -> Dict:
        """Extract all profile information."""
        await self.navigate()

        html = await self.s._get_html()
        soup = parse_html(html)

        info = {}

        # Stat cards (Account Balance, Concurrency Limit, Member Since)
        for card in soup.select(".stat-card"):
            label_el = card.select_one(".stat-label, p.stat-label")
            value_el = card.select_one(".stat-value, p.stat-value")
            if label_el and value_el:
                label = extract_text(label_el).strip()
                value = extract_text(value_el).strip()
                info[label.lower().replace(" ", "_")] = value

        # Email from profile card
        email_el = soup.select_one("h2.truncate, h2.text-lg.font-semibold")
        if email_el:
            text = extract_text(email_el).strip()
            if "@" in text:
                info["email"] = text

        # Also try the email icon row
        for row in soup.select(".flex.items-center.gap-3.text-sm"):
            text = extract_text(row).strip()
            if "@" in text:
                info["email"] = text

        # Role badge
        for badge in soup.select(".badge"):
            text = extract_text(badge).strip().lower()
            if text in ("user", "admin", "premium", "vip"):
                info["role"] = text
            elif text in ("active", "inactive", "suspended"):
                info["status"] = text

        # Username from input field
        try:
            username = await self.s.page.evaluate(
                'document.querySelector("#username")?.value || ""'
            )
            if username:
                info["username"] = username
        except Exception:
            pass

        # Header balance (appears on all pages)
        balance_badge = soup.select_one("span.text-sm.font-semibold.text-primary-700, span.text-sm.font-semibold.text-primary-300")
        if balance_badge:
            info["header_balance"] = extract_text(balance_badge).strip()

        return info

    async def set_username(self, username: str) -> bool:
        """Update username on profile page."""
        await self.navigate()

        filled = await self.s._find_and_fill(SEL["username_input"], username)
        if not filled:
            logger.error("Could not find username field")
            return False

        await self.s._delay()

        # Click Update Profile
        for sel in ['button:has-text("Update Profile")', 'button[type="submit"]']:
            try:
                btns = await self.s.page.query_selector_all(sel)
                for btn in btns:
                    text = await btn.text_content()
                    if "update" in (text or "").lower():
                        await btn.click()
                        await asyncio.sleep(2)
                        logger.info(f"Username set to '{username}'")
                        return True
            except Exception:
                continue

        return False

    async def change_password(self, old_pw: str, new_pw: str) -> bool:
        """Change account password."""
        await self.navigate()

        # Fill old password
        f1 = await self.s._find_and_fill(SEL["old_password"], old_pw)
        if not f1:
            logger.error("Could not find current password field")
            return False

        await self.s._delay()

        f2 = await self.s._find_and_fill(SEL["new_password"], new_pw)
        if not f2:
            logger.error("Could not find new password field")
            return False

        await self.s._delay()

        f3 = await self.s._find_and_fill(SEL["confirm_password"], new_pw)
        if not f3:
            logger.error("Could not find confirm password field")
            return False

        await self.s._delay()

        # Click Change Password
        for sel in ['button:has-text("Change Password")', 'button[type="submit"]']:
            try:
                btns = await self.s.page.query_selector_all(sel)
                for btn in btns:
                    text = await btn.text_content()
                    if "change" in (text or "").lower() or "password" in (text or "").lower():
                        await btn.click()
                        await asyncio.sleep(2)

                        # Check for success/error
                        html = await self.s._get_html()
                        if "success" in html.lower():
                            logger.info("Password changed successfully")
                            return True
                        logger.info("Password change submitted")
                        return True
            except Exception:
                continue

        return False
