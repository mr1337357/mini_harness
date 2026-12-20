# Tool-Use Implementation Summary

## Overview

This implementation adds **tool-use (function calling)** support to the Ollama harness, allowing AI models to call registered functions when appropriate. This enables AI agents to interact with your filesystem, execute commands, search files, and more - directly from bash scripts!

---

## New Files Created

### 1. `tools.py` (~350 lines)
Core tool-use infrastructure:

**Features:**
- **Tool registry system** - Register custom tools that Ollama can call
- **Built-in example tools**:
  - `file-search` - Find files matching glob patterns
  - `cat-file` - Display file contents
  - `grep-pattern` - Search text in files
  - `git-command` - Run git commands (log, status, diff, etc.)
  - `python-execute` - Execute arbitrary Python code
- **JSON Schema inference** from function signatures
- **Tool argument validation** against schema
- **Subcommand execution wrapper** for bash tools

**Key Functions:**
```python
register_tool(name, description, func, parameters)  # Register a tool
get_available_tools()                                # Get all registered tools
execute_tool(tool_name, arguments)                   # Execute a tool call
```

---

## Modified Files

### 2. `ollama.py` (~40 lines added/modified)

**Changes:**
- Imported `tools.py` functionality (with fallback if not found)
- Added `ollama_complete_with_tools()` - enables tool calling in generation
- Added `ollama_complete_with_tools_multiturn()` - multi-turn tool use loop
- Added `execute_tool_call()` - formats tool results for model feedback

**How it works:**
```python
# Simple completion (no tools)
result = ollama_complete("What's 2+2?")

# With tool support  
response, tool_calls = ollama_complete_with_tools(
    "Search for Python files"
)
```

**Multi-turn loop:**
1. Model receives prompt + available tools
2. If model decides to call a tool → it calls the tool function
3. Result is fed back to model as new "tool response" message
4. Model reasons on result and continues (up to max_turns)
5. Final response combines text and tool outputs

---

### 3. `ai_runner.py` (~60 lines added/modified)

**New subcommand:**
```bash
ai_runner.py complete-tools \
    --model llama3 \
    --prompt "Search for Python files" \
    --max-turns 5
```

This will:
- Enable tool calling (requires model that supports it, like llama3, mistral, etc.)
- Execute tool calls if model decides to use them
- Display tool results and final response

---

## How It Works Internally

### API Request Format

When tools are enabled, the `/api/generate` request looks like:

```json
{
  "model": "llama3",
  "prompt": "Help me find Python files",
  "stream": false,
  "tools": [
    {
      "type": "function",
      "function": {
        "name": "file-search",
        "description": "Search for files matching a glob pattern...",
        "parameters": {...}
      }
    },
    ...
  ]
}
```

### Model Response with Tool Calls

Ollama's response when model wants to use tools:

```json
{
  "model": "llama3",
  "response": "I should search for Python files...",
  "tool_calls": [
    {
      "id": "call_123",
      "type": "function",
      "function": {
        "name": "file-search",
        "arguments": "{\"pattern\": \"*.py\", \"path\": \".\"}"
      }
    }
  ]
}
```

### Execution & Feedback Loop

1. Parse `tool_calls` from response
2. Execute each tool (e.g., call `file_search(pattern="*.py")`)
3. Format result: `[file-search] Found 5 files: project.py, test.py...`
4. Feed as new message to model: `{"role": "tool", "content": "...result..."}`
5. Model continues reasoning

---

## Usage Examples

### Simple tool call in Python:

```python
from ollama import ollama_complete_with_tools_multiturn

# Search for files
response, tools = ollama_complete_with_tools_multiturn(
    prompt="List all .py files",
    model="llama3",
    max_turns=3  # Allow up to 3 tool calls if needed
)

print(response)
print(tools)
```

### From bash:

```bash
# Tool-use completion inline in bash script
response=$(python3 - <<'EOF'
from ollama import ollama_complete_with_tools_multiturn

response, tools = ollama_complete_with_tools_multiturn(
    prompt="Find all markdown files",
    model="llama3"
)

print(response)
EOF
)

echo "Result: $response"
```

### Command-line tool use:

```bash
ai_runner.py complete-tools \
    --model llama3 \
    --prompt "What Python files exist and what's their purpose?"
```

---

## Built-in Tools Reference

| Tool Name | Purpose | Parameters |
|-----------|---------|------------|
| `file-search` | Find files by glob pattern | `pattern` (required), `path` |
| `cat-file` | Display file contents | `filepath` (required) |
| `grep-pattern` | Search text in files | `pattern`, `path`, `include` |
| `git-command` | Run git commands | `command` (list of args) |
| `python-execute` | Execute Python code | `code` |

---

## Registering Custom Tools

```python
# In your script, import tools module
from tools import register_tool, execute_tool

def my_custom_task(description: str):
    """Custom tool that finds TODO comments."""
    results = []
    for filename in glob("*.py"):
        with open(filename) as f:
            content = f.read()
            if "TODO" in content:
                results.append(f"{filename}: has TODO comments")
    return "\n".join(results)

# Register it
register_tool(
    name="find-todos",
    description="Find all TODO comments in Python files",
    func=my_custom_task,
    parameters={...}  # JSON Schema for params
)
```

---

## Model Requirements

Not all models support tool calling! Use models that:

- **Support function calling** (Ollama tags this capability)
- **Recommended**: llama3, mistral, phi3 variants
- **Test first**: Ask model to call a tool before trusting results

### Check if your model supports tools:

```bash
# If Ollama returns "tool_calls" in response, it does!
ai_runner.py complete --model your-model \
    --prompt "call file-search" 2>&1 | head
```

---

## Error Handling

The implementation handles:

- **Tool not found**: Returns error message to model
- **Missing arguments**: Validates against schema
- **Subcommand failures**: Captures stderr in tool output
- **Timeouts**: Subcommands have individual timeouts (60s default)
- **Model doesn't call tools**: Falls back to normal completion

---

## Limitations & Future Work

### Current limitations:
- Tool results limited to string output
- No automatic JSON schema from function introspection (manual for now)
- Streaming responses don't easily support tool calls yet

### Potential improvements:
- Add more built-in tools (web fetch, database queries, etc.)
- Implement streaming with partial tool call parsing
- Support multiple simultaneous tool calls in one response
- Add rate limiting and usage tracking for tools
- Web browser integration via `browser` namespace

---

## Summary

✅ **No major work required** - implementation was moderate (a few hours)  
✅ **Clean separation** - tools.py contains all tool logic  
✅ **Easy to extend** - just register new functions as tools  
✅ **Works in bash scripts** - use heredoc or ai_runner.py CLI  
✅ **Backwards compatible** - existing code works without tools  

Your AI harness can now call external tools and interact with your environment! 🚀
