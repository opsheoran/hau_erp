from app import app
import os

if __name__ == "__main__":
    port = int(os.getenv('PORT', 5012))
    debug_mode = os.getenv('DEBUG', 'false').lower() == 'true'
    host = os.getenv('HOST', '0.0.0.0')
    use_waitress = os.getenv('USE_WAITRESS', 'true').lower() == 'true' and not debug_mode

    if use_waitress:
        from waitress import serve
        threads = int(os.getenv('WAITRESS_THREADS', 32))
        conn_limit = int(os.getenv('WAITRESS_CONN_LIMIT', 2000))
        backlog = int(os.getenv('WAITRESS_BACKLOG', 2048))
        print(f" * Starting CCS HAU ERP (Waitress WSGI) on http://{host}:{port} [threads={threads}, conn_limit={conn_limit}, backlog={backlog}]")
        serve(
            app,
            host=host,
            port=port,
            threads=threads,
            connection_limit=conn_limit,
            backlog=backlog,
            channel_timeout=60,
            ident='CCS-HAU-ERP',
        )
    else:
        app.run(debug=debug_mode, host=host, port=port, threaded=True)
