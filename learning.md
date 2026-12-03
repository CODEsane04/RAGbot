# Learning Log

## 1. Python Virtual Environments: Creating & Activating (Once and for All)

### Question
How do I create and activate a Python virtual environment, and what is actually happening under the hood?

### Mental Model (What & Why)
- **What it is:** A virtual environment is just a folder (conventionally named `.venv`) inside your project that holds an isolated Python binary and its own `site-packages/` folder for libraries.
- **Why we use it:** Prevents dependency conflicts between projects and keeps your macOS system Python clean. It also ensures `requirements.txt` reflects only what this project actually needs.
- **How activation works:** Running `activate` does **not** launch a background process. It only updates your current shell's `PATH` environment variable (and sets `VIRTUAL_ENV`) so `python` and `pip` resolve to `.venv/bin/` instead of global Python. Because it only modifies the current shell, you must activate it in each new terminal session.

### Step-by-Step (macOS / zsh)

1. **Navigate to your project root** (where you want `.venv` to live):
   ```zsh
   cd "/Users/debjitghorai/AI projects 2027/2. RAG yt chatbot"
   ```

2. **Create the virtual environment** (only needed once per project):
   ```zsh
   python3 -m venv .venv
   ```
   > Naming it `.venv` is standard practice—IDEs auto-detect it, and `.gitignore` templates ignore it by default.

3. **Activate it** (every time you open a new terminal tab):
   ```zsh
   source .venv/bin/activate
   ```

4. **Verify it's active:**
   - Your terminal prompt will show `(.venv)` at the start.
   - Run `which python` — it should point to `.../.venv/bin/python`.

5. **Install packages** (only after activating):
   ```zsh
   pip install -r project_bend/requirements.txt
   ```

6. **Deactivate** (optional, when you want to exit the environment):
   ```zsh
   deactivate
   ```

### Common Gotchas
- **Never commit `.venv/` to Git:** Always add `.venv/` to `.gitignore`.
- **Per-terminal state:** Opening a new terminal tab starts with the default shell `PATH`—run `source .venv/bin/activate` again.
- **Python version matters:** A venv inherits the Python version used to create it. If a package needs Python 3.10+, create the venv using that specific binary (e.g., `python3.11 -m venv .venv`).
