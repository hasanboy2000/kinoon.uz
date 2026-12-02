const { spawn } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");

const venvPython = path.join(
  __dirname,
  ".venv",
  process.platform === "win32" ? "Scripts" : "bin",
  process.platform === "win32" ? "python.exe" : "python"
);
const python = fs.existsSync(venvPython)
  ? venvPython
  : process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");

const server = spawn(python, ["main.py"], {
  cwd: __dirname,
  stdio: "inherit",
  env: process.env
});

server.on("error", (error) => {
  console.error(`Python server could not be started (${python}): ${error.message}`);
  process.exitCode = 1;
});

server.on("exit", (code, signal) => {
  if (signal) {
    console.error(`Python server stopped by signal ${signal}`);
    process.exitCode = 1;
  } else {
    process.exitCode = code ?? 1;
  }
});
