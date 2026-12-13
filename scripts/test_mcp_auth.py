
from getpass import getpass

from mcp_server.auth import authenticate_mcp_token


token = getpass("Paste your access token (input hidden): ")

print("\nTesting valid application token...")

user = authenticate_mcp_token(token)

if user:
    print("PASS: Authentication successful")
    print(f"User ID: {user.id}")
    print(f"Role: {user.role}")
else:
    print("FAIL: Valid token was rejected")

print("\nTesting invalid token...")

invalid_user = authenticate_mcp_token("invalid.test.token")

if invalid_user is None:
    print("PASS: Invalid token rejected")
else:
    print("FAIL: Invalid token was accepted")
