# Account Credentials

Passwords and password hashes are intentionally not listed in this repository.

## Existing Accounts

Run `python backend/scripts/migrate_passwords.py` once after upgrading an existing database. The migration is idempotent:

- Student IDs are hashed as one-time temporary passwords.
- Existing faculty passwords are hashed and the legacy plaintext values are cleared.
- Both roles must choose a new password after login.

## Admin Account

Generate a hash with `python backend/scripts/hash_admin_password.py`, then configure:

```env
ADMIN_EMAIL=admin@example.edu
ADMIN_PASSWORD_HASH=<generated hash>
```

Never commit temporary passwords, plaintext passwords, or password hashes.
