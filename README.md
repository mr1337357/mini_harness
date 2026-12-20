# AI Harness - Ollama Inline Bash Scripts

A lightweight Python AI harness designed to run inline inside bash scripts, exclusively using Ollama servers for running AI models.

## Overview

This project provides a collection of small Python scripts that can be embedded directly into bash scripts to interact with local or remote Ollama servers. No complex installation or dependencies required—just drop the inline script and use it in your workflow.

## Features

- **Inline Bash Compatibility**: Execute AI functions directly from bash without spawning separate processes
- **Ollama-only**: Works exclusively with Ollama API, no other model providers needed
- **Lightweight**: Minimal Python dependencies for easy integration
- **Bash-friendly Output**: Clean, parsable output formats (JSON or plain text)
- **Error Handling**: Built-in timeout and error handling suitable for script environments

## Requirements

- Python 3.8+
- Ollama server running locally or accessible via HTTP
- `requests` library (`pip install requests`)

## Usage

### Using the inline heredoc (recommended for bash scripts)

```bash
#!/bin/bash

# Example: Get a completion using the inline AI function
completion=$(python3 - <<'EOF'
from ollama import ollama_complete

result = ollama_complete("What is 2+2?")
print(result)
EOF
)

echo "Result: $completion"
```

### Using ai_runner.py directly

```bash
# Quick completion
ai_runner.py complete --model llama2 --prompt "What is the capital of France?"

# Chat conversation  
ai_runner.py chat --model mistral --prompt "Explain quantum physics simply."

# Complete with tools (try this first!)
ai_runner.py complete-tools --model llama3 --prompt "Search for Python files in workspace"

# List available models
ai_runner.py list-models

# Pull a new model
ai_runner.py pull --model codellama

# Delete a model
ai_runner.py delete --model old-model

# Generate embeddings
ai_runner.py embed --text "hello world"
```

## Available Functions

| Function | Description |
|----------|-------------|
| `ollama_chat` | Send a chat message to Ollama |
| `ollama_complete` | Get text completion/generation (no tools) |
| `ollama_complete_with_tools_multiturn` | Completion with tool-use capability |
| `ollama_embed` | Generate embeddings |
| `ollama_list_models` | List available models on the server |

## Installation

Add this to your bash script:

```bash
pip install requests
python3 -c "import sys; print(sys.path)"  # Verify Python is accessible
```

## Example Project Structure

```
ai_harness/
├── ollama.py           # Main Python module with AI functions
├── ai_runner.py        # CLI interface for command-line usage
├── examples.sh         # Example bash scripts using the harness  
├── install.sh          # Cross-platform installation helper
└── README.md           # This documentation file
```

### File Descriptions

- **ollama.py**: Core AI functions that can be imported and used inline in bash scripts
- **ai_runner.py**: Command-line interface with subcommands for chat, complete, list-models, pull, delete, embed
- **examples.sh**: Working examples of bash script integration
- **install.sh**: Installation helper for different platforms

## License

MIT License - Feel free to use in personal or commercial projects.
