"""
Page modules for target platform SPA.
Each module handles navigation and data extraction for a specific page.
"""

from src.pages.dashboard import DashboardPage
from src.pages.keys import KeysPage
from src.pages.usage import UsagePage
from src.pages.profile import ProfilePage
from src.pages.recharge import RechargePage
from src.pages.redeem import RedeemPage
from src.pages.subscriptions import SubscriptionsPage

__all__ = [
    "DashboardPage",
    "KeysPage",
    "UsagePage",
    "ProfilePage",
    "RechargePage",
    "RedeemPage",
    "SubscriptionsPage",
]
