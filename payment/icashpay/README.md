# iCashPay keys setup

This folder must not contain real keys in git.

- payment/key.txt is ignored by .gitignore.
- Use environment variables to override values if key.txt is missing:
  - ICASH_MID
  - ICASH_AES_KEY
  - ICASH_AES_IV
  - ICASH_AES_KEY_ID
- If you need to use key.txt locally, copy key.example.txt to key.txt and fill values securely.
- For production, set env vars instead of files.

Security tips:
- Never commit private keys or tokens.
- Rotate secrets if they were ever committed.
- Use a secret manager (Railway, Docker secrets, etc.).
