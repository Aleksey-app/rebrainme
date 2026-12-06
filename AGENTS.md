Project: incident-mcp
MCP server on FastMCP for incident analysis. Next to it (../lesson_4/) there is
a stand — a system that this server reads. The stand's code does NOT belong to this project.
Stack
Python 3.12, uv package manager
fastmcp, asyncpg, pydantic-settings; ruff — linter and formatter
Iron rules
stdout is sacred: NO print() or logs to stdout — only the MCP protocol.
Logs exclusively to stderr (logging with stream=sys.stderr).
Connection to Postgres: one global asyncpg pool for the entire process,
lazily created via get_pool(). You must not open a new connection for each call.
All settings — via pydantic-settings from .env. Do not hardcode anything.
Each tool is declared with the @mcp.tool decorator with a clear docstring
(what it does, when to apply it, what it does not do).
DB/file errors must not crash the server: catch them and return a
structured error message.
Do not run any asynchronous DB functions via asyncio.run() inside a tool —
use an approach compatible with FastMCP.
Forbidden
Creating, modifying, or deleting anything in ../lesson_4/ (the stand)
Installing packages via pip, changing the global environment
Adding new dependencies without an explicit request
Committing .env
Check before finishing a task
uv run ruff format .
uv run ruff check --fix .
uv run incident-mcp starts and stays silent in stdout
