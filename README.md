# Transport Permit Portal

Bilingual transport permit starter based on the supplied reference form.

## Features
- Admin authentication with hashed passwords and CSRF protection.
- PostgreSQL persistence (SQLite fallback for local development).
- Sequential permit numbers.
- Search saved permits.
- Cargo item rows.
- QR code verification endpoint.
- PDF export.

## Deploy on Render
1. Create a PostgreSQL database (Neon or Render) and copy its connection string.
2. Create a Render Web Service from this GitHub repository.
3. Set environment variables in Render:
   - SECRET_KEY: long random secret
   - ADMIN_USERNAME: chosen admin login
   - ADMIN_PASSWORD: strong unique password
   - DATABASE_URL: PostgreSQL connection URL
   - COOKIE_SECURE: true
4. Build command: pip install -r requirements.txt
5. Start command: gunicorn -w 2 -b 0.0.0.0:$PORT app:app

## Production notes
Use HTTPS, keep secrets in hosting environment variables, back up the database, and review privacy before using real personal data. The public QR verification page confirms a permit record and exposes permit number, company, driver and dates. The PDF exporter needs a properly licensed Arabic font and shaping support before official Arabic PDF use.
