"""Start the web interface and open it in the browser.

    python start_app.py        (or double-click start_app.bat on Windows)

Starts Streamlit from this folder, waits until the page answers, then opens the browser.
Keep the window open while you use the page; close it (or press Ctrl+C) to stop.
"""
import os
import socket
import subprocess
import sys
import time
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = 8501


def port_open(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def main():
    port = PORT
    while port_open(port) and port < PORT + 10:      # an earlier copy still running: use the next port
        port += 1
    cmd = [sys.executable, "-m", "streamlit", "run", os.path.join(HERE, "app.py"),
           "--server.headless", "true", "--server.port", str(port), "--browser.gatherUsageStats", "false"]
    print("Starting the Math illustrator ...")
    proc = subprocess.Popen(cmd, cwd=HERE)
    url = f"http://localhost:{port}"
    for _ in range(120):                              # up to 60 s
        if proc.poll() is not None:
            print("\nThe server stopped unexpectedly; see the messages above.")
            print("Check that the packages are installed:  python -m pip install -r requirements.txt")
            input("Press Enter to close.")
            sys.exit(1)
        if port_open(port):
            break
        time.sleep(0.5)
    else:
        print(f"\nThe server did not answer within a minute. Try opening {url} yourself.")
    print(f"\nThe page is running at {url}")
    print("Keep this window open while you use it. Close it or press Ctrl+C to stop.\n")
    webbrowser.open(url)
    try:
        proc.wait()
    except KeyboardInterrupt:
        proc.terminate()


if __name__ == "__main__":
    main()
