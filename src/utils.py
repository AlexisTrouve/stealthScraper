"""
Utility functions for stealthScraper
Helper functions for common operations
"""

import asyncio
import random
from typing import Optional
from bs4 import BeautifulSoup


def random_delay(min_seconds: float = 1.0, max_seconds: float = 3.0) -> float:
    """
    Generate random delay for stealth

    Args:
        min_seconds: Minimum delay
        max_seconds: Maximum delay

    Returns:
        Random float between min and max
    """
    return random.uniform(min_seconds, max_seconds)


async def async_random_delay(min_seconds: float = 1.0, max_seconds: float = 3.0):
    """
    Async sleep with random delay

    Args:
        min_seconds: Minimum delay
        max_seconds: Maximum delay
    """
    delay = random_delay(min_seconds, max_seconds)
    await asyncio.sleep(delay)


def parse_html(html: str) -> BeautifulSoup:
    """
    Parse HTML string to BeautifulSoup

    Args:
        html: HTML string

    Returns:
        BeautifulSoup object
    """
    return BeautifulSoup(html, 'html.parser')


def extract_text(element) -> Optional[str]:
    """
    Safely extract text from BeautifulSoup element

    Args:
        element: BeautifulSoup element

    Returns:
        Extracted text or None
    """
    if element is None:
        return None
    return element.get_text(strip=True)


def clean_price(price_str: str) -> Optional[float]:
    """
    Parse price string to float

    Args:
        price_str: Price string (e.g., "$10.50")

    Returns:
        Float value or None
    """
    if not price_str:
        return None

    # Remove currency symbols and spaces
    cleaned = price_str.replace('$', '').replace('€', '').replace(' ', '')

    try:
        return float(cleaned)
    except ValueError:
        return None
