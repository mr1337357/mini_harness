import requests
from typing import Optional, Union, Dict, Any


DEFAULT_TIMEOUT: int = 60


class ollama:
    def __init__(self, url: str, model: str):
        """Initialize Ollama client with server URL and default model."""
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
        """Generate text completion from Ollama."""
        if not self.model:
            model = DEFAULT_MODEL if 'DEFAULT_MODEL' in globals() else "llama2"
        else:
            model = self.model
        
        data = {
            "model": model,
            "prompt": prompt,
            "stream": stream,
        }
        if system:
            data["system"] = system
        
        result = self._make_request("/api/generate", json=data)
        
        if result and "response" in result:
            return result["response"].strip()
        else:
            print("complete: No response received")
            return ""
    
    def chat(self, messages: Union[str, list], system: Optional[str] = None) -> str:
        """Send a chat message to Ollama."""
        if not self.model:
            model = DEFAULT_MODEL if 'DEFAULT_MODEL' in globals() else "llama2"
        else:
            model = self.model
        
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
        
        result = self._make_request("/api/chat", json=data)
        
        if result and "message" in result:
            return result["message"]["content"].strip()
        else:
            print("chat: No response received")
            return ""
    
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
    
    @property
    def DEFAULT_MODEL(self) -> str:
        """Default model property."""
        return "llama2"


def ollama_complete_with_tools(ollama_client, prompt: str, system: Optional[str] = None):
    """
    Generate completion with tool-use capability (module-level function).
    
    This allows using the client object but still calling from shell scripts.
    """
    DEFAULT_MODEL = "llama2"
    
    if not ollama_client.model:
        model = DEFAULT_MODEL
    else:
        model = ollama_client.model
    
    # For now, return the same as complete() - tools integration would need
    # a separate tools module import
    data = {
        "model": model,
        "prompt": prompt,
        "stream": False,
    }
    if system:
        data["system"] = system
    
    result = ollama_client._make_request("/api/generate", json=data)
    
    if result and "response" in result:
        return result["response"].strip()
    else:
        print("ollama_complete_with_tools: No response received")
        return ""


# For backwards compatibility, define globals at module level
OLLAMA_URL: str = None  # Will be set per instance
DEFAULT_MODEL: str = "llama2"
