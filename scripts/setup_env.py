"""Create/complete .env: strong random secrets, and (once) ask for the NVIDIA API key used by the AI assistant."""
import secrets
import sys
from pathlib import Path

env = Path(__file__).resolve().parents[1] / ".env"
text = env.read_text(encoding="utf-8") if env.exists() else ""
keys = {l.split("=", 1)[0].strip() for l in text.splitlines() if "=" in l and not l.lstrip().startswith("#")}
add = []
for k, make in (("JWT_SECRET", lambda: secrets.token_hex(32)), ("SERVICE_TOKEN", lambda: secrets.token_hex(24))):
    if k not in keys:
        add.append(f"{k}={make()}")
if "NVIDIA_API_KEY" not in keys:
    key = ""
    if sys.stdin and sys.stdin.isatty():
        print("\nThe AI Assistant needs an NVIDIA API key (free at https://build.nvidia.com).")
        key = input("Paste your NVIDIA API key, or just press Enter to skip: ").strip()
    add.append(f"NVIDIA_API_KEY={key}")
    print("Key saved to .env" if key else "Skipped. Add it later to .env as NVIDIA_API_KEY=your_key, then restart.")
if add:
    env.write_text(text.rstrip("\n") + ("\n" if text else "") + "\n".join(add) + "\n", encoding="utf-8")
