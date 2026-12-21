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
        self._tool_registry = {}
    
    def register_tool(self, name: str, tool_instance, auto_register_class: bool = True) -> 'ToolManager':
        """
        Register a tool instance.
        
        Args:
            name: Unique identifier for the tool.
            tool_instance: The tool instance to register.
            auto_register_class: If True, also register the class in the registry.
            
        Returns:
            self for method chaining.
            
        Raises:
            ValueError: If a tool with the same name already exists.
        """
        if name in self._tools:
            raise ValueError(f"Tool '{name}' is already registered.")
        
        self._tools[name] = tool_instance
        
        if auto_register_class and hasattr(tool_instance, '__class__'):
            class_name = tool_instance.__class__.__name__
            self._tool_registry[class_name] = name
        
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
        
        # Clean up registry if needed
        for class_name, reg_name in list(self._tool_registry.items()):
            if reg_name == name:
                del self._tool_registry[class_name]
        
        return self
    
    def get_tool(self, name: str):
        """
        Get a tool instance by name.
        
        Args:
            name: The unique identifier of the tool to retrieve.
            
        Returns:
            The tool instance, or None if not found.
        """
        return self._tools.get(name)
    
    def get_tool_class(self, class_name: str):
        """
        Get the registered tool instance by class name from registry.
        
        Args:
            class_name: The class name to look up.
            
        Returns:
            The registered tool instance, or None if not found.
        """
        return self._tool_registry.get(class_name)
    
    def list_tools(self) -> list:
        """
        Get a list of all registered tool names.
        
        Returns:
            A list of tool names (strings).
        """
        return list(self._tools.keys())
    
    def has_tool(self, name: str) -> bool:
        """
        Check if a tool is registered.
        
        Args:
            name: The tool name to check.
            
        Returns:
            True if the tool exists, False otherwise.
        """
        return name in self._tools
    
    def clear_tools(self):
        """Remove all registered tools."""
        self._tools.clear()
        self._tool_registry.clear()
    
    def register_tool_from_class(self, name: str, tool_class) -> 'ToolManager':
        """
        Register a tool class instance without instantiating it first.
        
        Args:
            name: Name to register the tool as.
            tool_class: The tool class (will be instantiated with no args).
            
        Returns:
            self for method chaining.
            
        Raises:
            ValueError: If the tool is already registered.
        """
        if hasattr(tool_class, '__init__'):
            instance = tool_class()
        else:
            instance = None
        
        return self.register_tool(name, instance)
    
    def __len__(self):
        """Return the number of registered tools."""
        return len(self._tools)
    
    def __contains__(self, name: str) -> bool:
        """Check if a tool exists using 'in' operator."""
        return name in self._tools

