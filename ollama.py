import requests
from typing import Optional, Union, Dict, Any


def pprint_dict(obj, indent_level=0):
    for k,v in obj.items():
        if isinstance(v,dict):
            print('  ' * indent_level + '{}: '.format(k))
            pprint_dict(v,indent_level+1)
        else:
            print('  ' * indent_level + '{}: {}'.format(k,v))


DEFAULT_TIMEOUT: int = 60


class ollama:
    def __init__(self, url: str, model: str):
        """Initialize Ollama client with server URL and default model."""
        if not url.startswith('http'):
            url = 'http://' + url
        self.url = url.rstrip("/")
        self.model = model
        self.timeout = DEFAULT_TIMEOUT
    
    def _make_request(self, endpoint: str, method: str = "post", **kwargs) -> Optional[dict]:
        """Make a GET or POST request to the Ollama API."""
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
                return response.json()
            else:
                print(f"Ollama API error {response.status_code}: {response.text}")
                return None
                
        except requests.exceptions.ConnectionError:
            print("Cannot connect to Ollama server. Is it running?")
            return None
        except requests.exceptions.Timeout:
            print(f"Request timed out after {self.timeout}s")
            return None
        except Exception as e:
            print(f"Request error: {e}")
            return None
    
    def complete(self, prompt: str, system: Optional[str] = None, stream: bool = False) -> str:
        data = {
            "model": self.model,
            "prompt": prompt,
            "stream": stream,
        }
        if system:
            data["system"] = system
        
        result = self._make_request("/api/generate", json=data)
        print(result)
        
        if result and "response" in result:
            return result["response"].strip()
        else:
            print("complete: No response received")
            return ""
    
    def chat(self, messages: Union[str, list], system: Optional[str] = None, **kwargs) -> dict:
        """
        Send a chat message to Ollama with optional tool definitions.
        
        Args:
            messages: List of message dicts or single message string
            system: System prompt
            **kwargs: Additional params like 'tools', 'temperature', etc.
        
        Returns:
            dict with message content, potentially tool_calls if model uses tools
        """

        # Convert single message to list format
        if isinstance(messages, str):
            messages = [{"role": "user", "content": messages}]
        
        data = {
            "model": self.model,
            "messages": messages,
            "stream": False,
        }
        if system:
            data["system"] = system
        
        # Add tools parameter if provided (from kwargs)
        if "tools" in kwargs and len(kwargs.get("tools", [])) > 0:
            data["tools"] = kwargs.pop("tools")
        
        result = self._make_request("/api/chat", json=data)
        pprint_dict(result)
        if result and "message" in result:
            response = {
                "model": result.get("model"),
                "message": {"role": result.get("message", {}).get("role"), 
                           "content": result["message"].get("content", "")},
            }
            
            # Check for tool calls in response
            if "tool_calls" in result["message"]:
                response["tool_calls"] = result["message"]["tool_calls"]
            
            return response
        else:
            print("chat: No response received")
            return {"message": {"role": "assistant", "content": ""}}
    
    def embed(self, text: str) -> Union[list, str]:
        """Generate embeddings from Ollama."""
        if not self.model:
            model = DEFAULT_MODEL if 'DEFAULT_MODEL' in globals() else "llama2"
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
            if isinstance(emb, bytes):
                import numpy as np
                arr_bytes = np.frombuffer(emb, dtype=np.float32).tobytes()
                return np.frombuffer(arr_bytes, dtype=np.float32).tolist()
            return emb
        else:
            print("embed: No response received")
            return []
    
    def list_models(self) -> list:
        """List all models available on the Ollama server."""
        result = self._make_request("/api/tags", method="get")
        
        if result and "models" in result:
            return [m["name"] for m in result["models"]]
        else:
            print("list_models: No models retrieved")
            return []
    
    def pull(self, model_name: str) -> bool:
        """Pull a new model from Ollama registry."""
        data = {
            "model": model_name,
            "stream": True,
        }
        
        result = self._make_request("/api/pull", json=data)
        
        if result is None:
            return False
        
        try:
            for chunk in result:
                if isinstance(chunk, dict):  # Handle streaming
                    pass  # Could add progress callback here
        except Exception as e:
            print(f"Error processing pull response: {e}")
            return False
        
        if result and result.get("status") == "success":
            print(f"Successfully pulled model: {model_name}")
            return True
        else:
            print(f"Failed to pull model: {model_name}")
            return False
    
    def delete(self, model_name: str) -> bool:
        """Delete a local model from Ollama."""
        data = {
            "model": model_name,
            "delete": False,  # Set force=True if needed
        }
        
        result = self._make_request("/api/delete", json=data)
        
        if result and result.get("status") == "success":
            print(f"Successfully deleted model: {model_name}")
            return True
        elif result:
            print(f"Failed to delete model: {result}")
            return False
        else:
            print("Delete request error")
            return False
    
    def execute_tool(self, tool_call_id: str, name: str, args: dict) -> dict:
        """
        Execute a tool call and get the result.
        
        Args:
            tool_call_id: The ID from the tool call in the response
            name: Tool function name
            args: Function arguments
            
        Returns:
            dict with result for embedding back into LLM response
        """
        import json
        result = {}
        
        # Parse tool call arguments (ensure they're JSON-serializable)
        try:
            args_str = json.dumps(args, default=str)
            
            # Prepare the execution request based on tool type/name
            if name == "shell":
                # Execute shell commands via subprocess-like approach
                import subprocess
                output = subprocess.run(
                    args_str,  # This should be parsed as command string
                    capture_output=True,
                    text=True,
                    timeout=30,
                    shell=True
                )
                result = {
                    "type": "tool_result",
                    "result": output.stdout + output.stderr,
                    "error": output.stderr if output.returncode != 0 else None
                }
            elif name == "generate_image":
                # Generate image using tools.generate_image
                import subprocess
                result = {
                    "type": "tool_result",
                    "result": f"Image would be generated with prompt: {args_str}",
                    "url": ""  # Would set actual URL here
                }
            elif name == "search":
                # Web search (would use webfetch or similar)
                import subprocess
                result = {
                    "type": "tool_result",
                    "result": f"Search query executed: {args_str}",
                    "url": ""
                }
            else:
                result = {
                    "type": "tool_result",
                    "result": f"Tool '{name}' not implemented in this harness. Use 'None' for now.",
                    "error": None
                }
                
        except subprocess.TimeoutExpired:
            result = {
                "type": "tool_error", 
                "result": "",
                "error": "Tool execution timed out"
            }
        except Exception as e:
            result = {
                "type": "tool_error",
                "result": "",
                "error": str(e)
            }
        
        return result
    
    @property
    def DEFAULT_MODEL(self) -> str:
        """Default model property."""
        return "llama2"


def create_tool_function(name: str, description: str, parameters_schema: dict) -> dict:
    """
    Create a tool definition for Ollama from a Python function.
    
    Args:
        name: Function/tool name
        description: Tool description
        parameters_schema: JSON schema for the function parameters
        
    Returns:
        Tool definition dict compatible with Ollama's tools API
    """
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": parameters_schema
        }
    }


def create_tool_from_function(func, name: Optional[str] = None) -> dict:
    """
    Create a tool definition from a Python function.
    
    Args:
        func: Python function to wrap as a tool
        name: Optional custom name (defaults to function.__name__)
        
    Returns:
        Tool definition dict with signature, description, and parameters
    """
    import inspect
    
    sig = inspect.signature(func)
    params_schema = {}
    
    for param_name, param in sig.parameters.items():
        kind = param.annotation if param.annotation != inspect.Parameter.empty else "object"
        params_schema[param_name] = {
            "type": "string"  # Default to string; could infer from annotation
        }
        
    return create_tool_function(
        name or func.__name__,
        f"{func.__doc__}".strip() if func.__doc__ else f"Calls the '{func.__name__}' function.",
        {"type": "object", "properties": params_schema, "required": []}
    )


def tool_to_string(tool_def: dict) -> str:
    """Convert a tool definition to a string for display or documentation."""
    return f"{tool_def.get('name', '')}: {tool_def.get('description', '')}"


# For backwards compatibility, define globals at module level
OLLAMA_URL: str = None  # Will be set per instance
DEFAULT_MODEL: str = "llama2"
