"""
VivaVoice - Secure Interactive Code Runner

Features:
- FastAPI WebSocket communication
- Docker-based code execution
- Interactive standard input
- Real-time standard output
- Execution timeout
- Output-size restriction
- Docker container cleanup
- Non-root execution
- CPU, memory and process restrictions
"""

import asyncio
import base64
import os
import tempfile
import traceback

from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect


# =====================================================
# 1. APPLICATION CONFIGURATION
# =====================================================

app = FastAPI(
    title="VivaVoice Code Runner",
    description="Interactive Docker-based programming terminal",
    version="2.0"
)

DOCKER_BIN = os.getenv("DOCKER_BIN", "docker")

MAX_CODE_CHARS = 20_000

MAX_INPUT_CHARS = 4_096

MAX_OUTPUT_BYTES = 100_000

EXECUTION_TIMEOUT = 60

CLEANUP_TIMEOUT = 5


# =====================================================
# 2. SUPPORTED LANGUAGES
# =====================================================

LANGUAGES = {

    "Python": {
        "image": "python:3.12-alpine",
        "file": "main.py",
        "command": "python -u /tmp/main.py"
    },

    "C": {
        "image": "gcc:14",
        "file": "main.c",
        "command": "gcc /tmp/main.c -o /tmp/program && exec /tmp/program"
    },

    "C++": {
        "image": "gcc:14",
        "file": "main.cpp",
        "command": "g++ /tmp/main.cpp -o /tmp/program && exec /tmp/program"
    },

    "Java": {
        "image": "eclipse-temurin:21",
        "file": "Main.java",
        "command": "cd /tmp && javac Main.java && exec java Main"
    },

    "JavaScript": {
        "image": "node:22-alpine",
        "file": "main.js",
        "command": "node /tmp/main.js"
    },

    "PHP": {
        "image": "php:8.3-cli",
        "file": "main.php",
        "command": "php /tmp/main.php"
    },

    "Ruby": {
        "image": "ruby:3.3-alpine",
        "file": "main.rb",
        "command": "ruby /tmp/main.rb"
    },

    "Go": {
        "image": "golang:1.23-alpine",
        "file": "main.go",
        "command": "cd /tmp && go run main.go"
    },

    "Rust": {
        "image": "rust:1.83",
        "file": "main.rs",
        "command": "cd /tmp && rustc main.rs -o /tmp/program && exec /tmp/program"
    }
}


# =====================================================
# 3. HOME ROUTE
# =====================================================

@app.get("/")
async def home():

    return {
        "application": "VivaVoice Code Runner",
        "status": "running",
        "version": "2.0",
        "supported_languages": list(LANGUAGES.keys())
    }


# =====================================================
# 4. WEBSOCKET SEND HELPER
# =====================================================

async def safe_send(websocket, message, send_lock):

    try:

        async with send_lock:

            await websocket.send_text(message)

        return True

    except Exception:

        return False


# =====================================================
# 5. CREATE CID FILE
# =====================================================

def create_cid_file():

    """
    Docker writes its container ID into this file.

    We use the ID later to stop the actual container,
    rather than only killing the Docker CLI process.
    """

    file_descriptor, path = tempfile.mkstemp(
        prefix="vivavoice_",
        suffix=".cid"
    )

    os.close(file_descriptor)

    # Docker expects a new file path.
    os.unlink(path)

    return path


# =====================================================
# 6. READ CONTAINER ID
# =====================================================

async def read_container_id(cid_path):

    deadline = asyncio.get_running_loop().time() + 2

    while asyncio.get_running_loop().time() < deadline:

        try:

            container_id = Path(cid_path).read_text(
                encoding="utf-8"
            ).strip()

            if container_id:
                return container_id

        except (FileNotFoundError, OSError):
            pass

        await asyncio.sleep(0.05)

    return None


# =====================================================
# 7. RUN DOCKER MANAGEMENT COMMAND
# =====================================================

async def docker_command(*args):

    process = None

    try:

        process = await asyncio.create_subprocess_exec(

            DOCKER_BIN,
            *args,

            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL
        )

        await asyncio.wait_for(
            process.wait(),
            timeout=CLEANUP_TIMEOUT
        )

    except FileNotFoundError:

        return False

    except asyncio.TimeoutError:

        if process and process.returncode is None:

            process.kill()

            await process.wait()

        return False

    except Exception:

        return False

    return process.returncode == 0


# =====================================================
# 8. STOP AND REMOVE CONTAINER
# =====================================================

async def stop_container(cid_path, process=None):

    """
    Stop the actual Docker container first.

    Killing only the Docker CLI process is not enough.
    """

    container_id = await read_container_id(cid_path)

    if container_id:

        await docker_command(
            "kill",
            container_id
        )

        await docker_command(
            "rm",
            "-f",
            container_id
        )

    # Also stop the Docker CLI if it is still running.

    if process and process.returncode is None:

        try:

            await asyncio.wait_for(
                process.wait(),
                timeout=CLEANUP_TIMEOUT
            )

        except asyncio.TimeoutError:

            process.kill()

            await process.wait()


# =====================================================
# 9. BUILD DOCKER COMMAND
# =====================================================

def build_docker_command(language, code, cid_path):

    config = LANGUAGES[language]

    encoded_code = base64.b64encode(
        code.encode("utf-8")
    ).decode("ascii")

    # The source code is base64-encoded.
    # Only fixed filenames and fixed commands are used.

    shell_command = (

        f"printf '%s' {encoded_code} | base64 -d "
        f"> /tmp/{config['file']} && "

        f"exec {config['command']}"

    )

    docker_args = [

        DOCKER_BIN,

        "run",

        "--rm",

        "-i",

        "--cidfile",
        cid_path,

        # No external network access.

        "--network=none",

        # Memory and CPU restrictions.

        "--memory=256m",
        "--memory-swap=256m",
        "--cpus=0.5",

        # Process restrictions.

        "--pids-limit=64",

        # Read-only container filesystem.

        "--read-only",

        # Temporary writable directory.

        "--tmpfs",
        "/tmp:rw,exec,nosuid,nodev,size=64m,mode=1777",

        # Security restrictions.

        "--security-opt=no-new-privileges",
        "--cap-drop=ALL",

        # Run as an unprivileged user.

        "--user=65534:65534",

        # Restrict file creation and open files.

        "--ulimit=nofile=64:64",
        "--ulimit=core=0",
        "--ulimit=fsize=16777216:16777216",

        # Writable temporary home/cache paths.

        "--env=HOME=/tmp",
        "--env=TMPDIR=/tmp",
        "--env=GOCACHE=/tmp/gocache",
        "--env=GOPATH=/tmp/gopath",

        config["image"],

        "sh",
        "-lc",

        shell_command
    ]

    return docker_args


# =====================================================
# 10. MAIN WEBSOCKET TERMINAL
# =====================================================

@app.websocket("/ws")
async def terminal(websocket: WebSocket):

    await websocket.accept()

    process = None

    input_task = None
    output_task = None
    wait_task = None

    cid_path = None

    send_lock = asyncio.Lock()

    output_limit_event = asyncio.Event()

    normal_exit = False

    disconnected = False

    try:

        # ---------------------------------------------
        # Receive execution request
        # ---------------------------------------------

        try:

            request = await asyncio.wait_for(
                websocket.receive_json(),
                timeout=10
            )

        except asyncio.TimeoutError:

            await safe_send(
                websocket,
                "Request timeout. Please try again.",
                send_lock
            )

            return

        if not isinstance(request, dict):

            await safe_send(
                websocket,
                "Invalid request.",
                send_lock
            )

            return

        if request.get("type") != "start":

            await safe_send(
                websocket,
                "Invalid execution request.",
                send_lock
            )

            return

        language = request.get("language")

        code = request.get("code", "")

        # ---------------------------------------------
        # Validate language
        # ---------------------------------------------

        if language not in LANGUAGES:

            await safe_send(
                websocket,
                "Unsupported programming language.",
                send_lock
            )

            return

        # ---------------------------------------------
        # Validate code
        # ---------------------------------------------

        if not isinstance(code, str) or not code.strip():

            await safe_send(
                websocket,
                "Please enter some code.",
                send_lock
            )

            return

        if len(code) > MAX_CODE_CHARS:

            await safe_send(
                websocket,
                "Code size limit exceeded.",
                send_lock
            )

            return

        # ---------------------------------------------
        # Prepare Docker command
        # ---------------------------------------------

        cid_path = create_cid_file()

        docker_args = build_docker_command(
            language,
            code,
            cid_path
        )

        await safe_send(
            websocket,
            "Starting your program...\r\n",
            send_lock
        )

        print(
            f"[VivaVoice] Starting {language} execution."
        )

        # ---------------------------------------------
        # Start Docker process
        # ---------------------------------------------

        process = await asyncio.create_subprocess_exec(

            *docker_args,

            stdin=asyncio.subprocess.PIPE,

            stdout=asyncio.subprocess.PIPE,

            stderr=asyncio.subprocess.STDOUT

        )

        # =============================================
        # 11. OUTPUT HANDLER
        # =============================================

        async def send_output():

            output_size = 0

            while True:

                data = await process.stdout.read(2048)

                if not data:
                    break

                output_size += len(data)

                if output_size > MAX_OUTPUT_BYTES:

                    await safe_send(
                        websocket,
                        "\r\nOutput limit reached. Stopping program.\r\n",
                        send_lock
                    )

                    output_limit_event.set()

                    break

                text = data.decode(
                    "utf-8",
                    errors="replace"
                )

                if not await safe_send(
                    websocket,
                    text,
                    send_lock
                ):

                    break


        # =============================================
        # 12. INPUT HANDLER
        # =============================================

        async def receive_input():

            while True:

                try:

                    message = await websocket.receive_text()

                except WebSocketDisconnect:

                    return "disconnected"

                if len(message) > MAX_INPUT_CHARS:

                    await safe_send(
                        websocket,
                        "\r\nInput too long. Try a shorter value.\r\n",
                        send_lock
                    )

                    continue

                if process.returncode is not None:

                    return "finished"

                if process.stdin is None:

                    return "closed"

                try:

                    process.stdin.write(
                        (message + "\n").encode("utf-8")
                    )

                    await process.stdin.drain()

                except (BrokenPipeError, ConnectionResetError):

                    return "closed"


        # =============================================
        # 13. START BACKGROUND TASKS
        # =============================================

        output_task = asyncio.create_task(
            send_output()
        )

        input_task = asyncio.create_task(
            receive_input()
        )

        wait_task = asyncio.create_task(
            process.wait()
        )

        output_limit_task = asyncio.create_task(
            output_limit_event.wait()
        )

        # =============================================
        # 14. MONITOR EXECUTION
        # =============================================

        loop = asyncio.get_running_loop()

        deadline = loop.time() + EXECUTION_TIMEOUT

        while not wait_task.done():

            remaining = deadline - loop.time()

            if remaining <= 0:

                await safe_send(
                    websocket,
                    "\r\nExecution timed out (60 seconds).\r\n",
                    send_lock
                )

                break

            watched_tasks = {
                wait_task,
                output_limit_task
            }

            if not input_task.done():
                watched_tasks.add(input_task)

            done, pending = await asyncio.wait(

                watched_tasks,

                timeout=remaining,

                return_when=asyncio.FIRST_COMPLETED
            )

            if not done:

                await safe_send(
                    websocket,
                    "\r\nExecution timed out (60 seconds).\r\n",
                    send_lock
                )

                break

            if wait_task in done:

                normal_exit = True

                break

            if output_limit_task in done:

                break

            if input_task in done:

                input_result = input_task.result()

                if input_result == "disconnected":

                    disconnected = True

                    print(
                        "[VivaVoice] Browser disconnected. "
                        "Stopping execution."
                    )

                    break

                # If stdin closed but the program continues,
                # keep waiting for the process with the same deadline.
                continue

        # =============================================
        # 15. CLEANUP IF REQUIRED
        # =============================================

        if not normal_exit:

            await stop_container(
                cid_path,
                process
            )

        # ---------------------------------------------
        # Wait for process completion
        # ---------------------------------------------

        if wait_task and not wait_task.done():

            try:

                await asyncio.wait_for(
                    wait_task,
                    timeout=CLEANUP_TIMEOUT
                )

            except asyncio.TimeoutError:

                await stop_container(
                    cid_path,
                    process
                )

        # ---------------------------------------------
        # Stop input handling
        # ---------------------------------------------

        if input_task and not input_task.done():

            input_task.cancel()

        # ---------------------------------------------
        # Allow pending output to finish
        # ---------------------------------------------

        if output_task:

            try:

                await asyncio.wait_for(
                    output_task,
                    timeout=CLEANUP_TIMEOUT
                )

            except asyncio.TimeoutError:

                output_task.cancel()

        # ---------------------------------------------
        # Report result
        # ---------------------------------------------

        if not disconnected:

            return_code = (
                process.returncode
                if process.returncode is not None
                else -1
            )

            await safe_send(
                websocket,
                f"\r\nProgram exited with code: {return_code}\r\n",
                send_lock
            )

            print(
                f"[VivaVoice] {language} finished. "
                f"Exit code: {return_code}"
            )


    # =================================================
    # 16. ERROR HANDLING
    # =================================================

    except FileNotFoundError:

        print("[VivaVoice] Docker executable not found.")

        await safe_send(
            websocket,
            "\r\nDocker CLI not found. Check Docker installation.\r\n",
            send_lock
        )

    except WebSocketDisconnect:

        disconnected = True

        print(
            "[VivaVoice] Browser terminal disconnected."
        )

    except Exception as error:

        print(
            "\n========== TERMINAL SERVER ERROR =========="
        )

        print(repr(error))

        traceback.print_exc()

        print(
            "============================================"
        )

        await safe_send(
            websocket,
            "\r\nAn internal code-runner error occurred.\r\n",
            send_lock
        )

    # =================================================
    # 17. FINAL CLEANUP
    # =================================================

    finally:

        tasks = [
            input_task,
            output_task,
            wait_task
        ]

        for task in tasks:

            if task and not task.done():

                task.cancel()

        pending_tasks = [
            task
            for task in tasks
            if task is not None
        ]

        if pending_tasks:

            await asyncio.gather(
                *pending_tasks,
                return_exceptions=True
            )

        # Stop the real container if execution did not finish normally.

        if process is not None and not normal_exit:

            await stop_container(
                cid_path,
                process
            )

        # Remove temporary container ID file.

        if cid_path:

            try:

                os.remove(cid_path)

            except FileNotFoundError:
                pass

            except OSError:
                pass

        try:

            await websocket.close()

        except Exception:
            pass