"""Production API entry point for Railway and other container hosts."""
import logging
import os


def main():
    from database import defer_schema, init_schema
    from fabricare_api import app
    from waitress import serve

    port = int(os.environ.get("PORT", "5000"))
    try:
        init_schema()
    except Exception:
        # Scanning does not need the database, so keep serving: account routes answer 503 and
        # /health/ready reports database_connected=false until the database responds.
        # The table setup is retried on the first connection after the database returns.
        defer_schema()
        # Do not expose connection details or credentials in hosted logs.
        logging.error("Database initialization failed. Check the configured database and TLS settings. "
                      "Scanning stays available; sign-in is unavailable until the database responds.")

    if os.environ.get("FABRICARE_SCHEDULER") == "1":
        # Long-running hosts send the weekly care reminders themselves; Vercel uses Cron instead.
        from notifications import start_scheduler
        start_scheduler()

    # Scans hold a lock in fabricare_api, so the shared models still run one scan at a time; the extra
    # threads keep live notification streams and sign-in requests from waiting behind a scan.
    threads = max(2, int(os.environ.get("WAITRESS_THREADS", "8")))
    serve(app, host="0.0.0.0", port=port, threads=threads,
          max_request_body_size=app.config["MAX_CONTENT_LENGTH"])


if __name__ == "__main__":
    main()
