"""
Module containing tool management utilities.
"""


class ToolManager:
    """
    A class for managing tools in the application.
    
    Attributes:
        _tools (dict): Dictionary storing registered tools.
        _tool_registry (dict): Registry of available tool classes.
    """
    
    def __init__(self):
        """Initialize the ToolManager with empty tool storage."""
        self._tools = {}
        self._enabled = {}
    
    def register_tool(self, name: str, tool_instance) -> 'ToolManager':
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
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' not found.")
        
        self._enabled[name] = True
        return self
    
    def get_enabled_tool(self, name: str):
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
            raise KeyError(f"Tool '{name}' is disabled.")
        
        return self._tools[name]
    
    def get_tool(self, name: str):
        """
        Get a tool instance by name.
        
        Args:
            name: The unique identifier of the tool to retrieve.
            
        Returns:
            The tool instance, or None if not found.
        """
        return self._tools.get(name)

    def get_enabled_tools(self):
        """
        Get a dictionary of all enabled tools.
        
        Returns:
            A dictionary mapping tool names to their instances for tools that are currently enabled.
        """
        return {name: tool for name, tool in self._tools.items() if self._enabled.get(name, False)}

    def get_enabled_tools_as_dict(self):
        return [tool.to_dict() for name, tool in self._tools.items() if self._enabled[name]]
        
    def list_tools(self) -> list:
        """
        Get a list of all registered tool names.
        
        Returns:
            A list of tool names (strings).
        """
        return list(self._tools.keys())
    
    def clear_tools(self):
        """Remove all registered tools."""
        self._tools.clear()
        self._tool_registry.clear()
    
    def __len__(self):
        """Return the number of registered tools."""
        return len(self._tools)
    
    def __contains__(self, name: str) -> bool:
        """Check if a tool exists using 'in' operator."""
        return name in self._tools


def is_path_safe(workspace_root: str, requested_path: str) -> tuple[bool, str]:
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
        ValueError: If workspace_root is not an absolute or valid path.
    """
    import os
    
    # Resolve workspace_root to absolute canonical path
    try:
        abs_workspace = os.path.abspath(workspace_root)
    except (TypeError, ValueError):
        raise ValueError(f"Invalid workspace root path: {workspace_root}")
    
    # Normalize requested_path for comparison (handles trailing slashes, .., etc.)
    if isinstance(requested_path, str):
        abs_requested = os.path.normpath(os.path.abspath(str(requested_path)))
    else:
        return (False, "Path must be a string")
    
    # Check if requested path is within workspace root
    if not abs_requested.startswith(abs_workspace + os.sep) and abs_requested != abs_workspace:
        return (False, f"Path '{requested_path}' is outside allowed workspace '{workspace_root}'")
    
    return (True, "")


def sanitize_path(workspace_root: str, requested_path: str):
    """
    Sanitize a path to ensure it's within workspace boundaries.
    Raises ValueError if the path escapes the sandbox.
    
    Args:
        workspace_root: The absolute path to the allowed workspace root directory.
        requested_path: The full path being requested for file access.
        
    Returns:
        The original path if safe, or raises an error.
    """
    is_safe, message = is_path_safe(workspace_root, requested_path)
    if not is_safe:
        raise ValueError(f"Access denied: {message}")
    return requested_path


"""
A class to represent an Ollama tool description.
"""


class Tool:
    """
    Represents a tool that can be called by an LLM.
    
    Attributes:
        name: The unique identifier for the tool.
        description: A description of what the tool does.
        parameters: A dictionary defining the input schema (name, type, description).
        function: Optional callable that implements the tool's logic.
    """
    
    def __init__(self, name: str, description: str, parameters: dict = None, function=None):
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
    
    def to_dict(self):
        """
        Convert the tool to a dictionary representation suitable for Ollama API.
        
        Returns:
            Dictionary with 'name', 'description', and 'parameters' keys.
        """
        return {
            'type': 'function',
            'function': {
                'name': self.name,
                'description': self.description,
                'parameters': self.parameters
            }
        }
