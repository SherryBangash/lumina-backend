"""FastAPI backend runner with professional CLI output."""
import os
import uvicorn
from dotenv import load_dotenv

# Load relative .env from this dir
load_dotenv()

# ANSI Color Codes
CYAN = "\033[96m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
BOLD = "\033[1m"
RESET = "\033[0m"

def print_banner():
    print(f"\n{CYAN}{BOLD}========================================================{RESET}")
    print(f"{CYAN}{BOLD}   LUMINA AI - ENTERPRISE BACKEND ENGINE v1.2.0{RESET}")
    print(f"{CYAN}{BOLD}========================================================{RESET}")
    
    backend_url = os.getenv('BACKEND_URL', 'http://localhost:8000')
    db_url = os.getenv('DATABASE_URL', 'sqlite:///./local_dev.db')
    
    # Mask password for security in logs
    if "postgres" in db_url and "@" in db_url:
        parts = db_url.split("@")
        db_url = f"{parts[0].split(':')[0]}:****@{parts[1]}"

    print(f"{BOLD}STATUS:{RESET}     {GREEN}READY{RESET}")
    print(f"{BOLD}API URL:{RESET}    {CYAN}{backend_url}{RESET}")
    print(f"{BOLD}DATABASE:{RESET}   {YELLOW}{db_url}{RESET}")
    print(f"{BOLD}DOCS:{RESET}       {CYAN}{backend_url}/docs{RESET}")
    print(f"{CYAN}--------------------------------------------------------{RESET}\n")

def run():
    print_banner()
    
    # Run the uvicorn server pointing to app.main:app
    port = int(os.getenv("PORT", 8000))
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=port,
        reload=False,  # Set to False for production
        log_level="info",
        proxy_headers=True,
        forwarded_allow_ips="*"
    )

if __name__ == "__main__":
    run()
