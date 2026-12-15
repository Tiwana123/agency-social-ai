#!/usr/bin/env python3
"""Print a Fernet key for TOKEN_ENCRYPTION_KEY."""

from cryptography.fernet import Fernet

print(Fernet.generate_key().decode())
