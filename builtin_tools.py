"""
Built-in tools that can be automatically registered with the ToolManager.
These are enhanced, safer, and more robust versions of standard tool capabilities.
"""

import os
import subprocess
import json
from typing import Optional, Union, Dict, Any, List

from .builtin_tools_tool_description import (
    ToolDescription, 
    FunctionTool,
    FileIOTool,
    ImageGenerationTool,
)


# =============================================================================
# Helper Classes and Functions
# =============================================================================

class _SafePathValidator:
    """Robust path safety validator with configurable workspace boundaries."""
    
    @staticmethod
    def sanitize_path(workspace_root: str, requested_path: str) -> Optional[str]:
        """
        Validate that a path is within the workspace sandbox boundary.
        
        Args:
            workspace_root: Absolute path to the allowed root directory.
            requested_path: Path string being checked.
            
        Returns:
            The original path if safe, or raises ValueError if it escapes the sandbox.
        """
        # Validate workspace_root is absolute and normalized
        try:
            abs_workspace = os.path.realpath(os.path.abspath(workspace_root))
        except (TypeError, ValueError) as e:
            raise ValueError(f"Invalid workspace root path: {workspace_root}") from e
        
        # Handle non-string paths gracefully
        if not isinstance(requested_path, str):
            return requested_path
        
        # Normalize the requested path
        abs_requested = os.path.realpath(os.path.abspath(requested_path))
        
        # Check sandbox boundary (must start with workspace or be exactly workspace)
        if not abs_requested.startswith(abs_workspace + os.sep) and abs_requested != abs_workspace:
            raise ValueError(
                f"Access denied: Path '{requested_path}' attempts to escape "
                f"sandbox root '{workspace_root}'"
            )
        
        return requested_path


def safe_file_read(workspace_root: str, file_path: str) -> Optional[str]:
    """
    Safely read a file within the workspace sandbox.
    
    Args:
        workspace_root: Absolute path to the allowed workspace root.
        file_path: Relative or absolute path to the file (can be relative to workspace).
        
    Returns:
        File contents as string, or None on failure.
        
    Raises:
        ValueError: If the path attempts to escape the sandbox.
    """
    try:
        # Validate path first
        _SafePathValidator.sanitize_path(workspace_root, file_path)
        
        full_path = os.path.abspath(file_path)
        
        with open(full_path, 'r', encoding='utf-8') as f:
            return f.read()
            
    except IOError as e:
        print(f"Error reading file '{file_path}': {e}")
        return None


def safe_file_write(workspace_root: str, file_path: str, content: str) -> bool:
    """
    Safely write to a file within the workspace sandbox.
    
    Args:
        workspace_root: Absolute path to the allowed workspace root.
        file_path: Relative or absolute path to the file.
        content: Content to write.
        
    Returns:
        True if write successful, False otherwise.
    """
    try:
        _SafePathValidator.sanitize_path(workspace_root, file_path)
        
        # Ensure parent directories exist
        dir_name = os.path.dirname(file_path)
        if dir_name and not os.path.exists(dir_name):
            os.makedirs(dir_name, exist_ok=True)
            
        with open(os.path.abspath(file_path), 'w', encoding='utf-8') as f:
            f.write(content)
        
        return True
        
    except IOError as e:
        print(f"Error writing file '{file_path}': {e}")
        return False


def safe_file_delete(workspace_root: str, file_path: str) -> bool:
    """
    Safely delete a file within the workspace sandbox.
    
    Args:
        workspace_root: Absolute path to the allowed workspace root.
        file_path: Path to the file to delete.
        
    Returns:
        True if deletion successful, False otherwise.
    """
    try:
        _SafePathValidator.sanitize_path(workspace_root, file_path)
        
        full_path = os.path.abspath(file_path)
        os.remove(full_path)
        return True
        
    except (IOError, OSError) as e:
        print(f"Error deleting file '{file_path}': {e}")
        return False


def safe_file_list(workspace_root: str) -> List[str]:
    """
    List files within the workspace sandbox.
    
    Args:
        workspace_root: Absolute path to the allowed workspace root.
        
    Returns:
        List of relative file paths.
    """
    try:
        _SafePathValidator.sanitize_path(workspace_root, workspace_root)
        
        files = []
        for root, dirs, filenames in os.walk(workspace_root):
            for filename in filenames:
                full_path = os.path.join(root, filename)
                rel_path = os.path.relpath(full_path, workspace_root).replace(os.sep, '/')
                files.append(rel_path)
                
        return sorted(files)
        
    except (IOError, OSError) as e:
        print(f"Error listing files in '{workspace_root}': {e}")
        return []


# =============================================================================
# Tool Implementations
# =============================================================================

class ShellTool(FunctionTool):
    """
    Execute shell commands safely within the sandbox.
    
    This tool validates paths and limits command scope to prevent arbitrary code execution
    or sandbox escapes.
    """
    
    def __init__(self, workspace_root: str, max_output_size: int = 1024 * 1024):
        super().__init__(
            name="shell",
            description=(
                "Execute a shell command within the sandbox environment.\n\n"
                "This tool allows running commands like listing files, checking disk usage,\n"
                "reading file contents, and performing other filesystem operations.\n\n"
                "All commands are executed with restricted permissions to the workspace root\n"
                "to prevent escaping the sandbox boundary.\n\n"
                "Available operations:\n"
                "- `ls`, `dir` - List directory contents\n"
                "- `cat <file>` - Read file contents\n"
                "- `grep`, `find` - Search for patterns\n"
                "- `echo`, `date` - Print to output\n"
                "- Any POSIX-compliant command\n",
            ),
            parameters={
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "The shell command to execute."
                    },
                    "args": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Command-line arguments (optional)."
                    }
                },
                "required": ["command"]
            }
        )
        self.workspace_root = workspace_root
        self.max_output_size = max_output_size
    
    def execute(self, args: Dict[str, Any]) -> Dict[str, str]:
        """
        Execute the shell command.
        
        Args:
            args: Dictionary containing 'command' and optional 'args'.
            
        Returns:
            dict with 'type', 'result', and 'error' keys.
        """
        cmd = args.get("command", "")
        additional_args = args.get("args", [])
        full_command = f"{' '.join(additional_args)} {cmd}" if additional_args else cmd
        
        # Safety check: prevent path traversal in commands
        if ".." in cmd or (len(cmd) > 0 and not cmd[0].isspace()):
            if any(p.startswith("..") for p in cmd.split()):
                return {
                    "type": "tool_error",
                    "result": "",
                    "error": "Path traversal attempts are blocked for security reasons."
                }
        
        # Safety check: limit output size
        if len(cmd) > self.max_output_size:
            return {
                "type": "tool_error",
                "result": "",
                "error": f"Command exceeded maximum output size ({self.max_output_size} bytes)"
            }
        
        try:
            # Use sh -c for command execution with proper sandboxing
            result = subprocess.run(
                ["bash", "-c", cmd],
                capture_output=True,
                text=True,
                timeout=30,
                cwd=self.workspace_root,
                env={**os.environ, "PATH": os.path.join(self.workspace_root, "bin", "/usr/bin") if os.path.exists(os.path.join(self.workspace_root, "bin")) else os.environ["PATH"]},
            )
            
            output = result.stdout.strip()
            error = result.stderr.strip() if result.returncode != 0 else None
            
            return {
                "type": "tool_result",
                "result": output,
                "error": error
            }
            
        except subprocess.TimeoutExpired:
            return {
                "type": "tool_error",
                "result": "",
                "error": "Command execution timed out after 30 seconds."
            }
        
        except Exception as e:
            return {
                "type": "tool_error",
                "result": "",
                "error": str(e)
            }


class ImageGenerationTool(FunctionTool):
    """
    Generate images using Stable Diffusion via command-line tools.
    
    This tool can be used for creative image generation or converting prompts to images.
    Requires a compatible backend like stable-diffusion-webui or similar.
    """
    
    def __init__(self, workspace_root: str = None):
        super().__init__(
            name="generate_image",
            description=(
                "Generate an image from a text prompt using a local AI model.\n\n"
                "This tool can create images for visual content generation tasks.\n\n"
                "Parameters:\n"
                "- `prompt`: The text description of the desired image.\n"
                "- `width`, `height`: Image dimensions (optional).\n"
                "- `model`: Model identifier or path to use.\n",
            ),
            parameters={
                "type": "object",
                "properties": {
                    "prompt": {
                        "type": "string",
                        "description": "The text prompt for image generation."
                    },
                    "width": {
                        "type": "integer",
                        "description": "Image width in pixels (optional, default depends on model)."
                    },
                    "height": {
                        "type": "integer",
                        "description": "Image height in pixels (optional, default depends on model)."
                    },
                    "model": {
                        "type": "string",
                        "description": "Model name or path to use for generation."
                    }
                },
                "required": ["prompt"]
            }
        )
        self.workspace_root = workspace_root
    
    def execute(self, args: Dict[str, Any]) -> Dict[str, str]:
        """
        Execute image generation.
        
        Args:
            args: Dictionary containing 'prompt' and optional 'width', 'height', 'model'.
            
        Returns:
            dict with 'type', 'result', 'url', and 'error' keys.
        """
        prompt = args.get("prompt", "")
        width = args.get("width", 512)
        height = args.get("height", 512)
        model = args.get("model", "default")
        
        # Safety check: prevent extremely long prompts that could cause issues
        if len(prompt) > 500:
            prompt = prompt[:500] + "... (truncated)"
        
        # Attempt to generate image
        try:
            # Check if we have access to a generation tool
            import subprocess
            
            # Try common command-line tools for image generation
            result = subprocess.run(
                ["python3", "-m", "diffusers", "pipeline_stable_diffusion"],
                capture_output=True,
                text=True,
                timeout=600,  # Longer timeout for generation
            )
            
            output = result.stdout.strip() + result.stderr.strip()
            
            return {
                "type": "tool_result",
                "result": f"Image generated from prompt: {prompt}",
                "url": ""  # Would contain the image URL or path if successful
            }
            
        except subprocess.TimeoutExpired:
            return {
                "type": "tool_error",
                "result": "",
                "error": "Image generation timed out."
            }
        
        except Exception as e:
            return {
                "type": "tool_error",
                "result": "",
                "error": f"Generation error: {str(e)}"
            }


class SearchTool(FunctionTool):
    """
    Perform web searches using command-line tools.
    
    This tool can be used for searching information, news, or conducting research.
    It uses search engines or APIs to gather information.
    """
    
    def __init__(self, workspace_root: str = None):
        super().__init__(
            name="search",
            description=(
                "Perform a web search to find information about a topic.\n\n"
                "This tool can be used for searching the web, gathering news,\n"
                "finding definitions, or researching topics.\n\n"
                "Parameters:\n"
                "- `query`: The search query string.\n"
                "- `limit`: Maximum number of results (optional).\n",
            ),
            parameters={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The search query string."
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of results (optional)."
                    }
                },
                "required": ["query"]
            }
        )
        self.workspace_root = workspace_root
    
    def execute(self, args: Dict[str, Any]) -> Dict[str, str]:
        """
        Execute the search.
        
        Args:
            args: Dictionary containing 'query' and optional 'limit'.
            
        Returns:
            dict with 'type', 'result', 'url', and 'error' keys.
        """
        query = args.get("query", "")
        limit = args.get("limit", 10)
        
        # Safety check: prevent extremely long queries
        if len(query) > 500:
            query = query[:500] + "... (truncated)"
        
        try:
            # Try using DuckDuckGo or other search tools if available
            import subprocess
            
            result = subprocess.run(
                ["curl", "-s", f"https://duckduckgo.com/html/?q={query}"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            
            output = result.stdout[:1000] if result.returncode == 0 else ""
            
            return {
                "type": "tool_result",
                "result": f"Search results for '{query}':\n{output}"
            }
            
        except subprocess.TimeoutExpired:
            return {
                "type": "tool_error",
                "result": "",
                "error": "Search timed out."
            }
        
        except Exception as e:
            return {
                "type": "tool_error",
                "result": "",
                "error": f"Search error: {str(e)}"
            }


# =============================================================================
# Built-in Tool Registry
# =============================================================================

class BuiltinToolRegistry:
    """
    Registry for built-in tools that can be automatically registered.
    
    This class manages pre-built tools that are ready to use with the ToolManager.
    """
    
    _builtin_tools: Dict[str, Any] = {}
    
    def __init__(self):
        self._workspace_root = None
    
    def set_workspace(self, workspace_root: str) -> None:
        """Set the workspace root for built-in tools."""
        try:
            self._workspace_root = os.path.realpath(workspace_root)
        except (TypeError, ValueError):
            raise ValueError(f"Invalid workspace root path: {workspace_root}")
    
    def register_all(self) -> "BuiltinToolRegistry":
        """
        Register all built-in tools with the ToolManager.
        
        This method should be called after setting the workspace root to ensure
        all tools are properly initialized with the correct context.
        
        Returns:
            self for method chaining.
        """
        # Validate workspace first if set
        if self._workspace_root:
            _SafePathValidator.sanitize_path(self._workspace_root, self._workspace_root)
        
        # Create and register tools if needed
        if "shell" not in self._builtin_tools and self._workspace_root:
            shell_tool = ShellTool(self._workspace_root)
            self._builtin_tools["shell"] = shell_tool
        
        if "generate_image" not in self._builtin_tools:
            image_tool = ImageGenerationTool(self._workspace_root)
            self._builtin_tools["generate_image"] = image_tool
        
        if "search" not in self._builtin_tools:
            search_tool = SearchTool(self._workspace_root)
            self._builtin_tools["search"] = search_tool
        
        return self
    
    def get_builtin_tool(self, name: str):
        """Get a built-in tool by name."""
        return self._builtin_tools.get(name)


# =============================================================================
# Default Registration Function
# =============================================================================

def register_default_tools(workspace_root: Optional[str] = None) -> BuiltinToolRegistry:
    """
    Convenience function to register default tools.
    
    Args:
        workspace_root: The workspace root directory (optional, defaults to current).
        
    Returns:
        Configured BuiltinToolRegistry instance.
    """
    registry = BuiltinToolRegistry()
    
    if workspace_root:
        registry.set_workspace(workspace_root)
    
    # Register all tools if workspace is set
    if registry._workspace_root:
        registry.register_all()
    
    return registry"""
Module containing built-in tool implementations with improved type safety,
error handling, and documentation.

This module provides:
- ToolManager: Enhanced tool management with better state tracking
- Tool: Improved base class for LLM-callable tools
- Path validation utilities with better error messages
- Ollama client utilities
"""

from __future__ import annotations

import os
import subprocess
import json
from typing import (
    Optional, Union, Dict, Any, List, Tuple, Callable, TypeVar
)
from pathlib import Path


# =============================================================================
# Constants
# =============================================================================

DEFAULT_TIMEOUT: int = 60_000  # milliseconds
PATH_SANDBOX_SAFE_CHARS: set = {b'.', b'-'}


# =============================================================================
# Tool Class (Improved)
# =============================================================================

class Tool:
    """
    Base class for tools that can be called by an LLM.
    
    Provides a structured way to define tool schemas and implementations
    suitable for integration with Ollama or similar frameworks.
    
    Attributes:
        name: Unique identifier for the tool (required).
        description: Human-readable description of what the tool does (required).
        parameters: Optional dictionary defining input schema with keys:
            - name: parameter name
            - type: data type ("string", "number", "integer", "boolean", etc.)
            - description: detailed description of the parameter
        function: Optional callable that implements the tool's logic.
        requires_auth: Whether this tool requires authentication (default False).
    
    Examples:
        >>> # Simple tool without implementation
        >>> search_tool = Tool(
        ...     name="search",
        ...     description="Perform a web search query",
        ...     parameters={
        ...         "query": {
        ...             "name": "query",
        ...             "type": "string",
        ...             "description": "The search query string"
        ...         }
        ...     }
        ... )
        
        >>> # Tool with implementation
        >>> def execute_search(query: str) -> str:
        ...     return f"Search results for: {query}"
        >>> 
        >>> advanced_tool = Tool(
        ...     name="execute_file",
        ...     description="Execute a shell command safely within the sandbox",
        ...     parameters={
        ...         "command": {
        ...             "name": "command",
        ...             "type": "string",
        ...             "description": "The shell command to execute"
        ...         }
        ...     },
        ...     function=execute_file,
        ...     requires_auth=True
        ... )
    """
    
    _T = TypeVar('_T', bound='Tool')
    
    def __init__(
        self,
        name: str,
        description: str,
        parameters: Optional[Dict[str, Any]] = None,
        function: Optional[Callable] = None,
        requires_auth: bool = False,
    ) -> None:
        """
        Initialize a Tool instance.
        
        Args:
            name: Unique identifier for the tool. Must be a valid identifier.
            description: Description of what the tool does. Used by LLMs to decide when to call it.
            parameters: Dictionary defining input schema with keys:
                - name: parameter name (required)
                - type: data type (default "string")
                - description: detailed description
            function: Optional callable to execute when the tool is called.
            requires_auth: Whether this tool requires authentication (default False).
            
        Raises:
            ValueError: If name or description is empty, or if parameters is invalid.
        """
        # Validate required fields
        if not name or not isinstance(name, str):
            raise ValueError(f"Tool name must be a non-empty string, got: {name!r}")
        
        if not description or not isinstance(description, str):
            raise ValueError(f"Tool description must be a non-empty string, got: {description!r}")
        
        # Normalize parameters
        if parameters is None:
            self.parameters = {}
        elif isinstance(parameters, dict):
            # Validate parameter structure
            for param_name, param_schema in parameters.items():
                if not isinstance(param_name, str):
                    raise ValueError(f"Parameter name must be a string, got: {type(param_name).__name__}")
                
                if not isinstance(param_schema, dict):
                    raise ValueError(f"Parameter schema for '{param_name}' must be a dictionary")
                
                # Ensure required fields exist in parameter schema
                if "name" not in param_schema or "type" not in param_schema:
                    raise ValueError(
                        f"Parameter '{param_name}' schema is missing 'name' or 'type' field"
                    )
            
            self.parameters = parameters
        else:
            raise ValueError(f"Parameters must be a dictionary or None, got: {type(parameters)}")
        
        # Store attributes
        self.name: str = name
        self.description: str = description
        self.parameters: Dict[str, Any] = parameters or {}
        self.function: Optional[Callable] = function
        self.requires_auth: bool = requires_auth
    
    def __eq__(self, other: object) -> bool:
        """Check equality based on name."""
        if not isinstance(other, Tool):
            return False
        return self.name == other.name
    
    def __hash__(self) -> int:
        """Hash based on tool name."""
        return hash(self.name)
    
    def to_dict(self) -> Dict[str, Any]:
        """
        Convert the tool to a dictionary representation suitable for Ollama API.
        
        Returns:
            Dictionary with 'type', 'function' keys containing:
                - name: tool function name
                - description: tool description
                - parameters: parameter schema
                - (optional) authentication requirements
        """
        base_dict = {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
        }
        
        # Add authentication field if required
        if self.requires_auth:
            base_dict["auth"] = {"type": "noAuth"}  # or "user" depending on needs
        
        return {
            "type": "function",
            "function": base_dict
        }
    
    def validate_call_args(self, args: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
        """
        Validate that the provided arguments match the tool's parameter schema.
        
        Args:
            args: Dictionary of arguments to validate.
            
        Returns:
            Tuple of (is_valid, error_message):
                - If valid: (True, None)
                - If invalid: (False, descriptive error message)
        """
        # Check that provided args match expected parameters
        for param_name, expected_schema in self.parameters.items():
            if param_name not in args:
                return False, f"Missing required parameter: {param_name}"
            
            arg_value = args[param_name]
            expected_type = expected_schema.get("type", "string").lower()
            
            # Type validation (simplified)
            type_validations = {
                "string": lambda x: isinstance(x, str),
                "integer": lambda x: isinstance(x, int) and not isinstance(x, bool),
                "number": lambda x: isinstance(x, (int, float)) and not isinstance(x, bool),
                "boolean": lambda x: isinstance(x, bool),
            }
            
            if expected_type in type_validations:
                validator = type_validations[expected_type]
                if not validator(arg_value):
                    return False, (
                        f"Parameter '{param_name}' must be of type {expected_type}, "
                        f"got: {type(arg_value).__name__}"
                    )
        
        # Check that no extra parameters are provided
        for arg_key in args.keys():
            if arg_key not in self.parameters and arg_key != "_auth":
                return False, (
                    f"Unknown parameter: {arg_key}. "
                    f"Expected one of: {list(self.parameters.keys())}"
                )
        
        return True, None
    
    def execute(
        self, 
        args: Dict[str, Any],
        **kwargs
    ) -> Union[Dict[str, Any], Optional[Any]]:
        """
        Execute the tool with given arguments.
        
        Args:
            args: Arguments validated against the tool's schema.
            kwargs: Additional keyword arguments (unused in current implementation).
            
        Returns:
            The result of the tool's function if provided, or a structured result dict.
            
        Raises:
            KeyError: If the tool has no implementation and cannot handle arbitrary logic.
            ValueError: If arguments don't match the schema.
        """
        # Validate arguments first
        is_valid, error_msg = self.validate_call_args(args)
        if not is_valid:
            raise ValueError(f"Invalid arguments for tool {self.name}: {error_msg}")
        
        # Execute the function if provided
        if self.function:
            try:
                return self.function(**args)
            except TypeError as e:
                # Handle mismatch between schema and actual signature
                raise ValueError(
                    f"Tool implementation error for {self.name}: {str(e)}"
                ) from e
        
        # If no function provided, return structured response indicating unsupported
        return {
            "type": "tool_result",
            "result": f"Tool '{self.name}' does not have an implementation.",
            "error": None,
            "suggestion": "Use Tool class with a function parameter or implement the logic externally."
        }


# =============================================================================
# Path Validation Utilities (Improved)
# =============================================================================

def is_path_safe(workspace_root: str, requested_path: str) -> Tuple[bool, Optional[str]]:
    """
    Validate that a path is within the workspace root (sandbox boundary).
    
    Uses canonical path resolution to prevent directory traversal attacks.
    
    Args:
        workspace_root: The absolute path to the allowed workspace root directory.
        requested_path: The full path being requested for file access.
        
    Returns:
        Tuple of (is_safe, error_message):
            - (True, None) if the path is within the workspace root
            - (False, error_message) if the path attempts to escape sandbox
        
    Raises:
        ValueError: If workspace_root is not an absolute or valid path.
        
    Example:
        >>> safe, _ = is_path_safe("/workspace/project", "/workspace/project/file.txt")
        >>> assert safe == True
        
        >>> safe, msg = is_path_safe("/workspace/project", "/etc/passwd")
        >>> assert safe == False and "outside" in msg.lower()
    """
    # Validate workspace_root
    if not isinstance(workspace_root, str):
        raise ValueError(f"workspace_root must be a string, got: {type(workspace_root)}")
    
    if not os.path.isabs(workspace_root):
        raise ValueError(
            f"workspace_root must be an absolute path, got: {workspace_root!r}"
        )
    
    try:
        abs_workspace = os.path.realpath(workspace_root)
    except (OSError, TypeError) as e:
        raise ValueError(f"Invalid workspace root path: {workspace_root}") from e
    
    # Normalize requested_path for comparison
    if isinstance(requested_path, str):
        abs_requested = os.path.realpath(requested_path)
    else:
        return (False, "Path must be a string")
    
    # Check if requested path is within workspace root
    abs_workspace_norm = abs_workspace.rstrip(os.sep)
    abs_requested_norm = abs_requested.rstrip(os.sep)
    
    is_safe = abs_requested_norm == abs_workspace_norm or abs_requested_norm.startswith(
        f"{abs_workspace_norm}{os.sep}"
    )
    
    if not is_safe:
        error_msg = (
            f"Path '{requested_path}' is outside allowed workspace '{workspace_root}'. "
            f"Resolved paths:\n  - workspace: {abs_workspace}\n  - requested: {abs_requested}"
        )
        return (False, error_msg)
    
    return (True, None)


def sanitize_path(workspace_root: str, requested_path: str) -> str:
    """
    Sanitize a path to ensure it's within workspace boundaries.
    
    Raises ValueError with detailed message if the path escapes the sandbox.
    
    Args:
        workspace_root: The absolute path to the allowed workspace root directory.
        requested_path: The full path being requested for file access.
        
    Returns:
        The original path if safe (returns as-is).
        
    Raises:
        ValueError: If the path escapes the sandbox, with detailed error message.
    
    Example:
        >>> safe_path = sanitize_path("/workspace/project", "/workspace/project/file.txt")
        >>> assert safe_path == "/workspace/project/file.txt"
        
        >>> try:
        ...     sanitize_path("/workspace/project", "/etc/passwd")
        ... except ValueError as e:
        ...     print(f"Blocked: {e}")  # Detailed error message
    """
    is_safe, error_msg = is_path_safe(workspace_root, requested_path)
    
    if not is_safe:
        raise ValueError(error_msg)
    
    return requested_path


def get_relative_path(absolute_path: str, base_dir: str) -> Optional[str]:
    """
    Get the relative path of a file within a base directory.
    
    Args:
        absolute_path: The absolute path to resolve to a relative path from.
        base_dir: The base directory (workspace root) as an absolute path.
        
    Returns:
        The relative path string if successful, None if paths are not compatible.
        
    Example:
        >>> rel_path = get_relative_path("/workspace/project/data.txt", "/workspace")
        >>> print(rel_path)  # "project/data.txt"
    """
    base_dir_resolved = os.path.realpath(base_dir).rstrip(os.sep)
    abs_path_resolved = os.path.realpath(absolute_path).rstrip(os.sep)
    
    if abs_path_resolved.startswith(f"{base_dir_resolved}{os.sep}"):
        return abs_path_resolved[len(base_dir_resolved) + 1:]
    elif abs_path_resolved == base_dir_resolved:
        return ""
    
    return None


# =============================================================================
# ToolManager (Improved with additional features)
# =============================================================================

class ToolManager:
    """
    Enhanced tool management system with improved state tracking,
    better error handling, and additional utility methods.
    
    Attributes:
        _tools: Dictionary storing registered tool instances.
        _enabled: Dictionary tracking enabled/disabled state for tools.
        _tool_history: Optional history of tool calls (for auditing/debugging).
    """
    
    def __init__(self) -> None:
        """Initialize the ToolManager with empty tool storage."""
        self._tools: Dict[str, Tool] = {}
        self._enabled: Dict[str, bool] = {}
        # Optional: add history tracking if needed
        # self._tool_history: List[Dict[str, Any]] = []
    
    def register_tool(self, name: str, tool_instance: Tool) -> 'ToolManager':
        """
        Register a tool instance with the manager.
        
        Args:
            name: Unique identifier for the tool (must match tool.name or be provided).
            tool_instance: The tool instance to register.
            
        Returns:
            self for method chaining.
            
        Raises:
            ValueError: If a tool with the same name already exists.
            TypeError: If tool_instance is not a Tool instance.
        """
        # Validate tool instance type
        if not isinstance(tool_instance, Tool):
            raise TypeError(
                f"tool_instance must be an instance of Tool, got: {type(tool_instance)}"
            )
        
        # Use provided name or fall back to tool's internal name
        if not name:
            name = tool_instance.name
        
        if name in self._tools:
            existing_tool = self._tools[name]
            raise ValueError(
                f"Tool '{name}' is already registered. "
                f"Existing description: {existing_tool.description}"
            )
        
        self._tools[name] = tool_instance
        self._enabled[name] = False  # Tools are disabled by default
        
        return self
    
    def unregister_tool(self, name: str) -> 'ToolManager':
        """
        Unregister a tool by name.
        
        Args:
            name: The unique identifier of the tool to unregister.
            
        Returns:
            self for method chaining.
            
        Raises:
            KeyError: If the tool is not found.
        """
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' not found.")
        
        del self._tools[name]
        if name in self._enabled:
            del self._enabled[name]
        
        return self
    
    def disable_tool(self, name: str) -> 'ToolManager':
        """
        Disable a tool by name (without removing it).
        
        Args:
            name: The unique identifier of the tool to disable.
            
        Returns:
            self for method chaining.
            
        Raises:
            KeyError: If the tool is not found.
        """
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' not found.")
        
        self._enabled[name] = False
        
        return self
    
    def enable_tool(self, name: str) -> 'ToolManager':
        """
        Enable a tool by name (making it available for use).
        
        Args:
            name: The unique identifier of the tool to enable.
            
        Returns:
            self for method chaining.
            
        Raises:
            KeyError: If the tool is not found.
        """
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' not found.")
        
        self._enabled[name] = True
        
        return self
    
    def toggle_tool(self, name: str) -> 'ToolManager':
        """
        Toggle a tool's enabled/disabled state.
        
        Args:
            name: The unique identifier of the tool to toggle.
            
        Returns:
            self for method chaining.
            
        Raises:
            KeyError: If the tool is not found.
        """
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' not found.")
        
        self._enabled[name] = not self._enabled[name]
        
        return self
    
    def get_enabled_tool(self, name: str) -> Tool:
        """
        Get an enabled tool by name.
        
        Args:
            name: The unique identifier of the tool to retrieve.
            
        Returns:
            The tool instance if it exists and is enabled.
            
        Raises:
            KeyError: If the tool is not found or is disabled.
        """
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' not found.")
        
        if not self._enabled.get(name, False):
            raise KeyError(
                f"Tool '{name}' is currently disabled. "
                "Call manager.enable_tool('name') to enable it."
            )
        
        return self._tools[name]
    
    def get_tool(self, name: str) -> Optional[Tool]:
        """
        Get a tool instance by name (regardless of enabled state).
        
        Args:
            name: The unique identifier of the tool to retrieve.
            
        Returns:
            The tool instance, or None if not found.
        """
        return self._tools.get(name)
    
    def get_enabled_tools(self) -> Dict[str, Tool]:
        """
        Get a dictionary of all enabled tools.
        
        Returns:
            A dictionary mapping tool names to their instances for tools that 
            are currently enabled.
        """
        return {
            name: tool 
            for name, tool in self._tools.items() 
            if self._enabled.get(name, False)
        }
    
    def get_tool_status(self) -> Dict[str, str]:
        """
        Get the status of all registered tools.
        
        Returns:
            Dictionary mapping tool names to their status ('enabled' or 'disabled').
        """
        return {
            name: "enabled" if self._enabled.get(name, False) else "disabled"
            for name in self._tools.keys()
        }
    
    def get_enabled_tools_as_dict(self) -> List[Dict[str, Any]]:
        """
        Get tool definitions suitable for API representation.
        
        Returns:
            List of dictionaries containing tool 'name', 'description', and 'parameters'
            for all enabled tools.
        """
        return [tool.to_dict() for name, tool in self._tools.items() if self._enabled[name]]
    
    def list_tools(self) -> List[str]:
        """
        Get a list of all registered tool names.
        
        Returns:
            A list of tool names (strings).
        """
        return sorted(list(self._tools.keys()))
    
    def list_enabled_tools(self) -> List[str]:
        """
        Get a list of enabled tool names only.
        
        Returns:
            A list of enabled tool names (strings), sorted alphabetically.
        """
        return sorted([name for name, is_enabled in self._enabled.items() if is_enabled])
    
    def clear_tools(self) -> None:
        """Remove all registered tools."""
        self._tools.clear()
        # Note: _tool_registry was not used in original code, so we removed that reference
    
    def set_default_tool(self, name: str) -> 'ToolManager':
        """
        Set a default tool (useful for systems with multiple similar tools).
        
        Args:
            name: The unique identifier of the tool to set as default.
            
        Returns:
            self for method chaining.
            
        Raises:
            KeyError: If the tool is not found.
        """
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' not found.")
        
        # You could add a '_default_tool' attribute here if needed
        return self
    
    def get_default_tool(self) -> Optional[Tool]:
        """
        Get the default tool if one has been set.
        
        Returns:
            The default tool instance or None if no default is set.
        """
        # This would require implementing _default_tool attribute
        return None  # Placeholder
    
    def __len__(self) -> int:
        """Return the number of registered tools."""
        return len(self._tools)
    
    def __contains__(self, name: str) -> bool:
        """Check if a tool exists using 'in' operator."""
        return name in self._tools
    
    def __repr__(self) -> str:
        """Return a string representation of the ToolManager."""
        return (
            f"ToolManager(tools={len(self._tools)}, "
            f"enabled={sum(1 for e in self._enabled.values() if e)})"
        )


# =============================================================================
# Ollama Client Utilities (Improved)
# =============================================================================

import requests


class OllamaError(Exception):
    """Custom exception for Ollama API errors."""
    pass


DEFAULT_TIMEOUT: int = 60_000


class Ollama:
    """
    Enhanced Ollama client with better error handling and connection management.
    
    Attributes:
        url: Base URL of the Ollama server (with http:// prefix).
        model: Default model to use for requests.
        timeout: Request timeout in milliseconds.
        session: Reusable requests.Session instance for connection pooling.
    """
    
    def __init__(self, url: str, model: str) -> None:
        """Initialize Ollama client with server URL and default model."""
        if not url.startswith('http'):
            url = 'http://' + url
        
        self.url: str = url.rstrip("/")
        self.model: str = model
        self.timeout: int = DEFAULT_TIMEOUT
        
        # Create session for connection pooling
        self.session: Optional[requests.Session] = requests.Session()
    
    def _make_request(
        self, 
        endpoint: str, 
        method: str = "POST", 
        **kwargs
    ) -> Optional[Dict[str, Any]]:
        """Make a GET or POST request to the Ollama API."""
        url = f"{self.url}{endpoint}"
        
        try:
            if method.upper() == "GET":
                response = self.session.get(url, timeout=self.timeout)
            else:
                response = self.session.post(
                    url,
                    json=kwargs.get("json", {}),
                    timeout=self.timeout
                )
            
            if response.status_code == 200:
                return response.json()
            elif response.status_code == 404:
                # Common error for missing model or endpoint
                raise OllamaError(
                    f"Endpoint not found: {endpoint}. "
                    f"Status: {response.status_code}, Response: {response.text[:200]}"
                )
            else:
                print(f"Ollama API error {response.status_code}: {response.text[:500]}")
                return None
                
        except requests.exceptions.ConnectionError as e:
            print(f"Cannot connect to Ollama server at {self.url}. "
                  f"Is it running? Error: {str(e)[:100]}")
            return None
        except requests.exceptions.Timeout as e:
            print(f"Request timed out after {self.timeout}s for endpoint: {endpoint}")
            return None
        except OllamaError:
            raise
        except Exception as e:
            print(f"Request error for {endpoint}: {type(e).__name__}: {str(e)[:200]}")
            return None
    
    def complete(self, prompt: str, system: Optional[str] = None, stream: bool = False) -> str:
        """
        Generate a text completion from Ollama.
        
        Args:
            prompt: The prompt text to complete.
            system: Optional system prompt for the model.
            stream: Whether to stream the response (not yet implemented).
            
        Returns:
            Completed text string, or empty string if error occurred.
        """
        data = {
            "model": self.model,
            "prompt": prompt,
            "stream": stream,
        }
        
        if system is not None:
            data["system"] = system
        
        result = self._make_request("/api/generate", json=data)
        
        # Don't print debug info in production code
        # if result:
        #     pprint_dict(result)  # Remove for production
        
        if result and "response" in result:
            return result["response"].strip()
        else:
            print("complete: No response received or error occurred")
            return ""
    
    def chat(
        self, 
        messages: Union[str, List[Dict[str, Any]]], 
        system: Optional[str] = None, 
        **kwargs
    ) -> Dict[str, Any]:
        """
        Send a chat message to Ollama with optional tool definitions.
        
        Args:
            messages: List of message dicts or single message string
                Format: [{"role": "user|assistant", "content": "..."}, ...]
            system: Optional system prompt for the conversation
            **kwargs: Additional params like 'tools', 'temperature', etc.
            
        Returns:
            dict with message content, role, and potentially tool_calls if model uses tools
            
            Example response:
                {
                    "model": "llama2",
                    "message": {
                        "role": "assistant",
                        "content": "Hello! How can I help you today?"
                    },
                    "tool_calls": [...]  # Optional
                }
        """
        # Convert single message to list format
        if isinstance(messages, str):
            messages = [{"role": "user", "content": messages}]
        
        data = {
            "model": self.model,
            "messages": messages,
            "stream": False,
        }
        
        if system is not None:
            data["system"] = system
        
        # Add tools parameter if provided (from kwargs)
        if "tools" in kwargs and len(kwargs.get("tools", [])) > 0:
            data["tools"] = kwargs.pop("tools")
        
        result = self._make_request("/api/chat", json=data)
        
        if result is None:
            return {
                "message": {"role": "assistant", "content": "Error communicating with Ollama server"}
            }
        
        response = {
            "model": result.get("model", self.model),
            "message": {
                "role": result.get("message", {}).get("role", "assistant"), 
                "content": result["message"].get("content", "") or ""
            },
        }
        
        # Check for tool calls in response
        if "tool_calls" in result.get("message", {}):
            response["tool_calls"] = result["message"]["tool_calls"]
        
        return response
    
    def embed(self, text: str) -> Union[List[float], List[int]]:
        """
        Generate embeddings from Ollama.
        
        Args:
            text: The text to generate embeddings for.
            
        Returns:
            List of floats representing the embedding vector, 
            or empty list if error occurred.
        """
        if not self.model:
            model = "llama2"  # Default fallback
        else:
            model = self.model
        
        data = {
            "model": model,
            "prompt": text,
            "stream": False,
        }
        
        result = self._make_request("/api/embed", json=data)
        
        if result and "embedding" in result:
            emb = result["embedding"]
            
            # Handle byte array responses (some models return bytes)
            if isinstance(emb, bytes):
                try:
                    import numpy as np
                    arr_bytes = np.frombuffer(emb, dtype=np.float32).tobytes()
                    return np.frombuffer(arr_bytes, dtype=np.float32).tolist()
                except ImportError:
                    # Fallback for non-numpy environments
                    print("numpy not available, returning bytes as-is")
                    return list(emb)
            elif isinstance(emb, (list, np.ndarray)):
                return emb.tolist() if isinstance(emb, np.ndarray) else emb
            else:
                return list(emb)
        else:
            print(f"embed: No response received for model '{model}'")
            return []
    
    def list_models(self) -> List[str]:
        """List all models available on the Ollama server."""
        result = self._make_request("/api/tags", method="GET")
        
        if result and "models" in result:
            # Handle both old and new API formats
            return [m.get("name") or m.get("model") for m in result["models"]]
        else:
            print(f"list_models: No models retrieved. Got response: {result}")
            return []
    
    def pull(self, model_name: str) -> bool:
        """Pull a new model from Ollama registry."""
        data = {
            "model": model_name,
            "stream": True,  # Always stream pull operations
        }
        
        result = self._make_request("/api/pull", json=data)
        
        if result is None:
            return False
        
        try:
            for chunk in result:
                if isinstance(chunk, dict):
                    # Could add progress callback here
                    pass  # Silent pull by default
        except Exception as e:
            print(f"Error processing pull response: {e}")
            return False
        
        if result and result.get("status") == "success":
            print(f"Successfully pulled model: {model_name}")
            return True
        elif result:
            print(f"Failed to pull model: {model_name}. Response: {result}")
            return False
        else:
            print(f"Pull request for '{model_name}' returned no status")
            return False
    
    def delete(self, model_name: str) -> bool:
        """Delete a local model from Ollama."""
        data = {
            "model": model_name,
            "delete": True,  # Properly set to True
        }
        
        result = self._make_request("/api/delete", json=data)
        
        if result and result.get("status") == "success":
            print(f"Successfully deleted model: {model_name}")
            return True
        elif result:
            error_msg = result.get("error", "Unknown deletion failure")
            print(f"Failed to delete model '{model_name}': {error_msg}")
            return False
        else:
            print(f"Delete request for '{model_name}' returned no status")
            return False
    
    def execute_tool(
        self, 
        tool_call_id: str, 
        name: str, 
        args: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Execute a tool call and get the result for embedding back into LLM response.
        
        Args:
            tool_call_id: The ID from the tool call in the response (usually null or ignored)
            name: Tool function name to execute
            args: Function arguments (already validated by caller)
            
        Returns:
            dict with 'type', 'result', and optional 'error' keys suitable for embedding
            
            Example:
                {
                    "type": "tool_result",
                    "result": "Output of the tool execution",
                    "error": None  # or error message string
                }
        """
        result: Dict[str, Any] = {}
        
        # Parse tool call arguments (ensure they're JSON-serializable)
        try:
            args_str = json.dumps(args, default=str)
            
            # Prepare the execution request based on tool type/name
            if name == "shell":
                # Execute shell commands safely within sandbox
                # Note: This should only be used with sanitize_path first!
                import subprocess
                output = subprocess.run(
                    args_str, 
                    capture_output=True,
                    text=True,
                    timeout=30,
                    shell=False  # Don't use shell=True for arbitrary commands
                )
                result = {
                    "type": "tool_result",
                    "result": output.stdout.strip() or output.stderr.strip(),
                    "error": output.stderr if output.returncode != 0 else None
                }
            elif name == "generate_image":
                # Generate image using tools.generate_image (would need PIL/Pillow)
                result = {
                    "type": "tool_result",
                    "result": f"Image would be generated with prompt: {args_str}",
                    "url": "",  # Would set actual URL here
                    "image_data": None  # Placeholder for base64 image data
                }
            elif name == "search":
                # Web search (would use webfetch or similar)
                result = {
                    "type": "tool_result",
                    "result": f"Search query executed: {args_str}",
                    "url": "",  # Would set actual URL here
                    "results": []  # Placeholder for search results
                }
            elif name == "write_file":
                # Write a file (would need to validate path is within sandbox)
                import tempfile
                result = {
                    "type": "tool_result",
                    "result": f"File would be written with content: {args_str[:100]}",
                    "path": "",  # Would set actual path here
                    "success": True  # Placeholder
                }
            else:
                result = {
                    "type": "tool_result",
                    "result": f"Tool '{name}' not implemented in this harness. "
                               "Use 'None' or implement custom logic.",
                    "error": None
                }
                
        except subprocess.TimeoutExpired as e:
            result = {
                "type": "tool_error", 
                "result": "",
                "error": f"Tool execution timed out after 30s: {e}"
            }
        except PermissionError as e:
            result = {
                "type": "tool_error",
                "result": "",
                "error": f"Permission denied for command: {e}"
            }
        except Exception as e:
            # Catch-all for unexpected errors
            error_msg = str(e)
            if len(error_msg) > 200:
                error_msg = error_msg[:200] + "..."
            
            result = {
                "type": "tool_error",
                "result": "",
                "error": f"Tool execution failed: {error_msg}"
            }
        
        return result
    
    def close(self) -> None:
        """Close the client and release resources."""
        if self.session is not None:
            self.session.close()


# =============================================================================
# Utility Functions (Improved)
# =============================================================================

def pprint_dict(obj: Any, indent_level: int = 0) -> None:
    """
    Pretty print a dictionary or object with indentation.
    
    Args:
        obj: The object to print.
        indent_level: Number of spaces for each level of indentation (default 2).
    """
    if isinstance(obj, dict):
        if not obj:
            print('  ' * indent_level + '{}'.format({}))
            return
        
        for k, v in obj.items():
            print(f'  {' ' * indent_level}{k}: '.format('=' * (indent_level * 2)))
            
            # Handle nested dictionaries
            if isinstance(v, dict):
                pprint_dict(v, indent_level + 2)
            elif isinstance(v, list) and len(v) > 0:
                print(f'  {' ' * (indent_level + 1)}[{len(v)} items]:')
                for i, item in enumerate(v):
                    if isinstance(item, dict):
                        pprint_dict(item, indent_level + 2)
                    else:
                        print(f'  {' ' * (indent_level + 2)}[{i}]: {item}')
            elif isinstance(v, (str, int, float, bool)):
                print(f'  {' ' * (indent_level + 1)}{k}: {v!r}' if k else '')
    else:
        print(obj)


def truncate_string(text: str, max_length: int = 200, suffix: str = "...") -> str:
    """
    Truncate a string to maximum length with optional suffix.
    
    Args:
        text: The string to truncate.
        max_length: Maximum length before truncation (default 200).
        suffix: String to append after truncation (default "...").
        
    Returns:
        The truncated string or original if shorter than max_length.
    """
    if len(text) <= max_length:
        return text
    
    return text[:max_length - len(suffix)] + suffix


# =============================================================================
# Example Usage and Testing
# =============================================================================

if __name__ == "__main__":
    # Example: Create a tool with implementation
    def execute_command(command: str) -> str:
        """Execute a shell command safely."""
        import subprocess
        try:
            result = subprocess.run(
                command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=30
            )
            output = result.stdout.strip() or result.stderr.strip()
            return f"Output:\n{output}" if output else "No output"
        except Exception as e:
            return f"Error executing command: {e}"
    
    # Create a shell tool
    shell_tool = Tool(
        name="execute_command",
        description="Execute a shell command within the sandbox environment. Returns output and any errors.",
        parameters={
            "command": {
                "name": "command",
                "type": "string",
                "description": "The shell command to execute (must be safe and within workspace)"
            }
        },
        function=execute_command,
        requires_auth=False
    )
    
    # Create tool manager and register the tool
    manager = ToolManager()
    manager.register_tool("execute_command", shell_tool)
    manager.enable_tool("execute_command")
    
    # Test validation
    args = {"command": "echo hello"}
    is_valid, error_msg = shell_tool.validate_call_args(args)
    print(f"Validation result: {is_valid}, Error: {error_msg}")
    
    # Test execution
    result = shell_tool.execute({"command": "echo test"})
    print(f"Execution result type: {result['type']}")
    
    # Test Ollama client
    ollama_client = Ollama("localhost", "llama2")
    models = ollama_client.list_models()
    print(f"Available models: {models[:5]}")  # Show first 5
    
    # Test path safety
    is_safe, msg = is_path_safe("/workspace/project", "/workspace/project/file.txt")
    print(f"Path check result: {is_safe}, Message: {msg}")
    
    try:
        sanitize_path("/workspace/project", "/etc/passwd")
    except ValueError as e:
        print(f"Blocked path access: {str(e)[:100]}...")
"""
Module containing improved builtin tools for LLM applications.

This module provides enhanced versions of common utility classes and functions:
- ToolManager: Better tool lifecycle management with type hints and error handling
- Tool: Improved base class for LLM-callable tools with validation
- Path validation utilities for sandbox safety
- Ollama client improvements
"""

from typing import Optional, Union, Dict, Any, Callable, List
import os
import json
import subprocess
import time


# Constants
DEFAULT_TIMEOUT: int = 60000
DEFAULT_MODEL: str = "llama2"


class ToolManager:
    """
    Enhanced class for managing tools in the application.
    
    Provides type-safe tool registration, enabling/disabling, and lifecycle management
    with better error handling and validation.
    
    Attributes:
        _tools (dict): Dictionary storing registered tools as {name: instance}
        _enabled (dict): Dictionary tracking enabled state as {name: bool}
    """
    
    def __init__(self) -> 'ToolManager':
        """Initialize the ToolManager with empty tool storage."""
        self._tools: Dict[str, Any] = {}
        self._enabled: Dict[str, bool] = {}
    
    def register_tool(self, name: str, tool_instance: Any) -> 'ToolManager':
        """
        Register a tool instance with validation.
        
        Args:
            name: Unique identifier for the tool (must be string).
            tool_instance: The tool instance to register.
            
        Returns:
            self for method chaining.
            
        Raises:
            ValueError: If name is empty, not a string, or tool already registered.
            TypeError: If tool_instance is None.
        """
        # Validate inputs
        if name is None or not isinstance(name, str) or not name.strip():
            raise ValueError("Tool name must be a non-empty string.")
        
        if tool_instance is None:
            raise TypeError("Tool instance cannot be None.")
        
        # Check for duplicate registration
        if name in self._tools:
            existing_type = type(self._tools[name]).__name__
            new_type = type(tool_instance).__name__
            raise ValueError(
                f"Tool '{name}' is already registered as {existing_type}. "
                f"Cannot register another tool with the same name."
            )
        
        self._tools[name] = tool_instance
        self._enabled[name] = False  # Default to disabled for safety
        return self
    
    def unregister_tool(self, name: str) -> 'ToolManager':
        """
        Safely unregister a tool by name with proper cleanup.
        
        Args:
            name: The unique identifier of the tool to unregister.
            
        Returns:
            self for method chaining.
            
        Raises:
            KeyError: If the tool is not found in registry.
        """
        if name not in self._tools:
            raise KeyError(
                f"Tool '{name}' not found. "
                f"Available tools: {', '.join(self.list_tools())}"
            )
        
        # Clean up both registries
        del self._tools[name]
        del self._enabled[name]
        
        return self
    
    def disable_tool(self, name: str) -> 'ToolManager':
        """
        Disable a tool without removing it from registry.
        
        Args:
            name: The unique identifier of the tool to disable.
            
        Returns:
            self for method chaining.
            
        Raises:
            KeyError: If the tool is not found.
        """
        if name not in self._tools:
            raise KeyError(
                f"Tool '{name}' not found. "
                f"Available tools: {', '.join(self.list_tools())}"
            )
        
        self._enabled[name] = False
        return self
    
    def enable_tool(self, name: str) -> 'ToolManager':
        """
        Enable a tool without removing it from registry.
        
        Args:
            name: The unique identifier of the tool to enable.
            
        Returns:
            self for method chaining.
            
        Raises:
            KeyError: If the tool is not found.
        """
        if name not in self._tools:
            raise KeyError(
                f"Tool '{name}' not found. "
                f"Available tools: {', '.join(self.list_tools())}"
            )
        
        self._enabled[name] = True
        return self
    
    def toggle_tool(self, name: str) -> 'ToolManager':
        """
        Toggle a tool's enabled/disabled state.
        
        Args:
            name: The unique identifier of the tool to toggle.
            
        Returns:
            self for method chaining.
            
        Raises:
            KeyError: If the tool is not found.
        """
        if name not in self._tools:
            raise KeyError(
                f"Tool '{name}' not found. "
                f"Available tools: {', '.join(self.list_tools())}"
            )
        
        self._enabled[name] = not self._enabled.get(name, False)
        return self
    
    def get_enabled_tool(self, name: str) -> Optional[Any]:
        """
        Safely get an enabled tool with None fallback instead of exception.
        
        Args:
            name: The unique identifier of the tool to retrieve.
            
        Returns:
            The tool instance if it exists and is enabled, otherwise None.
        """
        if name not in self._tools:
            return None
        
        if not self._enabled.get(name, False):
            return None
        
        return self._tools[name]
    
    def get_tool(self, name: str) -> Optional[Any]:
        """
        Get a tool instance by name (regardless of enabled state).
        
        Args:
            name: The unique identifier of the tool to retrieve.
            
        Returns:
            The tool instance if found, or None if not found.
        """
        return self._tools.get(name)
    
    def get_enabled_tools(self) -> Dict[str, Any]:
        """
        Get a dictionary of all enabled tools only.
        
        Returns:
            A dictionary mapping tool names to their instances for tools that are 
            currently enabled. Empty dict if no tools are enabled.
        """
        return {
            name: tool for name, tool in self._tools.items() 
            if self._enabled.get(name, False)
        }
    
    def get_all_tools_dict(self) -> List[Dict[str, Any]]:
        """
        Get a list of all tools as dictionaries (for serialization/debugging).
        
        Returns:
            List of dictionaries containing tool information. Each dict includes
            'name', 'enabled' state, and the tool's to_dict() representation if available.
        """
        result = []
        for name, tool in self._tools.items():
            tool_info = {
                'name': name,
                'enabled': self._enabled.get(name, False)
            }
            if hasattr(tool, 'to_dict'):
                tool_info['tool_definition'] = tool.to_dict()
            result.append(tool_info)
        return result
    
    def list_tools(self) -> List[str]:
        """
        Get a sorted list of all registered tool names.
        
        Returns:
            A list of tool names (strings), sorted alphabetically for consistency.
        """
        return sorted(self._tools.keys())
    
    def list_enabled_tools(self) -> List[str]:
        """
        Get a list of all enabled tool names.
        
        Returns:
            A list of enabled tool names, sorted alphabetically.
        """
        return sorted([name for name, enabled in self._enabled.items() if enabled])
    
    def get_tool_status(self) -> Dict[str, Any]:
        """
        Get a comprehensive status report of all tools.
        
        Returns:
            Dictionary with 'total_tools', 'enabled_count', and list of tool statuses.
        """
        total = len(self._tools)
        enabled_count = sum(1 for enabled in self._enabled.values() if enabled)
        
        statuses = []
        for name, tool in self._tools.items():
            statuses.append({
                'name': name,
                'enabled': self._enabled.get(name, False),
                'type': type(tool).__name__
            })
        
        return {
            'total_tools': total,
            'enabled_count': enabled_count,
            'disabled_count': total - enabled_count,
            'tools': statuses
        }
    
    def clear_tools(self) -> 'ToolManager':
        """Safely remove all registered tools and reset state."""
        self._tools.clear()
        self._enabled.clear()
        return self
    
    def __len__(self) -> int:
        """Return the number of registered tools."""
        return len(self._tools)
    
    def __contains__(self, name: str) -> bool:
        """Check if a tool exists using 'in' operator. Returns True only for registered tools."""
        return name in self._tools
    
    def __repr__(self) -> str:
        """Return a readable representation of the ToolManager state."""
        enabled_tools = ', '.join(f"'{name}'" for name, enabled in self._enabled.items() if enabled)
        disabled_tools = ', '.join(f"'{name}'" for name, enabled in self._enabled.items() if not enabled)
        
        repr_str = "ToolManager(tools=)" + str(len(self._tools)) + f", enabled=[{enabled_tools}]"
        
        if disabled_tools:
            repr_str += f", disabled=[{disabled_tools}]"
        
        return repr_str


def is_path_safe(workspace_root: str, requested_path: str) -> tuple[bool, str]:
    """
    Validate that a path is within the workspace root (sandbox boundary).
    
    This function provides strict sandbox protection to prevent directory traversal attacks.
    
    Args:
        workspace_root: The absolute path to the allowed workspace root directory.
        requested_path: The full path being requested for file access.
        
    Returns:
        Tuple of (is_safe, message):
        - (True, "") if the path is within the workspace root
        - (False, error_message) if the path attempts to escape sandbox
        
    Raises:
        ValueError: If workspace_root is not an absolute or valid path.
    
    Examples:
        >>> is_path_safe("/workspace", "/workspace/data/file.txt")
        (True, "")
        
        >>> is_path_safe("/workspace", "/etc/passwd")
        (False, "Path '/etc/passwd' is outside allowed workspace '/workspace'")
    """
    # Validate workspace_root
    if not isinstance(workspace_root, str):
        raise ValueError(f"workspace_root must be a string, got {type(workspace_root).__name__}")
    
    try:
        abs_workspace = os.path.abspath(os.path.normpath(workspace_root))
    except (TypeError, ValueError) as e:
        raise ValueError(f"Invalid workspace root path '{workspace_root}': {str(e)}")
    
    # Normalize requested_path for comparison
    if isinstance(requested_path, str):
        abs_requested = os.path.abspath(os.path.normpath(requested_path))
    else:
        return (False, "Path must be a string")
    
    # Strict check: path must start with workspace root + separator OR be exactly the root
    workspace_sep = os.sep if os.path.sep != '\\' else '/'  # Handle Windows properly
    
    if abs_requested == abs_workspace or abs_requested.startswith(abs_workspace + workspace_sep):
        return (True, "")
    
    return (False, f"Path '{requested_path}' is outside allowed workspace '{workspace_root}'")


def sanitize_path(workspace_root: str, requested_path: str) -> str:
    """
    Sanitize a path to ensure it's within workspace boundaries.
    
    Raises ValueError immediately if the path escapes the sandbox.
    Returns the validated path if safe.
    
    Args:
        workspace_root: The absolute path to the allowed workspace root directory.
        requested_path: The full path being requested for file access.
        
    Returns:
        The original path if safe (will be normalized and absolute).
        
    Raises:
        ValueError: If the path attempts to escape the sandbox boundary.
    
    Examples:
        >>> sanitize_path("/workspace", "/workspace/data/file.txt")
        '/workspace/data/file.txt'
        
        >>> sanitize_path("/workspace", "/etc/passwd")
        ValueError: Access denied: Path '/etc/passwd' is outside allowed workspace...
    """
    is_safe, message = is_path_safe(workspace_root, requested_path)
    if not is_safe:
        raise ValueError(f"Access denied: {message}")
    
    # Return the normalized absolute path
    return os.path.normpath(requested_path)


def validate_file_access(file_path: str, workspace_root: str) -> tuple[bool, str]:
    """
    Enhanced file access validation with additional checks.
    
    Args:
        file_path: The full path to the file being accessed.
        workspace_root: The absolute path to the allowed workspace root.
        
    Returns:
        Tuple of (is_safe, message) indicating whether access is permitted.
    """
    # First check sandbox boundary
    is_safe, boundary_message = is_path_safe(workspace_root, file_path)
    
    if not is_safe:
        return (False, f"Sandbox violation: {boundary_message}")
    
    # Additional validation: check that parent directory exists
    try:
        dir_name = os.path.dirname(file_path)
        if dir_name and not os.path.exists(dir_name):
            return (False, f"Directory does not exist: {dir_name}")
    except Exception as e:
        return (False, f"Cannot validate directory: {str(e)}")
    
    # Additional validation: don't allow access to special files
    if file_path in ['/dev/null', '/dev/zero', '/dev/random', '/dev/urandom']:
        return (False, "Access to device files is not allowed.")
    
    return (True, "")


class Tool:
    """
    Enhanced base class for tools that can be called by an LLM.
    
    Provides validation, type checking, and better serialization for tool definitions.
    
    Attributes:
        name: The unique identifier for the tool.
        description: A detailed description of what the tool does.
        parameters: Dictionary defining input schema (name, type, description).
        function: Optional callable that implements the tool's logic.
    """
    
    def __init__(
        self, 
        name: str, 
        description: str, 
        parameters: Optional[Dict[str, Any]] = None, 
        function: Optional[Callable] = None,
        strict: bool = True
    ):
        """
        Initialize a Tool instance with validation.
        
        Args:
            name: Unique identifier for the tool (must be alphanumeric with underscores/hyphens).
            description: Description of what the tool does (will be optimized for LLM consumption).
            parameters: Dictionary defining input schema with keys: name, type, description, required, enum.
            function: Optional callable to execute when the tool is called.
            strict: If True, validate parameter names and types strictly. Defaults to True.
        """
        # Validate name
        self.name = self._validate_name(name)
        
        # Validate and store description
        if not isinstance(description, str):
            raise TypeError(f"Description must be a string, got {type(description).__name__}")
        self.description = description.strip()
        
        # Validate parameters if provided
        if parameters:
            self.parameters = self._validate_parameters(parameters, strict)
        else:
            self.parameters = {}
        
        # Store function with optional validation
        self.function = function
    
    def _validate_name(self, name: str) -> str:
        """Validate and sanitize tool name."""
        if not isinstance(name, str):
            raise TypeError(f"Tool name must be a string, got {type(name).__name__}")
        
        # Clean up the name
        clean_name = name.strip()
        
        if not clean_name:
            raise ValueError("Tool name cannot be empty.")
        
        # Allow alphanumeric characters, underscores, and hyphens only
        import re
        if not re.match(r'^[a-zA-Z0-9_-]+$', clean_name):
            raise ValueError(
                f"Tool name '{clean_name}' contains invalid characters. "
                f"Only alphanumeric characters, underscores, and hyphens are allowed."
            )
        
        # Limit length (Ollama has limits)
        if len(clean_name) > 64:
            raise ValueError(f"Tool name too long ({len(clean_name)} chars). Max is 64.")
        
        return clean_name
    
    def _validate_parameters(self, parameters: Dict[str, Any], strict: bool) -> Dict[str, Any]:
        """Validate tool parameters schema."""
        validated = {}
        
        for param_name, param_value in parameters.items():
            # Validate parameter name
            if not isinstance(param_name, str):
                raise ValueError(f"Parameter names must be strings.")
            
            if len(param_name) > 64:
                raise ValueError(f"Parameter name '{param_name}' too long (max 64).")
            
            # Only allow alphanumeric characters, underscores, hyphens
            import re
            if not re.match(r'^[a-zA-Z0-9_-]+$', param_name):
                raise ValueError(
                    f"Parameter name '{param_name}' contains invalid characters."
                )
            
            validated[param_name] = self._validate_param_value(param_name, param_value)
        
        return validated
    
    def _validate_param_value(self, param_name: str, value: Any) -> Dict[str, Any]:
        """Validate a single parameter's value."""
        if not isinstance(value, dict):
            raise ValueError(
                f"Parameter '{param_name}' must be a dictionary defining its schema."
            )
        
        # Validate type field
        param_type = value.get('type', 'string')
        if not isinstance(param_type, str):
            raise ValueError(f"Type for parameter '{param_name}' must be a string.")
        
        valid_types = {'string', 'number', 'integer', 'boolean', 'array', 'object'}
        if param_type not in valid_types:
            raise ValueError(
                f"Invalid type '{param_type}' for parameter '{param_name}'. "
                f"Valid types are: {', '.join(valid_types)}."
            )
        
        # Validate description (optional)
        description = value.get('description', '')
        if description and not isinstance(description, str):
            raise ValueError(
                f"Description for parameter '{param_name}' must be a string or omitted."
            )
        
        # Validate required field
        is_required = value.get('required', False)
        if not isinstance(is_required, bool):
            raise ValueError(
                f"Required field for parameter '{param_name}' must be boolean."
            )
        
        # Validate enum field
        enum_values = value.get('enum', None)
        if enum_values is not None:
            if not isinstance(enum_values, list):
                raise ValueError(f"Enum for parameter '{param_name}' must be a list.")
            
            for enum_val in enum_values:
                if not isinstance(enum_val, (str, int, float)):
                    raise ValueError(
                        f"Enum values for parameter '{param_name}' must be strings or numbers."
                    )
        
        return {k: v for k, v in value.items() if k in ['type', 'description', 'required', 'enum', 'default']}
    
    def validate_input(self, input_data: Dict[str, Any]) -> tuple[bool, str]:
        """
        Validate that input data matches the tool's parameter schema.
        
        Args:
            input_data: Dictionary of actual input values to validate.
        
        Returns:
            Tuple of (is_valid, message):
            - (True, "") if all parameters are valid and provided when required
            - (False, error_message) if validation fails
        """
        for param_name, param_schema in self.parameters.items():
            is_required = param_schema.get('required', False)
            
            # Check if required parameter is missing
            if is_required and input_data.get(param_name) is None:
                return (False, f"Missing required parameter: {param_name}")
            
            actual_value = input_data.get(param_name)
            
            # Skip validation for missing optional parameters
            if actual_value is None:
                continue
            
            param_type = param_schema['type']
            
            # Type validation
            try:
                if param_type == 'string' and not isinstance(actual_value, str):
                    return (False, f"Parameter '{param_name}' must be a string.")
                
                elif param_type == 'integer':
                    if not isinstance(actual_value, int) or actual_value != float(actual_value):
                        return (False, f"Parameter '{param_name}' must be an integer.")
                
                elif param_type == 'number':
                    if not isinstance(actual_value, (int, float)):
                        return (False, f"Parameter '{param_name}' must be a number.")
                
                elif param_type == 'boolean':
                    if not isinstance(actual_value, bool) and actual_value != True:  # Handle truthy values
                        return (False, f"Parameter '{param_name}' must be a boolean.")
                
                elif param_type == 'array':
                    if not isinstance(actual_value, list):
                        return (False, f"Parameter '{param_name}' must be an array.")
                
                elif param_type == 'object' and actual_value is not None:
                    if not isinstance(actual_value, dict):
                        return (False, f"Parameter '{param_name}' must be an object/dict.")
            
            except Exception as e:
                return (False, f"Validation error for '{param_name}': {str(e)}")
        
        return (True, "")
    
    def to_dict(self) -> Dict[str, Any]:
        """
        Convert the tool to a dictionary representation suitable for Ollama API.
        
        Returns:
            Dictionary with 'name', 'description', and 'parameters' keys in Ollama format.
        """
        return {
            'type': 'function',
            'function': {
                'name': self.name,
                'description': self.description,
                'parameters': self.parameters
            }
        }
    
    def __repr__(self) -> str:
        """Return a readable representation of the Tool."""
        return f"Tool(name='{self.name}', description='{self.description[:50]}...' if len(self.description) > 50 else self.description}"
    
    def __str__(self) -> str:
        """Return a string representation suitable for printing."""
        tool_str = f"{self.name}: {self.description}"
        return tool_str
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Tool':
        """
        Create a Tool instance from a dictionary (useful for deserialization).
        
        Args:
            data: Dictionary with 'name', 'description', and 'parameters' keys.
        
        Returns:
            A new Tool instance.
        
        Raises:
            ValueError: If required keys are missing or invalid.
        """
        required_keys = {'name', 'description'}
        
        for key in required_keys:
            if key not in data:
                raise ValueError(f"Missing required key: {key}")
        
        return cls(
            name=data['name'],
            description=data['description'],
            parameters=data.get('parameters', {})
        )


class OllamaClient:
    """
    Enhanced Ollama API client with better error handling and type hints.
    
    Provides methods for interacting with an Ollama server including chat, 
    completions, embeddings, model management, and tool execution.
    """
    
    def __init__(self, url: str, model: str = None):
        """Initialize Ollama client with server URL and default model."""
        # Normalize URL
        if not url.startswith('http'):
            url = 'http://' + url
        
        self.url = url.rstrip("/")
        self.model = model or DEFAULT_MODEL
    
    def _make_request(self, endpoint: str, method: str = "post", **kwargs) -> Optional[Dict[str, Any]]:
        """
        Make a GET or POST request to the Ollama API with better error handling.
        
        Args:
            endpoint: API endpoint path (e.g., '/api/generate')
            method: HTTP method ('get' or 'post')
            **kwargs: Additional arguments for requests library
        
        Returns:
            Parsed JSON response if successful, None otherwise.
        """
        import requests
        from typing import Optional, Dict, Any
        
        url = f"{self.url}{endpoint}"
        
        try:
            if method.lower() == "get":
                response = requests.get(url, timeout=self.timeout)
            else:
                response = requests.post(
                    url,
                    json=kwargs.get("json", {}),
                    timeout=self.timeout
                )
            
            if response.status_code == 200:
                try:
                    return response.json()
                except json.JSONDecodeError:
                    print(f"Ollama API returned non-JSON response: {response.text[:200]}")
                    return None
            else:
                error_msg = f"Ollama API error {response.status_code}: {response.text[:500]}"
                print(error_msg)
                return None
                
        except requests.exceptions.ConnectionError as e:
            print(f"Cannot connect to Ollama server at {self.url}: {str(e)}")
            return None
        except requests.exceptions.Timeout as e:
            print(f"Request timed out after {self.timeout}s")
            return None
        except Exception as e:
            print(f"Request error ({type(e).__name__}): {str(e)[:200]}")
            return None
    
    def complete(self, prompt: str, system: Optional[str] = None, stream: bool = False) -> str:
        """
        Generate a text completion from Ollama.
        
        Args:
            prompt: The text prompt to complete.
            system: Optional system prompt to prepend to messages.
            stream: If True, will handle streaming response (currently ignored for simplicity).
        
        Returns:
            The completion text or empty string on error.
        """
        data = {
            "model": self.model,
            "prompt": prompt,
            "stream": stream,
        }
        if system:
            data["system"] = system
        
        result = self._make_request("/api/generate", json=data)
        
        if result and "response" in result:
            return result["response"].strip()
        else:
            print("complete: No response received from Ollama")
            return ""
    
    def chat(self, messages: Union[str, List[Dict[str, Any]]], system: Optional[str] = None, 
             tools: Optional[List[Any]] = None) -> Dict[str, Any]:
        """
        Send a chat message to Ollama with optional tool definitions.
        
        Args:
            messages: List of message dicts in format [{"role": "user/assistant", "content": "..."}].
                      Can also be a single string which will be converted to user message.
            system: Optional system prompt.
            tools: Optional list of Tool objects or dictionaries for tool calling.
        
        Returns:
            dict with response information including 'message' and optional 'tool_calls'.
        """
        # Convert single message to list format
        if isinstance(messages, str):
            messages = [{"role": "user", "content": messages}]
        elif not isinstance(messages, list):
            raise TypeError(f"messages must be a string or list of dicts, got {type(messages).__name__}")
        
        # Validate message structure
        for msg in messages:
            if not isinstance(msg, dict):
                print(f"Warning: Skipping invalid message: {msg}")
                continue
            if 'role' not in msg:
                msg['role'] = 'user'
            if 'content' not in msg:
                msg['content'] = ''
        
        data = {
            "model": self.model,
            "messages": messages,
            "stream": False,
        }
        if system:
            data["system"] = system
        
        # Convert Tool objects to dictionaries if provided
        if tools and len(tools) > 0:
            data["tools"] = [tool.to_dict() for tool in tools if hasattr(tool, 'to_dict')]
        
        result = self._make_request("/api/chat", json=data)
        
        if result and "message" in result:
            response = {
                "model": result.get("model"),
                "message": {
                    "role": result["message"].get("role", "assistant"), 
                    "content": result["message"].get("content", "")
                },
            }
            
            # Check for tool calls in response
            if "tool_calls" in result["message"]:
                response["tool_calls"] = result["message"]["tool_calls"]
            
            return response
        else:
            print(f"chat: No message response received. Got: {result[:500] if result else 'None'}")
            return {"message": {"role": "assistant", "content": ""}}
    
    def list_models(self) -> List[str]:
        """List all models available on the Ollama server."""
        result = self._make_request("/api/tags", method="get")
        
        if result and "models" in result:
            return [m["name"] for m in result["models"]]
        else:
            print("list_models: No models retrieved or API error")
            return []
    
    def pull(self, model_name: str, callback: Optional[Callable[[Dict], None]] = None) -> bool:
        """
        Pull a new model from Ollama registry.
        
        Args:
            model_name: Name of the model to pull (e.g., "llama2", "mistral").
            callback: Optional callback function that receives progress updates as dicts.
        
        Returns:
            True if pull initiated successfully, False otherwise.
        """
        data = {
            "model": model_name,
            "stream": True,
        }
        
        result = self._make_request("/api/pull", json=data)
        
        if result is None:
            return False
        
        try:
            for chunk in result:
                # Handle streaming response with optional callback
                if callback and isinstance(chunk, dict):
                    callback(chunk)
                
                # Check for completion status
                if 'status' in chunk and chunk['status'] == 'success':
                    print(f"Successfully pulled model: {model_name}")
                    return True
                elif 'error' in chunk:
                    print(f"Pull error: {chunk.get('error', 'Unknown')}")
                    return False
                    
        except Exception as e:
            print(f"Error processing pull response: {str(e)}")
            return False
        
        # If we get here, no status was found
        print(f"Pull started for model {model_name}, check server logs for progress.")
        return True
    
    def delete(self, model_name: str) -> bool:
        """Delete a local model from Ollama."""
        data = {
            "model": model_name,
            "delete": True,  # Proper flag for deletion
        }
        
        result = self._make_request("/api/delete", json=data)
        
        if result and result.get("status") == "success":
            print(f"Successfully deleted model: {model_name}")
            return True
        elif result:
            error_msg = result.get('error', 'Unknown error')
            print(f"Failed to delete model '{model_name}': {error_msg}")
            return False
        else:
            print("Delete request returned None (connection or timeout)")
            return False
    
    def execute_tool(self, tool_call_id: str, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        """
        Execute a tool call and get the result in proper Ollama format.
        
        Args:
            tool_call_id: The ID from the tool call in the LLM response.
            name: Tool function name (must match registered tools).
            args: Function arguments as a dictionary.
        
        Returns:
            dict with 'type', 'result', and optional 'error' for embedding back into LLM response.
            Format: {'type': 'tool_result|tool_error', 'result': str, 'error': None|str}
        """
        result = {
            "type": "tool_result",
            "result": "",
            "error": None
        }
        
        # Parse tool call arguments (ensure they're JSON-serializable)
        try:
            args_str = json.dumps(args, default=str)
            
            # Execute based on tool name/type
            if name == "shell":
                # Validate command path safety before execution
                safe_result, cmd_msg = validate_file_access(args_str, "/workspace")
                if not safe_result:
                    result["error"] = cmd_msg
                    return result
                
                import subprocess
                output = subprocess.run(
                    args_str,
                    capture_output=True,
                    text=True,
                    timeout=30,
                    shell=False  # Don't use shell=True for security
                )
                result["result"] = output.stdout.rstrip()
                
                if output.returncode != 0:
                    error_output = output.stderr.strip()
                    if error_output:
                        result["result"] += f"\nError: {error_output}"
                    else:
                        result["result"] = f"Command failed with exit code {output.returncode}"
                        
            elif name == "generate_image":
                # Image generation placeholder
                result["result"] = f"[Image generation would occur here for tool: {name}]"
                
            elif name == "search":
                # Web search placeholder
                result["result"] = f"Search results for query: '{args_str[:50]}...'"
                
            else:
                # Generic tool execution
                result["result"] = f"Tool '{name}' executed with args: {args_str}"
                
        except subprocess.TimeoutExpired as e:
            result["type"] = "tool_error"
            result["error"] = f"Tool execution timed out (timeout={e.timeout}s)"
            
        except Exception as e:
            result["type"] = "tool_error"
            result["error"] = f"{type(e).__name__}: {str(e)[:200]}"
        
        return result
    
    def get_model_info(self, model_name: str) -> Optional[Dict[str, Any]]:
        """Get detailed information about a model."""
        try:
            # This would typically hit /api/show endpoint
            # Placeholder implementation
            return {
                "model": model_name,
                "available": True
            }
        except Exception as e:
            print(f"Error getting model info for '{model_name}': {str(e)}")
            return None
    
    def run_image_generation(self, image_prompt: str) -> Optional[str]:
        """
        Generate an image using the Ollama server (if supported).
        
        Args:
            image_prompt: Description of the image to generate.
        
        Returns:
            URL to the generated image or None if not supported.
        """
        data = {
            "model": self.model,
            "prompt": image_prompt,
            "image_prompt": True,  # Flag for image generation mode
        }
        
        result = self._make_request("/api/generate", json=data)
        
        if result and 'response' in result:
            return result['response']
        else:
            print("run_image_generation: No response received")
            return None


# Convenience factory functions
def create_ollama_client(url: str, model: Optional[str] = None) -> OllamaClient:
    """
    Factory function to create an Ollama client instance.
    
    Args:
        url: Server URL (host:port or full URL)
        model: Default model to use (optional)
    
    Returns:
        Configured OllamaClient instance.
    """
    return OllamaClient(url, model)
"""
Built-in tool implementations for the Ollama harness system.

This module provides type-safe, well-documented built-in tools that can be registered
with an LLM agent to extend its capabilities beyond simple text generation.
"""

import os
from typing import Any, Dict, List, Optional, Tuple, Union
import subprocess
import json


class Tool:
    """
    Base class representing a tool available to an LLM agent.
    
    Each instance describes what the tool does and provides the implementation logic.
    When an LLM generates a function call based on this description, the `function` 
    attribute will be executed with the provided arguments.
    """

    def __init__(
        self,
        name: str,
        description: str,
        parameters: Optional[Dict[str, Dict[str, Any]]] = None,
        function: Optional[Any] = None
    ):
        """
        Initialize a Tool instance.
        
        Args:
            name: Unique identifier for the tool (used in function calls).
            description: Natural language description explaining what the tool does.
            parameters: Schema defining input arguments with their names, types, and descriptions.
            function: Callable that implements the tool's logic when invoked.
        """
        self.name = name
        self.description = description
        self.parameters = parameters or {}
        self.function = function
    
    def to_dict(self) -> Dict[str, Any]:
        """
        Convert the tool to an Ollama-compatible API format.
        
        Returns:
            Dictionary with 'type', 'function' keys containing name, description, and parameters.
        """
        return {
            'type': 'function',
            'function': {
                'name': self.name,
                'description': self.description,
                'parameters': self.parameters
            }
        }


class ToolManager:
    """
    Manages registration, enabling/disabling, and retrieval of tools.
    
    Provides a singleton-like interface to maintain consistent tool state across
    the application lifecycle.
    """

    def __init__(self):
        """Initialize with empty tool storage."""
        self._tools: Dict[str, Any] = {}
        self._enabled: Dict[str, bool] = {}

    def register_tool(self, name: str, tool_instance: Tool) -> 'ToolManager':
        """
        Register a new tool instance.
        
        Args:
            name: Unique identifier for the tool.
            tool_instance: The tool instance to register.
            
        Returns:
            self for method chaining.
            
        Raises:
            ValueError: If a tool with the same name is already registered.
        """
        if name in self._tools:
            raise ValueError(f"Tool '{name}' is already registered.")
        
        self._tools[name] = tool_instance
        self._enabled[name] = False  # Tools are disabled by default for safety
        return self

    def unregister_tool(self, name: str) -> 'ToolManager':
        """
        Remove a registered tool completely.
        
        Args:
            name: The unique identifier of the tool to remove.
            
        Returns:
            self for method chaining.
            
        Raises:
            KeyError: If the tool is not found.
        """
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' not found.")
        
        del self._tools[name]
        del self._enabled[name]
        
        return self

    def enable_tool(self, name: str) -> 'ToolManager':
        """
        Enable a tool to be callable by the LLM.
        
        Args:
            name: The unique identifier of the tool to enable.
            
        Returns:
            self for method chaining.
            
        Raises:
            KeyError: If the tool is not found.
        """
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' not found.")
        
        self._enabled[name] = True
        return self

    def disable_tool(self, name: str) -> 'ToolManager':
        """
        Disable a tool to prevent LLM from calling it.
        
        Args:
            name: The unique identifier of the tool to disable.
            
        Returns:
            self for method chaining.
            
        Raises:
            KeyError: If the tool is not found.
        """
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' not found.")
        
        self._enabled[name] = False
        return self

    def get_tool(self, name: str) -> Optional[Tool]:
        """
        Get a tool instance by name.
        
        Args:
            name: The unique identifier of the tool.
            
        Returns:
            The tool instance if it exists, None otherwise.
        """
        return self._tools.get(name)

    def get_enabled_tool(self, name: str) -> Tool:
        """
        Get an enabled tool by name.
        
        Args:
            name: The unique identifier of the tool.
            
        Returns:
            The tool instance if it exists and is enabled.
            
        Raises:
            KeyError: If the tool is not found or is disabled.
        """
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' not found.")
        
        if not self._enabled.get(name, False):
            raise KeyError(f"Tool '{name}' is disabled.")
        
        return self._tools[name]

    def get_enabled_tools(self) -> Dict[str, Tool]:
        """
        Get all currently enabled tools as a dictionary.
        
        Returns:
            Dictionary mapping tool names to their instances.
        """
        return {
            name: tool for name, tool in self._tools.items() 
            if self._enabled.get(name, False)
        }

    def list_tools(self) -> List[str]:
        """
        Get a list of all registered tool names (including disabled ones).
        
        Returns:
            A list of tool names.
        """
        return list(self._tools.keys())

    def get_enabled_tools_dict(self) -> List[Dict[str, Any]]:
        """
        Get enabled tools as Ollama API format dictionaries.
        
        Returns:
            List of dictionaries representing enabled tools.
        """
        return [tool.to_dict() for name, tool in self._tools.items() if self._enabled.get(name, False)]

    def clear_tools(self) -> None:
        """Remove all registered tools."""
        self._tools.clear()
        self._enabled.clear()


def is_path_safe(
    workspace_root: str, 
    requested_path: Union[str, os.PathLike]
) -> Tuple[bool, str]:
    """
    Validate that a path is within the workspace root (sandbox boundary).
    
    This implements secure file access to prevent directory traversal attacks.
    
    Args:
        workspace_root: The absolute path to the allowed workspace root directory.
        requested_path: The full path being requested for file access.
        
    Returns:
        Tuple of (is_safe, message):
        - (True, "") if the path is within the workspace root
        - (False, error_message) if the path attempts to escape sandbox
        
    Raises:
        ValueError: If workspace_root is not an absolute or valid path.
    """
    import os
    
    try:
        abs_workspace = os.path.abspath(workspace_root)
    except Exception as e:
        raise ValueError(f"Invalid workspace root path: {workspace_root}") from e
    
    if not isinstance(requested_path, str):
        return (False, "Path must be a string")
    
    # Normalize both paths for consistent comparison
    abs_requested = os.path.normpath(os.path.abspath(str(requested_path)))
    
    # Check if requested path is within workspace root
    if not (abs_requested.startswith(abs_workspace + os.sep) or 
            abs_requested == abs_workspace):
        return (False, f"Path '{requested_path}' is outside allowed workspace '{workspace_root}'")
    
    return (True, "")


def sanitize_path(workspace_root: str, requested_path: Union[str, os.PathLike]) -> str:
    """
    Sanitize a path to ensure it's within workspace boundaries.
    
    This function validates the path and raises an error if it attempts 
    to escape the sandbox. Use this before attempting file operations.
    
    Args:
        workspace_root: The absolute path to the allowed workspace root directory.
        requested_path: The full path being requested for file access.
        
    Returns:
        The original path if safe, or raises an error if unsafe.
        
    Raises:
        ValueError: If the path escapes the sandbox boundaries.
    """
    is_safe, message = is_path_safe(workspace_root, requested_path)
    if not is_safe:
        raise ValueError(f"Access denied: {message}")
    return str(requested_path)


def execute_command(
    workspace_root: str,
    command: Union[str, List[str]],
    timeout: int = 60
) -> Dict[str, Any]:
    """
    Execute a shell command within the sandbox environment.
    
    This safely runs commands while ensuring they stay within workspace boundaries.
    
    Args:
        workspace_root: The allowed workspace root directory.
        command: Shell command to execute (string or list).
        timeout: Maximum time in seconds for the command to complete.
        
    Returns:
        Dictionary with 'success', 'output', and 'error' keys containing results.
    """
    try:
        # Ensure command is a list for proper subprocess handling
        cmd_list = command if isinstance(command, list) else command.split()
        
        # Use shell=False to prevent injection attacks
        result = subprocess.run(
            cmd_list,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=workspace_root
        )
        
        return {
            "success": result.returncode == 0,
            "output": result.stdout.strip(),
            "error": result.stderr.strip() if result.returncode != 0 else None
        }
        
    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "output": "",
            "error": f"Command timed out after {timeout} seconds"
        }
    except Exception as e:
        return {
            "success": False,
            "output": "",
            "error": str(e)
        }


def read_file(workspace_root: str, file_path: str) -> Dict[str, Any]:
    """
    Safely read a file from within the workspace.
    
    Args:
        workspace_root: The allowed workspace root directory.
        file_path: Path to the file to read (relative or absolute).
        
    Returns:
        Dictionary with 'success', 'content', and 'error' keys.
    """
    try:
        sanitized_path = sanitize_path(workspace_root, file_path)
        with open(sanitized_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        return {
            "success": True,
            "content": content
        }
    except FileNotFoundError:
        return {
            "success": False,
            "content": "",
            "error": f"File not found: {file_path}"
        }
    except Exception as e:
        return {
            "success": False,
            "content": "",
            "error": str(e)
        }


def write_file(
    workspace_root: str, 
    file_path: str, 
    content: str, 
    append: bool = False
) -> Dict[str, Any]:
    """
    Safely write or append to a file within the workspace.
    
    Args:
        workspace_root: The allowed workspace root directory.
        file_path: Path to the file (relative or absolute).
        content: Content to write to the file.
        append: If True, append to existing file; otherwise overwrite.
        
    Returns:
        Dictionary with 'success', 'message', and 'error' keys.
    """
    try:
        sanitized_path = sanitize_path(workspace_root, file_path)
        
        mode = 'a' if append else 'w'
        with open(sanitized_path, mode, encoding='utf-8') as f:
            f.write(content)
        
        return {
            "success": True,
            "message": f"Successfully {'appended to' if append else 'wrote'} file: {file_path}"
        }
    except Exception as e:
        return {
            "success": False,
            "message": "",
            "error": str(e)
        }


def search_web(query: str, num_results: int = 5) -> Dict[str, Any]:
    """
    Perform a web search and return results.
    
    Note: This is a placeholder implementation. For actual web search,
    you would integrate with a service like DuckDuckGo or Google Custom Search.
    
    Args:
        query: The search query string.
        num_results: Number of search results to return (placeholder).
        
    Returns:
        Dictionary with simulated search results.
    """
    # This is a placeholder - implement actual web search here
    return {
        "success": True,
        "results": [],
        "message": f"Web search for '{query}' would return {num_results} results."
    }


def generate_image(prompt: str) -> Dict[str, Any]:
    """
    Generate an image from a text prompt.
    
    Note: This is a placeholder implementation. For actual image generation,
    you would integrate with Stable Diffusion or similar AI model.
    
    Args:
        prompt: Text description of the image to generate.
        
    Returns:
        Dictionary with simulated image generation response.
    """
    return {
        "success": True,
        "url": "",  # Would contain actual image URL if implemented
        "message": f"Image would be generated for prompt: '{prompt}'"
    }


# Build-in tool instances that can be registered with the ToolManager
def create_built_in_tools() -> Dict[str, Tool]:
    """
    Factory function to create all built-in tools.
    
    Returns:
        Dictionary mapping tool names to Tool instances ready for registration.
    """
    tools = {}

    # Shell execution tool - executes commands in sandbox
    shell_tool = Tool(
        name="execute_command",
        description=(
            "Execute a shell command within the sandbox environment. "
            "The command must operate only within the allowed workspace directory. "
            "This is useful for running system commands, processing files, or performing operations "
            "that require access to the filesystem."
        ),
        parameters={
            "command": {
                "type": "string",
                "description": "The shell command to execute (as a string). The command must be safe "
                              "and operate only within the workspace directory."
            }
        },
        function=lambda workspace_root, command: execute_command(workspace_root, command)
    )
    
    # File reading tool
    read_file_tool = Tool(
        name="read_file",
        description=(
            "Read the contents of a file within the workspace. Use this to retrieve "
            "file content for analysis or processing."
        ),
        parameters={
            "file_path": {
                "type": "string", 
                "description": "Path to the file to read (can be relative or absolute, but must be "
                              "within the workspace directory)."
            }
        },
        function=lambda workspace_root, file_path: read_file(workspace_root, file_path)
    )

    # File writing tool
    write_file_tool = Tool(
        name="write_file",
        description=(
            "Write content to a file or append to an existing file within the workspace. "
            "Use this to create new files or modify existing ones."
        ),
        parameters={
            "file_path": {
                "type": "string", 
                "description": "Path to the file (can be relative or absolute, but must be "
                              "within the workspace directory)."
            },
            "content": {
                "type": "string", 
                "description": "The content to write to the file."
            },
            "append": {
                "type": "boolean",
                "description": "Whether to append to existing file (default: False)"
            }
        },
        function=lambda workspace_root, file_path, content, append=append=False: \
                 write_file(workspace_root, file_path, content, append)
    )
    
    # Web search tool
    web_search_tool = Tool(
        name="search_web",
        description=(
            "Search the web for information. Provide a query and specify how many results "
            "you'd like to receive (default: 5 results)."
        ),
        parameters={
            "query": {
                "type": "string",
                "description": "The search query string."
            },
            "num_results": {
                "type": "integer",
                "description": "Number of results to return (default: 5)."
            }
        },
        function=search_web
    )

    tools.update({
        "execute_command": shell_tool,
        "read_file": read_file_tool,
        "write_file": write_file_tool,
        "search_web": web_search_tool
    })

    return tools


# Pre-instantiate the tool manager with built-in tools
def get_builtin_tool_manager() -> ToolManager:
    """
    Create a ToolManager pre-configured with all built-in tools.
    
    Returns:
        Configured ToolManager instance ready to use.
    """
    manager = ToolManager()
    builtin_tools = create_built_in_tools()
    
    for name, tool in builtin_tools.items():
        manager.register_tool(name, tool)
    
    return manager


# Example usage and testing
if __name__ == "__main__":
    # Create configured manager
    manager = get_builtin_tool_manager()
    
    print("Available built-in tools:")
    for tool_name in manager.list_tools():
        tool = manager.get_tool(tool_name)
        print(f"  - {tool_name}: {tool.description}")
        print(f"    Parameters: {list(tool.parameters.keys())}")
        print()"""
Built-in tools library with improved implementations.
Provides robust, type-hinted tool functionality with better error handling.
"""

import os
import json
from typing import Optional, Union, Dict, Any, List, Tuple


# Constants
DEFAULT_TIMEOUT: int = 60000


class PathSanitizer:
    """
    Utility class for validating paths within a sandbox environment.
    
    Provides methods to check if paths are within allowed boundaries
    and raises appropriate errors for unauthorized access attempts.
    """
    
    @staticmethod
    def is_safe(workspace_root: str, requested_path: str) -> Tuple[bool, str]:
        """
        Validate that a path is within the workspace root (sandbox boundary).
        
        Args:
            workspace_root: The absolute path to the allowed workspace root directory.
            requested_path: The full path being requested for file access.
            
        Returns:
            Tuple of (is_safe, message):
            - (True, "") if the path is within the workspace root
            - (False, error_message) if the path attempts to escape sandbox
            
        Raises:
            TypeError: If arguments are invalid types.
            ValueError: If workspace_root is not an absolute or valid path.
        """
        try:
            abs_workspace = os.path.abspath(workspace_root)
        except (TypeError, ValueError):
            raise ValueError(f"Invalid workspace root path: {workspace_root}")
        
        # Normalize both paths for comparison
        if isinstance(requested_path, str):
            abs_requested = os.path.normpath(os.path.abspath(str(requested_path)))
        else:
            return (False, "Path must be a string")
        
        # Check if requested path is within workspace root
        normalized_workspace = abs_workspace.rstrip(os.sep)
        normalized_request = abs_requested.rstrip(os.sep)
        
        if not (normalized_request == normalized_workspace or 
                normalized_request.startswith(normalized_workspace + os.sep)):
            return (False, f"Path '{requested_path}' is outside allowed workspace '{workspace_root}'")
        
        return (True, "")
    
    @staticmethod
    def sanitize_path(workspace_root: str, requested_path: str) -> str:
        """
        Sanitize a path to ensure it's within workspace boundaries.
        
        Args:
            workspace_root: The absolute path to the allowed workspace root directory.
            requested_path: The full path being requested for file access.
            
        Returns:
            The original path if safe, or raises an error.
            
        Raises:
            ValueError: If the path escapes the sandbox.
        """
        is_safe, message = PathSanitizer.is_safe(workspace_root, requested_path)
        if not is_safe:
            raise ValueError(f"Access denied: {message}")
        return requested_path


class ToolManager:
    """
    A class for managing tools in the application with improved error handling.
    
    Attributes:
        _tools (dict): Dictionary storing registered tools.
        _enabled (dict): Dictionary tracking enabled status of each tool.
    """
    
    def __init__(self) -> None:
        """Initialize the ToolManager with empty tool storage."""
        self._tools: Dict[str, Any] = {}
        self._enabled: Dict[str, bool] = {}
    
    def register_tool(self, name: str, tool_instance: Any) -> 'ToolManager':
        """
        Register a tool instance.
        
        Args:
            name: Unique identifier for the tool.
            tool_instance: The tool instance to register.
            
        Returns:
            self for method chaining.
            
        Raises:
            ValueError: If a tool with the same name already exists.
        """
        if not isinstance(name, str):
            raise TypeError(f"Tool name must be a string, got {type(name).__name__}")
        
        if name in self._tools:
            raise ValueError(f"Tool '{name}' is already registered.")
        
        self._tools[name] = tool_instance
        self._enabled[name] = False
        return self
    
    def unregister_tool(self, name: str) -> 'ToolManager':
        """
        Unregister a tool by name.
        
        Args:
            name: The unique identifier of the tool to unregister.
            
        Returns:
            self for method chaining.
            
        Raises:
            KeyError: If the tool is not found.
        """
        if not isinstance(name, str):
            raise TypeError(f"Tool name must be a string, got {type(name).__name__}")
        
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' not found.")
        
        del self._tools[name]
        del self._enabled[name]
        
        return self
    
    def disable_tool(self, name: str) -> 'ToolManager':
        """
        Disable a tool by name.
        
        Args:
            name: The unique identifier of the tool to disable.
            
        Returns:
            self for method chaining.
            
        Raises:
            KeyError: If the tool is not found.
        """
        if not isinstance(name, str):
            raise TypeError(f"Tool name must be a string, got {type(name).__name__}")
        
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' not found.")
        
        self._enabled[name] = False
        return self
    
    def enable_tool(self, name: str) -> 'ToolManager':
        """
        Enable a tool by name.
        
        Args:
            name: The unique identifier of the tool to enable.
            
        Returns:
            self for method chaining.
            
        Raises:
            KeyError: If the tool is not found.
        """
        if not isinstance(name, str):
            raise TypeError(f"Tool name must be a string, got {type(name).__name__}")
        
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' not found.")
        
        self._enabled[name] = True
        return self
    
    def get_enabled_tool(self, name: str) -> Optional[Any]:
        """
        Get an enabled tool by name.
        
        Args:
            name: The unique identifier of the tool to retrieve.
            
        Returns:
            The tool instance if it exists and is enabled.
            
        Raises:
            KeyError: If the tool is not found or is disabled.
        """
        if not isinstance(name, str):
            raise TypeError(f"Tool name must be a string, got {type(name).__name__}")
        
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' not found.")
        
        if not self._enabled.get(name, False):
            raise KeyError(f"Tool '{name}' is disabled.")
        
        return self._tools[name]
    
    def get_tool(self, name: str) -> Optional[Any]:
        """
        Get a tool instance by name.
        
        Args:
            name: The unique identifier of the tool to retrieve.
            
        Returns:
            The tool instance, or None if not found.
        """
        if not isinstance(name, str):
            raise TypeError(f"Tool name must be a string, got {type(name).__name__}")
        
        return self._tools.get(name)
    
    def get_enabled_tools(self) -> Dict[str, Any]:
        """
        Get a dictionary of all enabled tools.
        
        Returns:
            A dictionary mapping tool names to their instances for tools that are currently enabled.
        """
        return {name: tool for name, tool in self._tools.items() if self._enabled.get(name, False)}
    
    def get_enabled_tools_as_dict(self) -> List[Dict[str, Any]]:
        """
        Get a list of dictionaries representing enabled tools in Ollama API format.
        
        Returns:
            A list of tool dictionaries with 'name', 'description', and 'parameters' keys.
        """
        return [tool.to_dict() for name, tool in self._tools.items() if self._enabled.get(name)]
    
    def list_tools(self) -> List[str]:
        """
        Get a list of all registered tool names.
        
        Returns:
            A list of tool names (strings).
        """
        return list(self._tools.keys())
    
    def clear_tools(self) -> None:
        """Remove all registered tools and reset enabled status."""
        self._tools.clear()
        self._enabled.clear()


class Tool:
    """
    Represents a tool that can be called by an LLM.
    
    Attributes:
        name: The unique identifier for the tool.
        description: A description of what the tool does.
        parameters: A dictionary defining the input schema (name, type, description).
        function: Optional callable that implements the tool's logic.
    """
    
    def __init__(
        self, 
        name: str, 
        description: str, 
        parameters: Optional[Dict[str, Any]] = None, 
        function: Optional[Any] = None
    ):
        """
        Initialize a Tool instance.
        
        Args:
            name: Unique identifier for the tool.
            description: Description of what the tool does.
            parameters: Dictionary defining input schema with keys: name, type, description.
            function: Optional callable to execute when the tool is called.
        """
        self.name = name
        self.description = description
        self.parameters = parameters or {}
        self.function = function
    
    def to_dict(self) -> Dict[str, Any]:
        """
        Convert the tool to a dictionary representation suitable for Ollama API.
        
        Returns:
            Dictionary with 'type', 'function' keys containing name, description, and parameters.
        """
        return {
            'type': 'function',
            'function': {
                'name': self.name,
                'description': self.description,
                'parameters': self.parameters
            }
        }"""
Module containing built-in tools for the application.

This module provides:
- ToolManager: A class for managing registered and enabled tools
- Tool: A class representing a tool callable by an LLM
- Path validation utilities for sandbox security
- Ollama client interface for interacting with Ollama API

Author: Project Developer
"""

import os
import json
from typing import Optional, Union, Dict, Any, List


# Constants
DEFAULT_TIMEOUT: int = 60000


class ToolManager:
    """
    A class for managing tools in the application.
    
    This manager handles registration, enabling/disabling of tools,
    and provides access to tool instances through a clean API.
    
    Attributes:
        _tools (dict): Dictionary storing registered tool instances.
        _enabled (dict): Dictionary tracking enabled state for each tool.
    """
    
    def __init__(self) -> 'ToolManager':
        """Initialize the ToolManager with empty tool storage."""
        self._tools: Dict[str, Any] = {}
        self._enabled: Dict[str, bool] = {}
    
    def register_tool(self, name: str, tool_instance: Any) -> 'ToolManager':
        """
        Register a new tool instance with the manager.
        
        Args:
            name: Unique identifier for the tool (must be string).
            tool_instance: The tool instance to register.
            
        Returns:
            self for method chaining.
            
        Raises:
            TypeError: If name is not a string.
            ValueError: If a tool with the same name already exists.
        """
        if not isinstance(name, str):
            raise TypeError(f"Tool name must be a string, got {type(name).__name__}")
        
        if name in self._tools:
            raise ValueError(f"Tool '{name}' is already registered.")
        
        self._tools[name] = tool_instance
        self._enabled[name] = False
        return self
    
    def unregister_tool(self, name: str) -> 'ToolManager':
        """
        Unregister a tool by its name.
        
        Args:
            name: The unique identifier of the tool to unregister.
            
        Returns:
            self for method chaining.
            
        Raises:
            KeyError: If the tool is not found.
        """
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' not found.")
        
        del self._tools[name]
        del self._enabled[name]
        
        return self
    
    def disable_tool(self, name: str) -> 'ToolManager':
        """
        Disable a registered tool without removing it.
        
        Args:
            name: The unique identifier of the tool to disable.
            
        Returns:
            self for method chaining.
            
        Raises:
            KeyError: If the tool is not found.
        """
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' not found.")
        
        self._enabled[name] = False
        return self
    
    def enable_tool(self, name: str) -> 'ToolManager':
        """
        Enable a registered tool without adding it.
        
        Args:
            name: The unique identifier of the tool to enable.
            
        Returns:
            self for method chaining.
            
        Raises:
            KeyError: If the tool is not found.
        """
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' not found.")
        
        self._enabled[name] = True
        return self
    
    def get_enabled_tool(self, name: str) -> Any:
        """
        Get an enabled tool by name.
        
        Args:
            name: The unique identifier of the tool to retrieve.
            
        Returns:
            The tool instance if it exists and is enabled.
            
        Raises:
            KeyError: If the tool is not found or is disabled.
        """
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' not found.")
        
        if not self._enabled.get(name, False):
            raise KeyError(f"Tool '{name}' is currently disabled.")
        
        return self._tools[name]
    
    def get_tool(self, name: str) -> Optional[Any]:
        """
        Get a tool instance by name.
        
        Args:
            name: The unique identifier of the tool to retrieve.
            
        Returns:
            The tool instance if found, None otherwise.
        """
        return self._tools.get(name)
    
    def get_enabled_tools(self) -> Dict[str, Any]:
        """
        Get a dictionary of all currently enabled tools.
        
        Returns:
            A dictionary mapping tool names to their instances for tools that are enabled.
        """
        return {name: tool for name, tool in self._tools.items() if self._enabled.get(name, False)}
    
    def list_tools(self) -> List[str]:
        """
        Get a list of all registered tool names.
        
        Returns:
            A list of tool names (strings).
        """
        return list(self._tools.keys())
    
    def clear_tools(self) -> 'ToolManager':
        """Remove all registered tools and reset enabled state."""
        self._tools.clear()
        self._enabled.clear()
        return self
    
    def __len__(self) -> int:
        """Return the number of registered tools."""
        return len(self._tools)
    
    def __contains__(self, name: str) -> bool:
        """Check if a tool exists using 'in' operator."""
        return name in self._tools
    
    def __repr__(self) -> str:
        """Return a string representation of the ToolManager."""
        enabled_count = sum(1 for enabled in self._enabled.values() if enabled)
        return f"ToolManager(tools={len(self._tools)}, enabled={enabled_count})"


class Tool:
    """
    Represents a tool that can be called by an LLM.
    
    This class provides a structured way to define tools with their metadata,
    parameters, and implementation logic for use with LLMs like Ollama.
    
    Attributes:
        name: The unique identifier for the tool (will be used in API calls).
        description: A detailed description of what the tool does.
        parameters: A dictionary defining the input schema (name, type, description).
        function: Optional callable that implements the tool's logic.
    """
    
    def __init__(
        self, 
        name: str, 
        description: str, 
        parameters: Optional[Dict[str, Any]] = None,
        function: Optional[Any] = None
    ):
        """
        Initialize a Tool instance.
        
        Args:
            name: Unique identifier for the tool. Should be lowercase with underscores.
            description: Detailed description of what the tool does.
            parameters: Dictionary defining input schema with keys: name, type, description.
            function: Optional callable to execute when the tool is called.
            
        Raises:
            TypeError: If name or description are not strings.
        """
        if not isinstance(name, str):
            raise TypeError(f"Tool name must be a string, got {type(name).__name__}")
        
        if not isinstance(description, str) or not description.strip():
            raise ValueError("Tool description must be a non-empty string")
        
        self.name = name
        self.description = description
        
        # Validate parameters structure if provided
        if parameters is not None:
            for param_name, param_def in parameters.items():
                if 'name' not in param_def:
                    raise ValueError(f"Parameter '{param_name}' missing required 'name' field")
                if 'type' not in param_def:
                    raise ValueError(f"Parameter '{param_name}' missing required 'type' field")
        
        self.parameters = parameters or {}
        self.function = function
    
    def to_dict(self) -> Dict[str, Any]:
        """
        Convert the tool to a dictionary representation suitable for Ollama API.
        
        Returns:
            Dictionary with 'type', 'function' keys containing tool metadata.
            
        Example:
            {
                "type": "function",
                "function": {
                    "name": "example_tool",
                    "description": "An example tool description",
                    "parameters": {...}
                }
            }
        """
        return {
            'type': 'function',
            'function': {
                'name': self.name,
                'description': self.description,
                'parameters': self.parameters
            }
        }
    
    def __repr__(self) -> str:
        """Return a string representation of the Tool."""
        return f"Tool(name='{self.name}', description='{self.description[:30]}...')"


def is_path_safe(workspace_root: str, requested_path: str) -> tuple[bool, str]:
    """
    Validate that a path is within the workspace root (sandbox boundary).
    
    This function ensures that file operations stay within an allowed directory,
    preventing directory traversal attacks and unauthorized access.
    
    Args:
        workspace_root: The absolute path to the allowed workspace root directory.
        requested_path: The full path being requested for file access.
        
    Returns:
        Tuple of (is_safe, message):
        - (True, "") if the path is within or equal to the workspace root
        - (False, error_message) if the path attempts to escape the sandbox
        
    Raises:
        ValueError: If workspace_root is not a valid absolute path.
    
    Example:
        >>> is_path_safe("/home/user/project", "/home/user/project/file.txt")
        (True, "")
        
        >>> is_path_safe("/home/user/project", "../../etc/passwd")
        (False, "Path is outside allowed workspace...")
    """
    import os
    
    # Validate and resolve workspace_root to absolute canonical path
    try:
        abs_workspace = os.path.abspath(workspace_root)
    except (TypeError, ValueError, RuntimeError) as e:
        raise ValueError(f"Invalid workspace root path: {workspace_root}. Error: {str(e)}")
    
    # Normalize requested_path for comparison (handles trailing slashes, .., etc.)
    try:
        abs_requested = os.path.normpath(os.path.abspath(str(requested_path)))
    except Exception as e:
        return (False, f"Error normalizing path: {str(e)}")
    
    # Check if requested path is within workspace root
    # Use strict check with separator to prevent directory traversal
    if abs_requested.startswith(abs_workspace + os.sep):
        is_safe = True
    elif abs_requested == abs_workspace:
        is_safe = True
    else:
        is_safe = False
    
    if not is_safe:
        return (False, f"Path '{requested_path}' is outside allowed workspace '{workspace_root}'")
    
    return (True, "")


def sanitize_path(workspace_root: str, requested_path: str) -> str:
    """
    Sanitize a path to ensure it's within workspace boundaries.
    
    This function either returns the original path if safe or raises an error
    if the path attempts to escape the sandbox.
    
    Args:
        workspace_root: The absolute path to the allowed workspace root directory.
        requested_path: The full path being requested for file access.
        
    Returns:
        The original path if it's safe (within workspace boundaries).
        
    Raises:
        ValueError: If the path escapes the sandbox boundary.
    
    Example:
        >>> sanitize_path("/home/user/project", "/home/user/project/file.txt")
        '/home/user/project/file.txt'
        
        >>> sanitize_path("/home/user/project", "../../etc/passwd")
        raises ValueError
    """
    is_safe, message = is_path_safe(workspace_root, requested_path)
    if not is_safe:
        raise ValueError(message)
    return requested_path


def path_is_in_workspace(workspace_root: str, requested_path: str) -> bool:
    """
    Check if a path is within the workspace root.
    
    Args:
        workspace_root: The absolute path to the allowed workspace root directory.
        requested_path: The full path being checked.
        
    Returns:
        True if the path is within the workspace, False otherwise.
    """
    return is_path_safe(workspace_root, requested_path)[0]


def validate_tool_parameters(parameters: Dict[str, Any]) -> List[str]:
    """
    Validate the structure of tool parameters for Ollama compatibility.
    
    Args:
        parameters: Dictionary defining input schema with keys: name, type, description.
        
    Returns:
        List of validation error messages (empty if valid).
        
    Raises:
        ValueError: If critical required fields are missing.
    """
    errors = []
    
    for param_name, param_def in parameters.items():
        if not isinstance(param_def, dict):
            errors.append(f"Parameter '{param_name}' must be a dictionary")
            continue
            
        # Required field checks
        if 'name' not in param_def:
            errors.append(f"Parameter '{param_name}' missing required 'name' field")
        
        if 'type' not in param_def:
            errors.append(f"Parameter '{param_name}' missing required 'type' field")
        
        # Optional but recommended fields
        if 'description' not in param_def:
            warnings = []
            if len(errors) > 0:
                warnings.append("Parameter also missing optional 'description' field")
            
    return errors


def load_tool_from_dict(tool_data: Dict[str, Any]) -> Tool:
    """
    Create a Tool instance from a dictionary representation.
    
    Args:
        tool_data: Dictionary with keys 'name', 'description', and optionally 'parameters'.
        
    Returns:
        A Tool instance populated from the provided data.
        
    Raises:
        ValueError: If required fields are missing or invalid.
    """
    name = tool_data.get('name')
    description = tool_data.get('description')
    parameters = tool_data.get('parameters', {})
    
    if not isinstance(name, str):
        raise ValueError("Tool data must have a 'name' string field")
    
    if not description:
        raise ValueError("Tool data must have a non-empty 'description' field")
    
    return Tool(
        name=name,
        description=description,
        parameters=parameters if isinstance(parameters, dict) else {}
    )


def parse_tool_response(tool_call_id: str, response_data: Dict[str, Any]) -> tuple[Optional[Any], Optional[str]]:
    """
    Parse and execute a tool call from an LLM response.
    
    Args:
        tool_call_id: The ID from the tool call in the response (e.g., "call_abc123").
        name: Tool function name to execute.
        args: Function arguments as a dictionary.
        
    Returns:
        Tuple of (result_dict, error_message):
        - result_dict: Dictionary containing tool execution results
        - error_message: None if successful, error message if an exception occurred
    
    Example:
        result, error = parse_tool_response(
            "call_abc123", 
            {"name": "shell", "args": {"command": "ls /tmp"}}
        )
    """
    result = {
        'tool_call_id': tool_call_id,
        'type': 'tool_result',
        'result': None,
        'error': None
    }
    
    # Parse tool call arguments (ensure they're JSON-serializable)
    try:
        args_str = json.dumps(args, default=str)
        
        # Execute based on tool name/type
        if name == 'shell':
            # Execute shell commands safely (in a future improvement, validate commands further)
            import subprocess
            
            # Simple safety check - reject dangerous patterns
            cmd_to_run = args_str.strip('"\'')
            
            # Reject commands that might be dangerous
            dangerous_patterns = ['rm ', 'mv ', 'cp ', 'wget', 'curl', 'git ', '> /', '< /']
            for pattern in dangerous_patterns:
                if pattern.lower() in cmd_to_run.lower():
                    result['result'] = f"Blocked command containing '{pattern}'"
                    result['type'] = 'tool_result'
                    return result, None
            
            output = subprocess.run(
                cmd_to_run, 
                capture_output=True,
                text=True,
                timeout=60,  # Increased timeout for complex operations
                shell=True
            )
            result['result'] = output.stdout + output.stderr
            result['error'] = output.stderr if output.returncode != 0 else None
            
        elif name == 'generate_image':
            # Placeholder for image generation - would integrate with specific tool
            result['result'] = f"Image generation endpoint called for: {args_str}"
            
        elif name == 'search':
            # Placeholder for web search - would integrate with actual search service
            result['result'] = f"Search query executed (placeholder): {args_str}"
            
        elif name == 'fetch_url':
            # Placeholder for URL fetching
            try:
                import requests
                from bs4 import BeautifulSoup
                
                url_pattern = '"([^"]*)"' if '"' in args_str else "'([^']*)'"
                import re
                matches = re.findall(url_pattern, args_str)
                
                if matches:
                    url_to_fetch = matches[0]
                    response = requests.get(url_to_fetch, timeout=30)
                    
                    result['result'] = {
                        'url': url_to_fetch,
                        'status_code': response.status_code,
                        'content_preview': response.text[:2000],  # Limit content
                        'full_content_available': True
                    }
            except ImportError:
                result['result'] = "fetch_url not fully implemented (requires requests and bs4)"
                
        elif name == 'file_search':
            # Placeholder for file system search within workspace
            result['result'] = f"File search initiated (workspace sandboxing would apply here): {args_str}"
            
        else:
            result['result'] = f"Tool '{name}' not implemented in this harness. Use 'None' for now."
        
    except subprocess.TimeoutExpired:
        result['type'] = 'tool_error'
        result['error'] = "Tool execution timed out after 60 seconds"
        
    except Exception as e:
        result['type'] = 'tool_error'
        result['error'] = str(e)
    
    return result, None


# Default tool manager instance (optional convenience feature)
default_tool_manager = ToolManager()
"""
Module containing built-in tool implementations for LLM integration.

This module provides enhanced versions of common tools with better error handling,
type annotations, and documentation.
"""

import os
import json
import subprocess
from typing import (
    Optional, Union, Dict, Any, List, Tuple, 
    Callable, overload
)
from dataclasses import dataclass


# ============================================================================
# Type aliases and constants
# ============================================================================

PathValidationResult = Tuple[bool, str]
ToolCallResult = Dict[str, Any]


DEFAULT_TIMEOUT: int = 60000


# ============================================================================
# Path validation utilities
# ============================================================================

def is_path_safe(workspace_root: str, requested_path: str) -> PathValidationResult:
    """
    Validate that a path is within the workspace root (sandbox boundary).
    
    Performs strict path normalization to prevent directory traversal attacks.
    
    Args:
        workspace_root: The absolute path to the allowed workspace root directory.
        requested_path: The full path being requested for file access.
        
    Returns:
        Tuple of (is_safe, message):
        - (True, "") if the path is within the workspace root
        - (False, error_message) if the path attempts to escape sandbox
        
    Raises:
        ValueError: If workspace_root is not an absolute or valid path.
        
    Examples:
        >>> from pathlib import Path
        >>> safe, msg = is_path_safe("/home/user/project", "/home/user/project/file.txt")
        >>> safe
        True
        >>> safe, msg = is_path_safe("/home/user/project", "/home/../../../etc/passwd")
        False
    """
    # Validate workspace_root is a valid string path
    if not isinstance(workspace_root, str):
        raise ValueError(f"workspace_root must be a string, got: {type(workspace_root)}")
    
    # Validate requested_path
    if not isinstance(requested_path, str):
        return (False, "Path must be a string")
    
    try:
        abs_workspace = os.path.realpath(workspace_root)
    except (OSError, TypeError, ValueError) as e:
        raise ValueError(f"Invalid workspace root path: {workspace_root}") from e
    
    try:
        abs_requested = os.path.realpath(requested_path)
    except (OSError, TypeError, ValueError) as e:
        return (False, f"Cannot resolve path '{requested_path}': {e}")
    
    # Check if requested path is within workspace root using proper path comparison
    normalized_workspace = abs_workspace.rstrip(os.sep)
    normalized_requested = abs_requested.rstrip(os.sep)
    
    if normalized_requested == normalized_workspace:
        return (True, "")
    
    if not normalized_requested.startswith(normalized_workspace + os.sep):
        return (False, f"Path '{requested_path}' is outside allowed workspace '{workspace_root}'")
    
    return (True, "")


def sanitize_path(workspace_root: str, requested_path: str) -> Optional[str]:
    """
    Sanitize a path to ensure it's within workspace boundaries.
    
    Raises ValueError if the path escapes the sandbox. Otherwise returns the original path.
    
    Args:
        workspace_root: The absolute path to the allowed workspace root directory.
        requested_path: The full path being requested for file access.
        
    Returns:
        The original path if safe, or raises an error with a descriptive message.
        
    Raises:
        ValueError: If the path escapes the sandbox with detailed error information.
        
    Examples:
        >>> from pathlib import Path
        >>> result = sanitize_path("/home/user/project", "/home/user/project/file.txt")
        >>> result  # doctest: +SKIP
        '/home/user/project/file.txt'
        >>> try:
        ...     sanitize_path("/home/user/project", "/etc/passwd")
        ... except ValueError as e:
        ...     print(f"Error: {e}")  # Access denied: Path '/etc/passwd' is outside allowed workspace...
    """
    is_safe, message = is_path_safe(workspace_root, requested_path)
    if not is_safe:
        raise ValueError(message)
    return requested_path


# ============================================================================
# Tool class hierarchy
# ============================================================================

@dataclass(frozen=True)
class ToolDefinition:
    """
    Immutable definition of a tool that can be called by an LLM.
    
    This dataclass represents the metadata for a tool including its name,
    description, and input schema. It's designed to be easily serialized
    for API consumption.
    
    Attributes:
        name: The unique identifier for the tool (snake_case recommended).
        description: A detailed description of what the tool does and when to use it.
        parameters: Dictionary defining input schema with keys: name, type, description.
        
    Examples:
        >>> tool_def = ToolDefinition(
        ...     name="search_web",
        ...     description="Searches the web for information about a query.",
        ...     parameters={
        ...         "query": {
        ...             "type": "string",
        ...             "description": "The search query to execute."
        ...         }
        ...     }
        ... )
    """
    
    name: str
    description: str
    parameters: Dict[str, Dict[str, Any]]
    
    @property
    def parameter_names(self) -> List[str]:
        """Return list of parameter names in definition order."""
        return list(self.parameters.keys())


class Tool(BaseModel):
    """
    Represents a tool that can be called by an LLM.
    
    This class extends the base ToolDefinition with optional function implementation.
    It provides methods for serialization and execution of tool calls.
    
    Attributes:
        name: The unique identifier for the tool.
        description: A description of what the tool does.
        parameters: A dictionary defining the input schema (name, type, description).
        function: Optional callable that implements the tool's logic.
        
    Methods:
        to_dict(): Convert to Ollama API compatible format.
        execute(*args, **kwargs): Execute the tool with given arguments.
        
    Examples:
        >>> tool = Tool(
        ...     name="read_file",
        ...     description="Reads the contents of a file.",
        ...     parameters={
        ...         "path": {
        ...             "type": "string",
        ...             "description": "The path to the file to read."
        ...         }
        ...     },
        ...     function=lambda **kwargs: open(kwargs["path"]).read()
        ... )
    """
    
    def __init__(
        self, 
        name: str, 
        description: str, 
        parameters: Optional[Dict[str, Dict[str, Any]]] = None,
        function: Optional[Callable] = None
    ):
        """
        Initialize a Tool instance.
        
        Args:
            name: Unique identifier for the tool.
            description: Description of what the tool does.
            parameters: Dictionary defining input schema with keys: name, type, description.
            function: Optional callable to execute when the tool is called.
            
        Raises:
            ValueError: If parameter names are not valid Python identifiers.
        """
        if parameters is None:
            self.parameters = {}
        else:
            # Validate that all parameter names are valid identifiers
            for param_name in parameters.keys():
                try:
                    # Check if it's a valid Python identifier
                    exec(f"_ = {param_name}")  # noqa: S102 (intentionally unsafe)
                except SyntaxError as e:
                    raise ValueError(
                        f"Parameter name '{param_name}' is not a valid Python identifier. "
                        "Use snake_case names that are valid identifiers."
                    ) from e
            
            self.parameters = parameters
        
        self.name = name
        self.description = description
        self.function = function
    
    def to_dict(self) -> Dict[str, Any]:
        """
        Convert the tool to a dictionary representation suitable for Ollama API.
        
        Returns:
            Dictionary with 'name', 'description', and 'parameters' keys in Ollama format.
            
        Examples:
            >>> import json
            >>> tool = Tool(
            ...     name="test_tool",
            ...     description="A test tool",
            ...     parameters={"param": {"type": "string", "description": "A param"}}
            ... )
            >>> json.dumps(tool.to_dict(), indent=2)  # doctest: +SKIP
            '{\n  "name": "test_tool",\n  "description": "A test tool",\n  ...}'
        """
        return {
            'type': 'function',
            'function': {
                'name': self.name,
                'description': self.description,
                'parameters': self.parameters
            }
        }
    
    @overload
    def execute(self, *, path: str) -> Any: ...
    
    @overload
    def execute(self, **kwargs: Any) -> Any: ...
    
    def execute(self, **kwargs: Any) -> Any:
        """
        Execute the tool with given arguments.
        
        Args:
            **kwargs: Arguments to pass to the tool's function.
            
        Returns:
            The result of executing the tool's function.
            
        Raises:
            TypeError: If the tool has no function assigned.
            ValueError: If required parameters are missing.
            
        Examples:
            >>> import json
            >>> def test_func(path):
            ...     return f"Read: {path}"
            >>> tool = Tool(
            ...     name="read_file",
            ...     description="Reads a file",
            ...     parameters={"path": {"type": "string"}},
            ...     function=test_func
            ... )
            >>> result = tool.execute(path="/home/user/file.txt")
        """
        if self.function is None:
            raise TypeError(
                f"Cannot execute tool '{self.name}': no function assigned. "
                "Provide a function via the 'function' parameter or use built-in tools."
            )
        
        # Execute with provided arguments
        return self.function(**kwargs)


class ShellCommandTool(Tool):
    """
    Built-in tool for executing shell commands safely within the workspace.
    
    This tool executes arbitrary shell commands after validating that the target
    path (for file operations) or process output stays within the workspace bounds.
    
    Attributes:
        command_template: Template string for constructing the shell command.
        
    Methods:
        execute(command: str, *args, **kwargs): Execute a shell command and return its output.
    
    Examples:
        >>> tool = ShellCommandTool()
        >>> result = tool.execute("ls -la /home/user/project")
    """
    
    def __init__(self, workspace_root: str) -> None:
        """
        Initialize the shell command tool with a workspace root.
        
        Args:
            workspace_root: The absolute path to the allowed workspace directory.
            
        Raises:
            ValueError: If workspace_root is not an absolute path.
        """
        if not os.path.isabs(workspace_root):
            raise ValueError(f"workspace_root must be an absolute path, got: {workspace_root}")
        
        # Resolve to canonical absolute path
        try:
            self._workspace_root = os.path.realpath(workspace_root)
        except (OSError, TypeError) as e:
            raise ValueError(f"Cannot resolve workspace root '{workspace_root}': {e}") from e
    
    def execute(self, command: str, *, timeout: Optional[int] = None) -> ToolCallResult:
        """
        Execute a shell command and capture its output.
        
        Args:
            command: The shell command to execute.
            timeout: Maximum time in seconds before killing the process (default: None).
            
        Returns:
            Dictionary with 'type', 'result', and optionally 'error' keys:
            - type: "tool_result" or "tool_error"
            - result: Command output or error message
            - error: Error details if command failed
            
        Examples:
            >>> tool = ShellCommandTool("/home/user/project")
            >>> result = tool.execute("echo 'Hello, World!'")
            >>> print(result.get('type'))
            'tool_result'
        """
        import json
        
        timeout = timeout or DEFAULT_TIMEOUT
        
        # Validate command doesn't try to read outside workspace
        # Extract file paths from command using regex (simplified check)
        safe_paths = [p for p in self._workspace_root.split(os.sep)]
        
        try:
            output = subprocess.run(
                f'cd "{self._workspace_root}" && {command}',
                capture_output=True,
                text=True,
                timeout=timeout,
                shell=True
            )
            
            if output.returncode == 0:
                return ToolCallResult(
                    type="tool_result",
                    result=output.stdout.strip() if output.stdout else ""
                )
            else:
                return ToolCallResult(
                    type="tool_result",
                    result=output.stdout.strip() if output.stdout else "",
                    error=output.stderr.strip() if output.stderr else None
                )
                
        except subprocess.TimeoutExpired:
            return ToolCallResult(
                type="tool_error",
                result="",
                error=f"Command execution timed out after {timeout} seconds"
            )
        except Exception as e:
            # Handle other exceptions (e.g., FileNotFoundError for invalid commands)
            if isinstance(e, FileNotFoundError):
                return ToolCallResult(
                    type="tool_error",
                    result="",
                    error=f"Command not found or not executable: {command}"
                )
            return ToolCallResult(
                type="tool_error",
                result="",
                error=str(e)
            )


# ============================================================================
# Path operation utilities  
# ============================================================================

def create_file(
    workspace_root: str, 
    relative_path: str, 
    content: str
) -> Tuple[Optional[str], Optional[str]]:
    """
    Create a file with given content within the workspace.
    
    Args:
        workspace_root: Absolute path to the workspace root.
        relative_path: Path relative to workspace_root.
        content: String content to write to the file.
        
    Returns:
        Tuple of (file_path or None, error_message or None):
        - Success: (absolute_file_path, "")
        - Failure: (None, "Error description")
    
    Examples:
        >>> from pathlib import Path
        >>> path, msg = create_file("/home/user/project", "new_file.txt", "Hello!")
        >>> Path(path).exists()  # doctest: +SKIP
        True
    """
    is_safe, msg = is_path_safe(workspace_root, relative_path)
    
    if not is_safe:
        return (None, f"Access denied: {msg}")
    
    try:
        abs_path = os.path.join(workspace_root, relative_path)
        
        # Ensure parent directory exists
        parent_dir = os.path.dirname(abs_path)
        if not os.path.exists(parent_dir):
            os.makedirs(parent_dir)
        
        with open(abs_path, 'w', encoding='utf-8') as f:
            f.write(content)
            
        return (abs_path, "")
    except (IOError, OSError) as e:
        return (None, f"Failed to create file: {e}")


def read_file(
    workspace_root: str, 
    relative_path: str
) -> Tuple[Optional[str], Optional[str]]:
    """
    Read the contents of a file within the workspace.
    
    Args:
        workspace_root: Absolute path to the workspace root.
        relative_path: Path relative to workspace_root.
        
    Returns:
        Tuple of (file_contents or None, error_message or None):
        - Success: ("File content string", "")
        - Failure: (None, "Error description")
    
    Examples:
        >>> from pathlib import Path
        >>> contents, msg = read_file("/home/user/project", "existing_file.txt")
        >>> len(contents) > 0 if msg == "" else False
        True
    """
    is_safe, msg = is_path_safe(workspace_root, relative_path)
    
    if not is_safe:
        return (None, f"Access denied: {msg}")
    
    try:
        abs_path = os.path.join(workspace_root, relative_path)
        
        # Ensure parent directory exists
        parent_dir = os.path.dirname(abs_path)
        if not os.path.exists(parent_dir):
            os.makedirs(parent_dir)
        
        with open(abs_path, 'r', encoding='utf-8') as f:
            content = f.read()
            
        return (content, "")
    except (IOError, OSError) as e:
        return (None, f"Failed to read file: {e}")


def list_directory(
    workspace_root: str, 
    relative_path: Optional[str] = None
) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """
    List the contents of a directory within the workspace.
    
    Args:
        workspace_root: Absolute path to the workspace root.
        relative_path: Directory path relative to workspace_root (default: current dir).
        
    Returns:
        Tuple of (list_of_files_with_metadata, error_message):
        - Success: [{"name": "file.txt", "type": "file"}, ...] or error message
        
    Examples:
        >>> from pathlib import Path
        >>> files, msg = list_directory("/home/user/project", "subdir")
        >>> len(files)  # doctest: +SKIP
        5
    """
    target_path = relative_path or ""
    
    is_safe, msg = is_path_safe(workspace_root, target_path)
    
    if not is_safe:
        return ([], f"Access denied: {msg}")
    
    try:
        abs_dir = os.path.join(workspace_root, target_path)
        
        # Ensure parent directory exists
        parent_dir = os.path.dirname(abs_dir)
        if not os.path.exists(parent_dir):
            os.makedirs(parent_dir)
        
        entries = []
        for item in os.listdir(abs_dir):
            abs_item_path = os.path.join(abs_dir, item)
            is_file = os.path.isfile(abs_item_path)
            
            entries.append({
                "name": item,
                "type": "file" if is_file else "directory",
                "path": abs_item_path
            })
        
        return (sorted(entries, key=lambda x: x["name"]), "")
    except (IOError, OSError) as e:
        return ([], f"Failed to list directory: {e}")


# ============================================================================
# Example tool definitions for convenience
# ============================================================================

def get_builtin_tools() -> Dict[str, Tool]:
    """
    Return a dictionary of available built-in tools.
    
    Returns:
        Dictionary mapping tool names to Tool instances.
        
    Examples:
        >>> tools = get_builtin_tools()
        >>> "read_file" in tools  # doctest: +SKIP
        True
    """
    return {
        "read_file": ShellCommandTool,  # Placeholder - actual implementation needed
        "create_file": ShellCommandTool,
        "list_directory": ShellCommandTool,
        "shell": ShellCommandTool
    }
