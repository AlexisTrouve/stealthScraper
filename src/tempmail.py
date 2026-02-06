"""
Temporary email management via mail.tm API.
Create disposable emails, read inbox, wait for verification emails.
Docs: https://docs.mail.tm/
"""

import asyncio
import logging
import random
import string
from typing import Dict, List, Optional

import aiohttp

logger = logging.getLogger(__name__)

API_BASE = "https://api.mail.tm"


class TempMail:
    """
    mail.tm wrapper — create temp mailboxes and read incoming emails.
    No API key needed. Rate limit: 8 QPS.
    """

    def __init__(self):
        self.session: Optional[aiohttp.ClientSession] = None
        self.address: Optional[str] = None
        self.password: Optional[str] = None
        self.token: Optional[str] = None
        self.account_id: Optional[str] = None

    async def __aenter__(self):
        self.session = aiohttp.ClientSession()
        return self

    async def __aexit__(self, *args):
        if self.session:
            await self.session.close()

    # ── Domains ────────────────────────────────────────────────────

    async def get_domains(self) -> List[str]:
        """Fetch available email domains."""
        async with self.session.get(f"{API_BASE}/domains") as resp:
            data = await resp.json()
            # API returns {"hydra:member": [{"domain": "..."}]}
            members = data.get("hydra:member", data) if isinstance(data, dict) else data
            if isinstance(members, list):
                return [d.get("domain", d) if isinstance(d, dict) else d for d in members]
            return []

    # ── Account creation ───────────────────────────────────────────

    # Common first/last names for realistic email generation
    _FIRST_NAMES = [
        "james", "mary", "john", "patricia", "robert", "jennifer", "michael",
        "linda", "david", "elizabeth", "william", "barbara", "richard", "susan",
        "thomas", "jessica", "daniel", "sarah", "matthew", "karen", "anthony",
        "emily", "mark", "donna", "steven", "michelle", "paul", "dorothy",
        "andrew", "lisa", "joshua", "nancy", "kevin", "betty", "brian",
        "margaret", "george", "sandra", "edward", "ashley", "ryan", "kimberly",
        "timothy", "donna", "jason", "carol", "jeffrey", "ruth", "frank",
        "sharon", "gary", "laura", "stephen", "cynthia", "jacob", "kathleen",
        "scott", "amy", "patrick", "angela", "raymond", "shirley", "sean",
        "anna", "jack", "brenda", "dennis", "pamela", "jerry", "emma",
        "tyler", "nicole", "aaron", "helen", "jose", "samantha", "adam",
        "katherine", "nathan", "christine", "henry", "deborah", "peter",
        "rachel", "zachary", "carolyn", "douglas", "janet", "harold", "catherine",
        "alex", "sophie", "lucas", "chloe", "ethan", "mia", "noah", "olivia",
    ]
    _LAST_NAMES = [
        "smith", "johnson", "williams", "brown", "jones", "garcia", "miller",
        "davis", "rodriguez", "martinez", "hernandez", "lopez", "gonzalez",
        "wilson", "anderson", "thomas", "taylor", "moore", "jackson", "martin",
        "lee", "perez", "thompson", "white", "harris", "sanchez", "clark",
        "ramirez", "lewis", "robinson", "walker", "young", "allen", "king",
        "wright", "scott", "torres", "nguyen", "hill", "flores", "green",
        "adams", "nelson", "baker", "hall", "rivera", "campbell", "mitchell",
        "carter", "roberts", "gomez", "phillips", "evans", "turner", "diaz",
        "parker", "cruz", "edwards", "collins", "reyes", "stewart", "morris",
        "murphy", "cook", "rogers", "morgan", "peterson", "cooper", "reed",
        "bailey", "bell", "howard", "ward", "cox", "richardson", "wood",
        "watson", "brooks", "bennett", "gray", "james", "ross", "henderson",
    ]
    # Separator patterns: john.smith, john_smith, johnsmith, john.smith42
    _SEPARATORS = [".", "_", ""]

    @classmethod
    def _random_username(cls, length: int = 0) -> str:
        """Generate a realistic-looking username like john.smith42"""
        first = random.choice(cls._FIRST_NAMES)
        last = random.choice(cls._LAST_NAMES)
        sep = random.choice(cls._SEPARATORS)

        # 60% chance to add a number suffix
        suffix = ""
        if random.random() < 0.6:
            suffix = str(random.randint(1, 99))

        return f"{first}{sep}{last}{suffix}"

    @staticmethod
    def _random_password(length: int = 16) -> str:
        chars = string.ascii_letters + string.digits + "!@#$%"
        return "".join(random.choices(chars, k=length))

    async def create_account(self, username: Optional[str] = None, domain: Optional[str] = None) -> Dict[str, str]:
        """
        Create a new temp email account.

        Returns {"address": "...", "password": "..."}.
        """
        if not domain:
            domains = await self.get_domains()
            if not domains:
                raise RuntimeError("No domains available from mail.tm")
            domain = domains[0]

        username = username or self._random_username()
        self.address = f"{username}@{domain}"
        self.password = self._random_password()

        payload = {"address": self.address, "password": self.password}

        async with self.session.post(
            f"{API_BASE}/accounts",
            json=payload,
            headers={"Content-Type": "application/json"},
        ) as resp:
            if resp.status == 201:
                data = await resp.json()
                self.account_id = data.get("id")
                logger.info(f"Temp email created: {self.address}")
            elif resp.status == 422:
                error = await resp.text()
                raise RuntimeError(f"Account creation failed (422): {error}")
            else:
                error = await resp.text()
                raise RuntimeError(f"Account creation failed ({resp.status}): {error}")

        # Get auth token
        await self._authenticate()

        return {"address": self.address, "password": self.password}

    async def _authenticate(self):
        """Get Bearer token for reading emails."""
        payload = {"address": self.address, "password": self.password}

        async with self.session.post(
            f"{API_BASE}/token",
            json=payload,
            headers={"Content-Type": "application/json"},
        ) as resp:
            if resp.status == 200:
                data = await resp.json()
                self.token = data.get("token")
                logger.debug("mail.tm auth token acquired")
            else:
                error = await resp.text()
                raise RuntimeError(f"Auth failed ({resp.status}): {error}")

    def _auth_headers(self) -> Dict[str, str]:
        if not self.token:
            raise RuntimeError("Not authenticated — call create_account() first")
        return {"Authorization": f"Bearer {self.token}"}

    # ── Read emails ────────────────────────────────────────────────

    async def get_messages(self) -> List[Dict]:
        """Fetch all messages in the inbox."""
        async with self.session.get(
            f"{API_BASE}/messages",
            headers=self._auth_headers(),
        ) as resp:
            data = await resp.json()
            members = data.get("hydra:member", data) if isinstance(data, dict) else data
            return members if isinstance(members, list) else []

    async def get_message(self, message_id: str) -> Optional[Dict]:
        """Fetch a specific message by ID (includes full body)."""
        async with self.session.get(
            f"{API_BASE}/messages/{message_id}",
            headers=self._auth_headers(),
        ) as resp:
            if resp.status == 200:
                return await resp.json()
            return None

    async def wait_for_email(
        self,
        timeout: int = 120,
        poll_interval: int = 5,
        subject_contains: Optional[str] = None,
        from_contains: Optional[str] = None,
    ) -> Optional[Dict]:
        """
        Poll inbox until an email arrives or timeout.

        Args:
            timeout: Max wait time in seconds
            poll_interval: Seconds between polls
            subject_contains: Filter by subject (case-insensitive)
            from_contains: Filter by sender (case-insensitive)

        Returns the full message dict or None on timeout.
        """
        logger.info(f"Waiting for email at {self.address} (timeout: {timeout}s)...")
        elapsed = 0

        while elapsed < timeout:
            messages = await self.get_messages()

            for msg in messages:
                # Apply filters
                if subject_contains:
                    subject = (msg.get("subject") or "").lower()
                    if subject_contains.lower() not in subject:
                        continue
                if from_contains:
                    from_addr = ""
                    sender = msg.get("from", {})
                    if isinstance(sender, dict):
                        from_addr = sender.get("address", "") or sender.get("name", "")
                    elif isinstance(sender, str):
                        from_addr = sender
                    if from_contains.lower() not in from_addr.lower():
                        continue

                # Match found — fetch full message
                full = await self.get_message(msg.get("id", ""))
                if full:
                    logger.info(f"Email received: {full.get('subject', 'N/A')}")
                    return full
                return msg

            await asyncio.sleep(poll_interval)
            elapsed += poll_interval
            if elapsed % 15 == 0:
                logger.info(f"  Still waiting... ({elapsed}s)")

        logger.warning(f"Timeout ({timeout}s) — no matching email received")
        return None

    # ── Helpers ────────────────────────────────────────────────────

    async def extract_verification_link(self, timeout: int = 120) -> Optional[str]:
        """
        Wait for a verification email and extract the first HTTP link from it.

        Returns the verification URL or None.
        """
        import re

        msg = await self.wait_for_email(timeout=timeout)
        if not msg:
            return None

        # Check HTML body first, then text
        body = msg.get("html") or ""
        if not body:
            body = msg.get("text") or ""

        # Find URLs
        urls = re.findall(r'https?://[^\s<>"\']+', body)

        # Filter for verification-like URLs
        verify_keywords = ["verify", "confirm", "activate", "validation", "token", "click"]
        for url in urls:
            if any(kw in url.lower() for kw in verify_keywords):
                logger.info(f"Verification link found: {url}")
                return url

        # Fallback: return first URL that's not an unsubscribe/static asset
        skip_keywords = ["unsubscribe", "mailto:", ".png", ".jpg", ".gif", ".css"]
        for url in urls:
            if not any(kw in url.lower() for kw in skip_keywords):
                logger.info(f"First link found (may be verification): {url}")
                return url

        logger.warning("No verification link found in email")
        return None

    @property
    def info(self) -> Dict[str, str]:
        """Return current account info."""
        return {
            "address": self.address or "",
            "password": self.password or "",
            "authenticated": bool(self.token),
        }
