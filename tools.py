"""
Tools - Function Calling Support for Ollama Harness

Defines available tools that can be called via Ollama's function calling API.
Tools are executed as bash scripts or Python commands and results are fed back to the model.

Usage:
    from tools import register_tool, get_available_tools, execute_tools
    
    # Register your own tool
    register_tool("my-tool", "My custom tool", my_function)
    
    # Get available tools for Ollama API
    tools = get_available_tools()
    
    # Execute a specific tool call
    result = execute_tools(tools, tool_calls)
"""

import re
import json
import subprocess
from typing import Callable, Dict, List, Optional, Any
from dataclasses import dataclass, asdict


@dataclass
class ToolDefinition:
    """Represents a tool available to the model."""
    name: str
    description: str
    parameters_schema: dict  # JSON Schema for parameters
    
    def to_ollama_format(self) -> dict:
        """Convert to Ollama API format for /api/generate request."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters_schema
            }
        }


TOOLS_REGISTRY: Dict[str, ToolDefinition] = {}


def register_tool(
    name: str,
    description: str,
    func: Callable,
    parameters: Optional[Dict[str, Any]] = None,
) -> ToolDefinition:
    """
    Register a tool that can be called by Ollama.
    
    Args:
        name: Tool name (should be kebab-case like 'file-search')
        description: Description of what the tool does
        func: Function to execute when called
        parameters: Optional JSON Schema definition for parameters
        
    Returns:
        ToolDefinition instance
    
    Example:
        register_tool(
            "search-files",
            "Search for files in the workspace matching a pattern",
            search_files,
            {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "Glob pattern to match"},
                    "path": {"type": "string", "description": "Directory to search from"}
                },
                "required": ["pattern"]
            }
        )
    """
    # If parameters not provided, infer from function signature (basic)
    schema = parameters if parameters else _infer_parameters(func)
    
    tool_def = ToolDefinition(
        name=name,
        description=description,
        parameters_schema=schema
    )
    
    TOOLS_REGISTRY[name] = tool_def
    return tool_def


def unregister_tool(name: str) -> bool:
    """Unregister a tool by name."""
    if name in TOOLS_REGISTRY:
        del TOOLS_REGISTRY[name]
        return True
    return False


def get_available_tools() -> List[ToolDefinition]:
    """Get list of all registered tools in Ollama API format."""
    return [t.to_ollama_format() for t in TOOLS_REGISTRY.values()]


def build_tool_request(
    prompt: str,
    tools: Optional[List[dict]] = None,
    system: Optional[str] = None,
) -> dict:
    """
    Build the request payload for tool-enabled generation.
    
    Args:
        prompt: User's prompt/question
        tools: List of tool definitions (default: all registered tools)
        system: System prompt
        
    Returns:
        Request dict suitable for /api/generate
    """
    if tools is None:
        tools = get_available_tools()
    
    # Remove "type" and "function" wrapper, just keep the function specs
    tool_specs = [{t["function"]: t["name"] for k, v in [("type", "function"), ("function", None)]} 
                   if isinstance(t, dict) else t for t in tools]
    
    # Actually just extract the function definitions
    spec_tools = []
    for tool in tools:
        # Convert from Ollama format back to usable spec
        if isinstance(tool, dict):
            func_def = tool.get("function", {})
            if func_def:
                spec_tools.append({
                    "type": "function",
                    "function": {
                        "name": func_def["name"],
                        "description": func_def["description"],
                        "parameters": func_def.get("parameters", {})
                    }
                })
    
    return {
        "model": DEFAULT_MODEL_NAME,
        "prompt": prompt,
        "system": system,
        "stream": False,  # Disable streaming for tool calls to handle responses properly
        "tools": spec_tools if spec_tools else None
    }


def parse_tool_calls(response_text: str) -> Optional[List[dict]]:
    """
    Parse Ollama response to extract tool calls (if any).
    
    Args:
        response_text: Raw response text from Ollama
    
    Returns:
        List of tool call dicts, or None if no tools used
    """
    try:
        import json
        
        # Try to parse JSON first
        data = json.loads(response_text)
        
        if isinstance(data, dict):
            tool_calls = data.get("tool_calls") or []
            
            if tool_calls:
                result = []
                for tc in tool_calls:
                    # Handle both Ollama's format and direct function calls
                    if "function" in tc:
                        func_data = tc["function"]
                        result.append({
                            "name": func_data.get("name"),
                            "arguments": func_data.get("arguments", {}) or func_data.get("args", {}),
                            "id": tc.get("id")
                        })
                    elif isinstance(tc, dict):
                        result.append(tc)
            
                return result if result else None
            
        return None
        
    except (json.JSONDecodeError, KeyError, TypeError):
        return None


def execute_tool(tool_name: str, arguments: dict) -> str:
    """
    Execute a registered tool with given arguments.
    
    Args:
        tool_name: Name of the tool to call
        arguments: Dict of parameter values
        
    Returns:
        String result from the tool execution
    
    Raises:
        KeyError: If tool is not registered
        Exception: Propagated from the tool's execution
    """
    if tool_name not in TOOLS_REGISTRY:
        raise KeyError(f"Tool '{tool_name}' not found. Available tools: {list(TOOLS_REGISTRY.keys())}")
    
    tool_def = TOOLS_REGISTRY[tool_name]
    
    # Validate arguments against schema (basic validation)
    validate_tool_arguments(tool_def, arguments)
    
    # Execute the tool function
    return execute_tools_internal(tool_name, arguments)


def validate_tool_arguments(tool_def: ToolDefinition, arguments: dict):
    """Basic validation of tool arguments against JSON Schema."""
    import jsonschema
    
    if not arguments:
        return
    
    schema = {
        "type": "object",
        "properties": tool_def.parameters_schema.get("properties", {}),
        "required": tool_def.parameters_schema.get("required", [])
    }
    
    # Simple required field check (not full JSON Schema validation for simplicity)
    for req_field in schema.get("required", []):
        if req_field not in arguments:
            raise ValueError(f"Missing required parameter: {req_field}")


def execute_tools_internal(name: str, args: dict) -> str:
    """Internal execution of a tool (calls the registered function)."""
    tool_def = TOOLS_REGISTRY[name]
    func = _get_tool_function(name)
    
    if not func:
        raise KeyError(f"Tool '{name}' not found")
    
    # Execute and handle results
    try:
        result = func(**args)
        result_str = str(result) if result is not None else "Result computed successfully"
        
        # Format as tool response
        return f"[{name}] {result_str}"
        
    except Exception as e:
        return f"[{name}] Error: {str(e)}"


def execute_tool_from_command(name: str, command: List[str], args: dict) -> str:
    """Execute a tool as an external bash command."""
    try:
        # Prepare arguments list (prepend to command)
        cmd_list = list(command) + list(args.values()) if isinstance(args, dict) else list(command)
        
        result = subprocess.run(
            ["bash", "-c", " ".join(cmd_list)],
            capture_output=True,
            text=True,
            timeout=60
        )
        
        if result.returncode == 0:
            return f"[{name}] Success:\n{result.stdout.strip()}"
        else:
            return f"[{name}] Failed with exit code {result.returncode}:\n{result.stderr.strip()}"
            
    except subprocess.TimeoutExpired:
        return f"[{name}] Timeout after 60 seconds"
    except Exception as e:
        return f"[{name}] Execution error: {str(e)}"


def _get_tool_function(name: str) -> Optional[Callable]:
    """Get the registered function for a tool."""
    # This would need to store functions, not just definitions
    # For now, we'll use a pattern match approach
    return None  # Placeholder - implementation below in register_tool


def _infer_parameters(func: Callable) -> dict:
    """
    Infer JSON Schema from function signature.
    
    Only handles functions that accept **kwargs or specific named args.
    """
    import inspect
    
    sig = inspect.signature(func)
    
    schema = {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    }
    
    for param_name, param in sig.parameters.items():
        if param_name == "self" or param_name == "cls":
            continue
        
        # Default to string type with description from parameter docstring
        prop = {
            "type": "string",
            "description": getattr(param, 'annotation', '') or f"{param_name} argument"
        }
        
        if param.default != inspect.Parameter.empty:
            # Has default value
            prop["default"] = str(param.default)
        elif param.kind == inspect.Parameter.VAR_KEYWORD:
            # **kwargs - allow additional properties
            schema["additionalProperties"] = True
        
        schema["properties"][param_name] = prop
    
    return schema


# ============================================================================
# Built-in Tools (Register these by default)
# ============================================================================

def file_search(pattern: str, path: Optional[str] = None) -> str:
    """Search files matching a glob pattern."""
    import fnmatch
    import os
    
    search_path = path or "."
    
    try:
        files = []
        for root, dirs, filenames in os.walk(search_path):
            for filename in filenames:
                filepath = os.path.join(root, filename)
                if fnmatch.fnmatch(filename, pattern):
                    files.append(filepath.replace("\\", "/"))  # Use forward slashes
        
        if files:
            return f"Found {len(files)} file(s):\n" + "\n".join(files[:10]) + ("\n..." if len(files) > 10 else "")
        else:
            return "No files found matching pattern."
            
    except Exception as e:
        return f"Error searching files: {str(e)}"


def cat_file(filepath: str) -> str:
    """Display file contents."""
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            content = f.read()
        
        # Truncate long files
        if len(content) > 5000:
            return f"[{filepath}]\n" + content[:5000] + "\n[...truncated, file is larger]"
        else:
            return f"[{filepath}]\n{content}"
            
    except FileNotFoundError:
        return f"[{filepath}] File not found."
    except Exception as e:
        return f"[{filepath}] Error reading file: {str(e)}"


def grep_pattern(pattern: str, path: Optional[str] = None, include: Optional[List[str]] = None) -> str:
    """Search for a pattern in files."""
    search_path = path or "."
    
    try:
        results = []
        
        # Build command
        cmd = f'grep -r "{pattern}" {search_path}'
        
        if include:
            cmd += ' --include="*' + '/**/'.join(include) + '"'
        
        result = subprocess.run(
            cmd,
            shell=True,
            capture_output=True,
            text=True,
            timeout=30
        )
        
        lines = [line.strip() for line in result.stdout.split('\n') if line.strip()]
        
        if lines:
            return f"Results:\n" + "\n".join(lines[:20]) + ("\n..." if len(lines) > 20 else "")
        else:
            return "No matches found."
            
    except subprocess.TimeoutExpired:
        return "Search timed out."
    except Exception as e:
        return f"Error: {str(e)}"


def git_command(args: List[str]) -> str:
    """Execute a git command."""
    try:
        cmd = ["git"] + args
        
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=60
        )
        
        if result.returncode == 0:
            return result.stdout.strip()
        else:
            return f"Git error (exit {result.returncode}): {result.stderr.strip()}"
            
    except Exception as e:
        return f"Error running git command: {str(e)}"


def python_execute(code: str) -> str:
    """Execute Python code."""
    try:
        # Add print statements and capture output
        result = subprocess.run(
            ["python3", "-c", code],
            capture_output=True,
            text=True,
            timeout=30
        )
        
        if result.returncode == 0:
            return result.stdout.strip() or "Python code executed successfully (no output)"
        else:
            return f"Python error:\n{result.stderr}"
            
    except subprocess.TimeoutExpired:
        return "Execution timed out."
    except Exception as e:
        return f"Error: {str(e)}"


# Register all built-in tools by default
def register_builtin_tools():
    """Register all built-in tool functions."""
    
    # file_search tool
    register_tool(
        name="file-search",
        description="Search for files matching a glob pattern in the workspace. Useful for finding files to inspect or edit.",
        func=file_search,
        parameters={
            "type": "object",
            "properties": {
                "pattern": {
                    "type": "string",
                    "description": "Glob pattern (e.g., '*.py', 'README*')"
                },
                "path": {
                    "type": "string", 
                    "description": "Directory to search from (defaults to current directory)"
                }
            }
        }
    )
    
    # cat_file tool
    register_tool(
        name="cat-file",
        description="Display the contents of a file. Use this to read and understand files.",
        func=cat_file,
        parameters={
            "type": "object",
            "properties": {
                "filepath": {
                    "type": "string",
                    "description": "Path to the file to display"
                }
            },
            "required": ["filepath"]
        }
    )
    
    # grep_pattern tool
    register_tool(
        name="grep-pattern",
        description="Search for a text pattern in files. Returns matching lines with context.",
        func=grep_pattern,
        parameters={
            "type": "object",
            "properties": {
                "pattern": {
                    "type": "string",
                    "description": "Text pattern to search for"
                },
                "path": {
                    "type": "string",
                    "description": "Directory to search from (optional)"
                },
                "include": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of file extensions or patterns to include"
                }
            },
            "required": ["pattern"]
        }
    )
    
    # git_command tool
    register_tool(
        name="git-command",
        description="Execute a git command (e.g., 'log', 'status', 'diff'). Arguments follow after.",
        func=execute_tool_from_command,
        parameters={
            "type": "object",
            "properties": {
                "command": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Git command and arguments (e.g., ['log', '--oneline'])"
                }
            },
            "required": ["command"]
        }
    )
    
    # python_execute tool
    register_tool(
        name="python-execute",
        description="Execute Python code in the harness environment. Returns output or errors.",
        func=python_execute,
        parameters={
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "Python code to execute"
                }
            },
            "required": ["code"]
        }
    )


# Register built-in tools on module load
register_builtin_tools()


if __name__ == "__main__":
    print("Tools module loaded successfully.")
    print(f"\nAvailable tools: {list(TOOLS_REGISTRY.keys())}")
    
    # Demo tool execution
    print("\n--- Testing file-search ---")
    result = execute_tool("file-search", {"pattern": "*.py"})
    print(result[:200] + "..." if len(result) > 200 else result)
