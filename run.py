"""
Application Entry Point
AutoBox 11
For local development use
"""
import os
import logging
from dotenv import load_dotenv
from app import create_app

load_dotenv()

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)


def main():
    """Main function"""
    # Create application
    app = create_app()

    # Get runtime configuration
    host = os.environ.get('HOST', '127.0.0.1')
    port = int(os.environ.get('PORT', 5000))
    debug = app.config.get('DEBUG', False)

    print("\n" + "=" * 60)
    print("AutoBox 11")
    print("Sistema de gestão para oficinas mecânicas")
    print("=" * 60)
    print(f"URL: http://{host}:{port}")
    print(f"Depuração: {'ativada' if debug else 'desativada'}")
    print(f"Ambiente: {os.environ.get('FLASK_ENV', 'development')}")
    print("=" * 60 + "\n")

    # Start application
    try:
        app.run(host=host, port=port, debug=debug)
    except KeyboardInterrupt:
        print("\nApplication closed")
    except Exception as e:
        print(f"\nApplication startup failed: {e}")


if __name__ == "__main__":
    main()
