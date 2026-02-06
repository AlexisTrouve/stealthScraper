"""
Authentication and session management
Handles login/logout, session persistence, token storage
"""

import json
from pathlib import Path
from typing import Dict, Optional


class AuthManager:
    """
    Manages authentication state and sessions
    Saves/loads sessions and tokens to/from disk
    """

    def __init__(self, session_file: str, tokens_file: str):
        """
        Initialize auth manager

        Args:
            session_file: Path to session storage file
            tokens_file: Path to tokens storage file
        """
        self.session_file = Path(session_file)
        self.tokens_file = Path(tokens_file)

        # Ensure data directory exists
        self.session_file.parent.mkdir(parents=True, exist_ok=True)
        self.tokens_file.parent.mkdir(parents=True, exist_ok=True)

    def save_session(self, session_data: Dict):
        """
        Save session data to disk

        Args:
            session_data: Dictionary with cookies, tokens, etc.
        """
        with open(self.session_file, 'w') as f:
            json.dump(session_data, f, indent=2)

    def load_session(self) -> Optional[Dict]:
        """
        Load session data from disk

        Returns:
            Session data or None if not found
        """
        if not self.session_file.exists():
            return None

        with open(self.session_file) as f:
            return json.load(f)

    def clear_session(self):
        """Clear saved session"""
        if self.session_file.exists():
            self.session_file.unlink()

    def save_token(self, token: str, token_name: str = 'default'):
        """
        Save API token to disk

        Args:
            token: API token string
            token_name: Name for the token (default: 'default')
        """
        tokens = self.load_tokens() or {}
        tokens[token_name] = token

        with open(self.tokens_file, 'w') as f:
            json.dump(tokens, f, indent=2)

    def load_tokens(self) -> Optional[Dict[str, str]]:
        """
        Load all API tokens from disk

        Returns:
            Dictionary of token_name -> token
        """
        if not self.tokens_file.exists():
            return None

        with open(self.tokens_file) as f:
            return json.load(f)

    def get_token(self, token_name: str = 'default') -> Optional[str]:
        """
        Get a specific token by name

        Args:
            token_name: Name of the token

        Returns:
            Token string or None
        """
        tokens = self.load_tokens()
        if not tokens:
            return None

        return tokens.get(token_name)

    def is_logged_in(self) -> bool:
        """
        Check if user is logged in (has valid session)

        Returns:
            True if session exists
        """
        session = self.load_session()
        return session is not None
