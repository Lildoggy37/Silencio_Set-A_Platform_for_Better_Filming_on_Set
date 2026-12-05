"""Create the owner's initial account on a fresh deployment, without email delivery."""
import asyncio
from datetime import UTC, datetime
import os

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from silencio_set.accounts.identity import normalize_display_name, normalize_email
from silencio_set.accounts.models import User
from silencio_set.accounts.passwords import PasswordService, validate_new_password
from silencio_set.core.config import Settings


async def main():
    email = normalize_email(os.environ['BOOTSTRAP_EMAIL']).normalized
    password = validate_new_password(os.environ['BOOTSTRAP_PASSWORD'])
    name = normalize_display_name(os.environ.get('BOOTSTRAP_NAME', '项目负责人'))
    settings = Settings()
    engine = create_async_engine(settings.database_url.get_secret_value(), hide_parameters=True)
    try:
        async with async_sessionmaker(engine)() as session, session.begin():
            if await session.scalar(select(User.id).where(User.email_normalized == email)):
                print('Account already exists; password unchanged.')
                return
            now = datetime.now(UTC)
            session.add(User(email=email, email_normalized=email,
                password_hash=PasswordService().hash(password),
                display_name=name,
                profile_completed_at=now, email_verified_at=now))
        print('Initial account created. Create a crew and assign your production roles in the UI.')
    finally:
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
