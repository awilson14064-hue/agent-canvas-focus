"""Identity shared by the Windows shell shortcut and the running Qt host."""

from pathlib import Path

APP_NAME = "Agent Canvas"
APP_ID = "AgentCanvas.Desktop"
DESCRIPTION = "See your agent’s actions in live diagrams."
ICON = Path(__file__).resolve().parents[1] / "assets/branding/agent-canvas-app.ico"
