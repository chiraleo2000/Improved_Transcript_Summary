"""One-shot script: create an admin user in the database.

Usage (inside the api container):
    python scripts/create_admin.py --email admin@example.com --password secret

Or via docker compose:
    docker compose exec -T api python scripts/create_admin.py \
        --email admin@example.com --password secret
"""
from __future__ import annotations

import argparse
import asyncio
import sys


async def main(email: str, password: str, name: str) -> None:
    # Late imports so the script can be run from the repo root inside the container.
    from app.db.models import User, UserRole          # noqa: PLC0415
    from app.db.session import AsyncSessionLocal      # noqa: PLC0415
    from app.core.security import hash_password       # noqa: PLC0415
    from sqlalchemy import select                     # noqa: PLC0415

    async with AsyncSessionLocal() as session:
        existing = (
            await session.execute(select(User).where(User.email == email))
        ).scalar_one_or_none()

        if existing:
            print(f"[skip] User '{email}' already exists (role={existing.role.value}).")
            return

        user = User(
            email=email,
            password_hash=hash_password(password),
            salt="",
            role=UserRole.admin,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
        print(f"[ok] Admin created: id={user.id}  email={user.email}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create an admin user.")
    parser.add_argument("--email",    required=True,              help="Admin email address")
    parser.add_argument("--password", required=True,              help="Plain-text password (will be hashed)")
    parser.add_argument("--name",     default="Administrator",    help="Display name")
    args = parser.parse_args()

    if len(args.password) < 8:
        print("ERROR: password must be at least 8 characters.", file=sys.stderr)
        sys.exit(1)

    asyncio.run(main(args.email, args.password, args.name))
