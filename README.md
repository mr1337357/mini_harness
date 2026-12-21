# Mini Harness - Ollama CLI Tool

A lightweight Python CLI tool to interact with Ollama servers.

## Installation

Make sure you have Python 3.x installed, then run:

```bash
python tiny_harness.py --help
```

No additional installation needed - just run the script directly.

## Quick Start

### Basic Usage

**Say hello to a model:**

```bash
python tiny_harness.py -m qwen3.5:4b -a complete -p "say hello"
```

### List Available Models

Check which models are available on your Ollama server:

```bash
python tiny_harness.py -u http://localhost:11434 -a list_models
```

### Configuration File (Optional)

Create a `config.json` file to store your default settings:

```json
{
  "url": "http://localhost:11434",
  "model": "qwen3.5:4b"
}
```

Then use it with:

```bash
python tiny_harness.py -c config.json -p "Your prompt here"
```

## CLI Arguments

### Core Arguments

| Short | Long         | Description                                    | Default              |
|-------|--------------|------------------------------------------------|----------------------|
| `-u`  | `--url`      | Ollama server URL                              | http://localhost:11434 |
| `-m`  | `--model`    | Model name to use                              | None                 |
| `-c`  | `--config`   | Path to config JSON file                       | None                 |
| `-a`  | `--action`   | Action: complete, chat, embed, list_models...  | complete             |

### Action-Specific Arguments

- **complete**: uses `-p --prompt` (text to complete)
- **chat**: uses either `-p --prompt` or `--messages` (JSON array of messages)
- **embed**: uses `-t --text` (text to embed)
- **list_models**: optional `-l --limit` for pagination

### Additional Options

| Short | Long         | Description           | Default |
|-------|--------------|----------------------|---------|
| `-s`  | `--system`   | System prompt        | None    |
| `-l`  | `--limit`    | Number of models to list | 5     |

## Examples

### Text Completion

```bash
# Simple completion
python tiny_harness.py -m llama3.1:8b -a complete -p "Write a poem about Python"

# With system prompt
python tiny_harness.py -m mistral -a complete -s "You are a helpful assistant." -p "Hello!"
```

### Chat

```bash
# Simple chat message
python tiny_harness.py -m llama3.1:8b -a chat -p "What is 2+2?"

# Multi-turn chat with JSON messages
python tiny_harness.py -m llama3.1:8b -a chat --messages '[{"role": "user", "content": "Hello"}]'
```

### Embeddings

```bash
python tiny_harness.py -m nomic-embed-text -a embed -t "The quick brown fox jumps over the lazy dog"
```

## Examples

### Text Completion

```bash
# Simple completion
python tiny_harness.py -m llama3.1:8b -a complete -p "Write a poem about Python"

# With system prompt
python tiny_harness.py -m mistral -a complete -s "You are a helpful assistant." -p "Hello!"
```

### Chat

```bash
# Simple chat message
python tiny_harness.py -m llama3.1:8b -a chat -p "What is 2+2?"

# Multi-turn chat with JSON messages
python tiny_harness.py -m llama3.1:8b -a chat --messages '[{"role": "user", "content": "Hello"}]'
```

### Embeddings

```bash
python tiny_harness.py -m nomic-embed-text -a embed -t "The quick brown fox jumps over the lazy dog"
```

### Model Management

```bash
# List all models
python tiny_harness.py -u http://10.0.0.143:11434 -a list_models

# Pull a new model
python tiny_harness.py -u http://10.0.0.143:11434 -a pull -m qwen3.5:4b
```

## Tool Support (Beta)

This harness supports tool-calling when configured properly. The builtin tools include:

- **shell**: Execute shell commands (e.g., `ls`, `cat`, `grep`)
- **generate_image**: Generate images from text prompts

### Enable Tools via Config

Create a config file with `allowed_tools`:

```json
{
  "roles": {
    "with-tools": {
      "model": "qwen3.5:4b",
      "system": "You can use shell and generate_image tools.",
      "allowed_tools": ["shell", "generate_image"]
    },
    "no-tools": {
      "model": "llama3.1:8b",
      "allowed_tools": []  // Block all tools
    }
  }
}
```

Usage:
```bash
python tiny_harness.py -c config.json -r with-tools -a chat --messages '...'
```

### Creating Custom Tools

Add your own functions to `ollama.py` and register them in the config. See `create_tool_from_function()` helper for automatic schema generation from Python function signatures.

## Notes

- The first argument is the **action** (`-a`), followed by action-specific options
- Use `-p` for simple text prompts, `--messages` for JSON chat messages
- You can override config file settings with direct arguments
- For remote servers, include the port in the URL (e.g., `http://10.0.0.143:11434`)
