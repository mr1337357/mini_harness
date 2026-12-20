"""
AI Harness - Ollama Inline Bash Scripts

A lightweight Python module providing AI functions that can be run inline
inside bash scripts using Ollama servers.

Usage:
    python3 - <<'EOF'
from ollama import ollama_complete
result = ollama_complete("Tell me a joke")
print(result)
EOF
"""

import requests
import json
from typing import Optional, Union, Dict, Any

# Try to import tools module (for tool-use support)
try:
    from tools import get_available_tools, execute_tool, TOOLS_REGISTRY
except ImportError:
    TOOLS_REGISTRY = None
    get_available_tools = lambda: []
    execute_tool = lambda name, args: f"Tool '{name}' not available"


# Default configuration
OLLAMA_URL: str = "http://localhost:11434"
DEFAULT_MODEL: str = "llama2"
DEFAULT_TIMEOUT: int = 60  # seconds for API calls


def _make_request(endpoint: str, method: str = "post", **kwargs) -> Optional[dict]:
    """
    Make a GET or POST request to the Ollama API.
    
    Args:
        endpoint: API endpoint path (e.g., /api/generate, /api/tags)
        method: HTTP method - "get" or "post" (default: "post")
        **kwargs: Request parameters including json data for POST requests
    
    Returns:
        Response JSON dict or None on error
    """
    url = f"{OLLAMA_URL}{endpoint}"
    
    try:
        if method.lower() == "get":
            # GET requests (e.g., /api/tags, /api/version)
            response = requests.get(url, timeout=DEFAULT_TIMEOUT)
        else:
            # POST requests (e.g., /api/generate, /api/chat, /api/embed)
            response = requests.post(
                url,
                json=kwargs.get("json", {}),
                timeout=DEFAULT_TIMEOUT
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
        print(f"Request timed out after {DEFAULT_TIMEOUT}s")
        return None
    except Exception as e:
        print(f"Request error: {e}")
        return None


def ollama_complete(
    prompt: str,
    model: Optional[str] = None,
    system: Optional[str] = None,
    stream: bool = False
) -> str:
    """
    Generate text completion from Ollama.
    
    Args:
        prompt: Text to complete
        model: Model name (default: DEFAULT_MODEL)
        system: System prompt for the model (optional)
        stream: Whether to stream response (default: False for inline bash use)
    
    Returns:
        Completed text string, or empty string on error
    """
    if model is None:
        model = DEFAULT_MODEL
    
    data = {
        "model": model,
        "prompt": prompt,
        "stream": stream,
    }
    if system:
        data["system"] = system
    
    # Add tools if available and requested
    include_tools = kwargs.pop("include_tools", False)
    if include_tools and get_available_tools():
        data["tools"] = get_available_tools()
    
    result = _make_request("/api/generate", json=data)
    
    if result and "response" in result:
        return result["response"].strip()
    else:
        print("ollama_complete: No response received")
        return ""


def ollama_complete_with_tools(
    prompt: str,
    model: Optional[str] = None,
    system: Optional[str] = None
) -> tuple:
    """
    Generate completion with tool-use capability.
    
    This function enables Ollama to call available tools when appropriate.
    
    Args:
        prompt: User prompt
        model: Model name (supports tool-using models like llama3, mistral, etc.)
        system: Optional system prompt
        
    Returns:
        Tuple of (response_text, tool_calls) where tool_calls may be None
        if no tools were called in this turn.
    
    Note: For streaming responses with tool calls, use the response directly.
          Tool call parsing works better with non-streaming for batch processing.
    """
    from tools import get_available_tools, parse_tool_calls
    
    if model is None:
        model = DEFAULT_MODEL
    
    data = {
        "model": model,
        "prompt": prompt,
        "stream": False,  # Disable streaming for easier tool call handling
    }
    if system:
        data["system"] = system
    
    # Include tools in the request
    data["tools"] = get_available_tools() if get_available_tools() else None
    
    result = _make_request("/api/generate", json=data)
    
    if result and "response" in result:
        response_text = result["response"].strip()
        
        # Try to parse tool calls from response
        tool_calls = parse_tool_calls(result.get("response", "")) or None
        
        return response_text, tool_calls
    else:
        print("ollama_complete_with_tools: No response received")
        return "", []


def execute_tool_call(tool_name: str, tool_args: dict) -> str:
    """
    Execute a tool call and format the result for feeding back to Ollama.
    
    Args:
        tool_name: Name of the tool to call (from function name in response)
        tool_args: Arguments passed by Ollama
        
    Returns:
        Formatted string result, e.g., "Called file-search(path='.'): Found 5 files..."
    """
    from tools import execute_tool, TOOLS_REGISTRY
    
    if tool_name not in TOOLS_REGISTRY:
        return f"Error: Unknown tool '{tool_name}' - please register it in tools.py"
    
    result = execute_tool(tool_name, tool_args)
    
    # Format as Ollama tool response
    formatted = f"Called {tool_name}:\n{result}"
    return formatted


def ollama_complete_with_tools_multiturn(
    prompt: str,
    model: Optional[str] = None,
    system: Optional[str] = None,
    max_turns: int = 5
) -> tuple:
    """
    Generate completion with multi-turn tool use.
    
    This function allows the model to call tools and feed results back to itself
    for further reasoning, up to a maximum number of turns.
    
    Args:
        prompt: Initial user prompt
        model: Model name
        system: Optional system prompt  
        max_turns: Maximum number of tool-call/response cycles (default: 5)
        
    Returns:
        Tuple of (final_response, tool_results_list) where tool_results shows
        all tool calls made during the conversation.
    
    Note: The returned response includes both text and tool call results merged together.
    """
    from tools import get_available_tools
    
    if model is None:
        model = DEFAULT_MODEL
    
    if not get_available_tools():
        # No tools available, just normal completion
        result = _make_request("/api/generate", json={
            "model": model,
            "prompt": prompt,
            "stream": False,
        })
        if result and "response" in result:
            return result["response"].strip(), []
        return "", []
    
    # Multi-turn tool use loop
    conversation = [
        {"role": "system", "content": system or "You have access to helpful tools. Use them when appropriate."},
        {"role": "user", "content": prompt}
    ]
    
    final_response_parts = []
    all_tool_results = []
    
    for turn in range(max_turns):
        # Build request with tools
        data = {
            "model": model,
            "messages": conversation,
            "stream": False,
            "tools": get_available_tools(),
        }
        
        result = _make_request("/api/chat", json=data)
        
        if not result or "message" not in result:
            # No more tool calls possible or error
            break
        
        message = result["message"]
        role = message.get("role", "assistant")
        content = message.get("content", "")
        
        # Check for tool calls
        tool_calls_data = message.get("tool_calls") or []
        
        if tool_calls_data:
            # Execute each tool call
            executed_tools = []
            
            for tc in tool_calls_data:
                if isinstance(tc, dict) and "function" in tc:
                    func_name = tc["function"].get("name")
                    args_json = tc.get("arguments", {}) or tc["function"].get("arguments", {})
                    
                    # Parse arguments from JSON string if needed
                    try:
                        import json
                        if isinstance(args_json, str):
                            args = json.loads(args_json)
                        else:
                            args = args_json
                    except:
                        args = {}
                    
                    result_text = execute_tool_call(func_name, args)
                    executed_tools.append(result_text)
                    all_tool_results.append({
                        "tool": func_name,
                        "arguments": args,
                        "result": result_text
                    })
            
            # Feed tool results back as a message to the model
            if executed_tools:
                tools_message = {
                    "role": "tool",
                    "content": "\n".join(executed_tools)
                }
                conversation.append(tools_message)
            
            content = (content + "\n\nTool execution results:\n" + 
                       "\n".join(executed_tools)) if content else "\n".join(executed_tools)
        
        # Add message content to our response parts
        final_response_parts.append(content)
    
    all_response = "\n\n---\n\n".join(final_response_parts)
    return all_response, all_tool_results


# ============================================================================
# Export for easy importing in bash scripts
# ============================================================================
__all__ = [
    "ollama_complete",
    "ollama_complete_with_tools", 
    "ollama_complete_with_tools_multiturn",
    "execute_tool_call",
    "ollama_chat",
    "ollama_embed",
    "ollama_list_models",
]

def ollama_chat(
    messages: Union[str, list],
    model: Optional[str] = None,
    system: Optional[str] = None
) -> str:
    """
    Send a chat message to Ollama.
    
    Args:
        messages: Either a single message string or a list of role/content dicts
        model: Model name (default: DEFAULT_MODEL)
        system: System prompt override (optional)
    
    Returns:
        Response text string, or empty string on error
    """
    if model is None:
        model = DEFAULT_MODEL
    
    # Convert single message to list format
    if isinstance(messages, str):
        messages = [{"role": "user", "content": messages}]
    
    data = {
        "model": model,
        "messages": messages,
        "stream": False,
    }
    if system:
        data["system"] = system
    
    result = _make_request("/api/chat", json=data)
    
    if result and "message" in result:
        return result["message"]["content"].strip()
    else:
        print("ollama_chat: No response received")
        return ""


def ollama_embed(
    text: str,
    model: Optional[str] = None
) -> Union[list, str]:
    """
    Generate embeddings from Ollama.
    
    Args:
        text: Text to embed
        model: Model name (default: DEFAULT_MODEL)
    
    Returns:
        Embedding vector as list of floats, or error message string
    """
    if model is None:
        model = DEFAULT_MODEL
    
    data = {
        "model": model,
        "prompt": text,
        "stream": False,
    }
    
    result = _make_request("/api/embed", json=data)
    
    if result and "embedding" in result:
        # Convert numpy array to list if needed
        emb = result["embedding"]
        if isinstance(emb, bytes):  # Handle np.array dumps
            import numpy as np
            arr_bytes = np.frombuffer(emb, dtype=np.float32).tobytes()
            return np.frombuffer(arr_bytes, dtype=np.float32).tolist()
        return emb
    else:
        print("ollama_embed: No response received")
        return []


def ollama_list_models() -> list:
    """
    List all models available on the Ollama server.
    
    Returns:
        List of model names, or empty list on error
    """
    result = _make_request("/api/tags", method="get")
    
    if result and "models" in result:
        return [m["name"] for m in result["models"]]
    else:
        print("ollama_list_models: No models retrieved")
        return []


def ollama_pull(
    model_name: str,
    progress_callback=None
) -> bool:
    """
    Pull a new model from Ollama registry.
    
    Args:
        model_name: Name of the model to pull (e.g., "llama2", "mistral")
        progress_callback: Optional callback function for progress updates
    
    Returns:
        True if successful, False on error
    """
    url = f"{OLLAMA_URL}/api/pull"
    
    def progress_stream():
        # Handle streaming response for pull progress
        pass
    
    data = {
        "model": model_name,
        "stream": True,  # Stream to show progress
    }
    
    result = _make_request("/api/pull", json=data)
    
    if result is None:
        return False
    
    # Process streaming response for pull
    try:
        for chunk in result:
            if progress_callback and "total" in chunk and "completed" in chunk:
                progress_callback(chunk["completed"], chunk["total"])
            elif progress_callback and "status" in chunk:
                print(f"  {chunk['status']}")
    except Exception as e:
        print(f"Error processing pull response: {e}")
        return False
    
    if result.get("status") == "success":
        print(f"Successfully pulled model: {model_name}")
        return True
    else:
        print(f"Failed to pull model: {model_name}")
        return False


def ollama_delete(
    model_name: str,
    force: bool = False
) -> bool:
    """
    Delete a local model from Ollama.
    
    Args:
        model_name: Name of the model to delete
        force: Force deletion even if model is being used
    
    Returns:
        True if successful, False on error
    """
    url = f"{OLLAMA_URL}/api/delete"
    data = {
        "model": model_name,
        "delete": force,
    }
    
    result = _make_request("/api/delete", json=data)
    
    if result and result.get("status") == "success":
        print(f"Successfully deleted model: {model_name}")
        return True
    elif result:
        print(f"Failed to delete model: {result}")
        return False
    else:
        print("Delete request error")
        return False


if __name__ == "__main__":
    # Demo/test when run directly
    print("Testing Ollama AI Harness functions...")
    
    # Test completion
    test_prompt = "Write a poem about Python."
    result = ollama_complete(test_prompt)
    print(f"\nSample output for '{test_prompt[:30]}...':\n{result}")